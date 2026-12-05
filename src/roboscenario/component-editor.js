/* Component choices come from provider data. No runtime is loaded by this editor. */
(() => {
  class ComponentEditor {
    constructor(root, catalog, getRequest, onChange, onValidation, onLoad) {
      this.root = root;
      this.catalog = catalog;
      this.getRequest = getRequest;
      this.onChange = onChange;
      this.onValidation = onValidation;
      this.rows = catalog.components.components;
      this.valid = false;
      this.revision = 0;
      root.innerHTML =
        '<details open><summary>Scenario components</summary><div class="component-fields"></div><p class="hint" id="component-status" role="status">Choose a scenario template.</p><button type="button" class="secondary" id="component-save">Save scenario JSON</button><button type="button" class="secondary" id="component-load">Load scenario JSON</button><input id="component-file" type="file" accept="application/json,.json" hidden><p class="hint">Definitions are versioned. The native binding determines which combinations can execute.</p></details>';
      this.fields = root.querySelector(".component-fields");
      this.status = root.querySelector("#component-status");
      root.onchange = (event) => {
        const field = event.target.closest("[data-component]");
        if (!field) return;
        const reference = this.rows.find(
          (row) => row.reference.sha256 === field.value,
        ).reference;
        if (field.dataset.actor)
          this.value.robots[field.dataset.actor].component =
            structuredClone(reference);
        else this.value[field.dataset.component] = structuredClone(reference);
        if (field.dataset.component === "program")
          this.value.task = this.definition(reference).data.task;
        this.render();
        this.onChange(this.value);
        this.schedule();
      };
      root.querySelector("#component-load").onclick = () =>
        root.querySelector("#component-file").click();
      root.querySelector("#component-file").onchange = async () => {
        try {
          const file = root.querySelector("#component-file").files[0];
          if (!file) return;
          if (file.size > 2_000_000) throw Error("Scenario JSON exceeds 2 MB");
          const job = JSON.parse(await file.text());
          const composition =
            job.schema === "roboscenario-composition-v1"
              ? job
              : job.composition;
          if (!composition)
            throw Error("Choose a component composition or generation job");
          const response = await fetch("/api/compositions/resolve", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
              composition,
              resolution_lock: job.resolution_lock,
              max_steps: job.max_steps || 1600,
              camera_size: job.camera_size || 256,
            }),
          });
          const result = await response.json();
          if (!response.ok) throw Error(result.detail);
          await onLoad(job, composition, result.task_config);
        } catch (error) {
          this.valid = false;
          this.status.textContent = "Could not load scenario: " + error.message;
          this.status.dataset.valid = "false";
          this.onValidation(false);
        } finally {
          root.querySelector("#component-file").value = "";
        }
      };
      root.querySelector("#component-save").onclick = async () => {
        const result = await this.validate();
        if (!result) return;
        const url = URL.createObjectURL(
          new Blob([JSON.stringify(result.job, null, 2) + "\n"], {
            type: "application/json",
          }),
        );
        const link = document.createElement("a");
        link.href = url;
        link.download = "roboscenario-scenario.json";
        link.click();
        setTimeout(() => URL.revokeObjectURL(url), 1000);
      };
    }
    definition(ref) {
      return (
        this.rows.find((row) => row.reference.sha256 === ref.sha256)
          ?.component ||
        this.value?.definitions?.find(
          (row) =>
            row.id === ref.id &&
            row.kind === ref.kind &&
            row.version === ref.version,
        )
      );
    }
    set(value) {
      this.value = structuredClone(value);
      this.render();
      this.schedule();
    }
    render() {
      if (!this.value) return;
      this.fields.replaceChildren();
      const binding = this.definition(this.value.binding);
      const select = (label, kind, selected, actor) => {
        const parent = document.createElement("label");
        parent.textContent = label;
        const input = document.createElement("select");
        input.setAttribute("aria-label", label);
        input.dataset.component = kind;
        if (actor) input.dataset.actor = actor;
        for (const ref of binding.data.supports[actor ? "robot" : kind]) {
          const def = this.definition(ref);
          if (!def) continue;
          input.add(new Option(def.name, ref.sha256));
        }
        if (
          ![...input.options].some((option) => option.value === selected.sha256)
        ) {
          input.add(
            new Option(
              this.definition(selected)?.name || "Authored program",
              selected.sha256,
            ),
          );
        }
        input.value = selected.sha256;
        parent.append(input);
        this.fields.append(parent);
      };
      select("Environment", "environment", this.value.environment);
      for (const [actor, row] of Object.entries(this.value.robots))
        select("Robot · " + actor, "robot", row.component, actor);
      select("Sensor rig", "sensor_rig", this.value.sensor_rig);
      select("Task program", "program", this.value.program);
      const task = document.createElement("p");
      task.className = "hint";
      task.textContent = "Task: " + this.definition(this.value.task).name;
      this.fields.append(task);
      const info = document.createElement("p");
      info.className = "hint";
      info.textContent = "Native binding: " + binding.name;
      this.fields.append(info);
    }
    schedule() {
      if (!this.value) return;
      const payload = JSON.stringify(this.getRequest());
      if (
        (this.valid && this.lastPayload === payload) ||
        this.pending?.payload === payload
      )
        return;
      this.revision++;
      this.valid = false;
      this.status.dataset.valid = "false";
      this.onValidation(false);
      clearTimeout(this.timer);
      this.timer = setTimeout(() => this.validate(), 220);
    }
    async validate() {
      if (!this.value) return null;
      clearTimeout(this.timer);
      const payload = JSON.stringify(this.getRequest());
      if (this.pending?.payload === payload) return this.pending.promise;
      if (this.valid && this.lastPayload === payload) return this.lastResult;
      const revision = ++this.revision;
      this.valid = false;
      this.status.dataset.valid = "false";
      this.onValidation(false);
      const promise = (async () => {
        try {
          const response = await fetch("/api/compositions/author", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: payload,
          });
          const result = await response.json();
          if (!response.ok)
            throw Error(result.detail || "Component resolution failed");
          if (revision !== this.revision) return null;
          if (
            this.value.environment.sha256 !==
            result.job.composition.environment.sha256
          ) {
            this.value.environment = structuredClone(
              result.job.composition.environment,
            );
            this.render();
          }
          this.valid = true;
          this.lastPayload = JSON.stringify(this.getRequest());
          this.lastResult = result;
          this.status.textContent =
            "Components resolved · " +
            result.job.resolution_lock.providers.length +
            " provider(s) · native binding available";
          this.status.dataset.valid = "true";
          this.onValidation(true);
          return result;
        } catch (error) {
          if (revision === this.revision) {
            this.status.textContent = error.message;
            this.status.dataset.valid = "false";
            this.onValidation(false);
          }
          return null;
        } finally {
          if (this.pending?.revision === revision) this.pending = null;
        }
      })();
      this.pending = { payload, promise, revision };
      return promise;
    }
  }
  window.ComponentEditor = ComponentEditor;
})();
