/* Declarative task authoring. Native simulation remains in the Python worker. */
(() => {
  const esc = (value) =>
    String(value).replace(
      /[&<>"']/g,
      (c) =>
        ({
          "&": "&amp;",
          "<": "&lt;",
          ">": "&gt;",
          '"': "&quot;",
          "'": "&#39;",
        })[c],
    );
  class TaskComposer {
    constructor(root, catalog, onChange, onSeed) {
      this.root = root;
      this.catalog = catalog;
      this.onChange = onChange;
      this.onSeed = onSeed;
      this.value = structuredClone(catalog.default_program);
      this.valid = false;
      this.revision = 0;
      this.selected = this.value.objects[0].id;
      this.tab = "scene";
      this.live = null;
      root.innerHTML = `<div class="composer-head"><h2 id="composer-title">Author a robot task</h2><p id="composer-instruction">Arrange objects and compose physical skills.</p></div>
        <div class="composer-tabs" role="tablist" aria-label="Task authoring views">${[
          ["scene", "Scene"],
          ["program", "Skill sequence"],
          ["variation", "Variation"],
        ]
          .map(
            ([id, label]) =>
              `<button type="button" role="tab" id="composer-tab-${id}" data-tab="${id}" aria-controls="composer-${id}" aria-selected="${id === this.tab}">${label}</button>`,
          )
          .join("")}</div>
        <div class="composer-body" id="composer-scene" role="tabpanel" aria-labelledby="composer-tab-scene"><div class="composer-scene"><div>
          <svg class="composer-map" id="composer-map" viewBox="0 0 400 400" role="group" aria-label="Task objects and destinations"></svg>
          <p class="hint">Drag an item or use arrow keys to move it by 1 cm. Positions are in the table frame. Native 3D preview appears below.</p>
          <div class="composer-tools"><select id="composer-add-kind" aria-label="Object kind">${Object.entries(
            catalog.program_assets,
          )
            .map(
              ([key, asset]) =>
                `<option value="${esc(key)}">${esc(asset.name)}</option>`,
            )
            .join(
              "",
            )}</select><button class="secondary" type="button" id="composer-add-object">Add object</button></div>
          <div class="composer-tools"><select id="composer-add-goal-kind" aria-label="Destination kind"><option value="tray">Tray</option><option value="region">Flat goal region</option></select><button class="secondary" type="button" id="composer-add-goal">Add destination</button></div>
          <div class="composer-items" id="composer-items" aria-label="Scene items"></div>
        </div><div class="composer-properties" id="composer-properties"></div></div></div>
        <div class="composer-body" id="composer-program" role="tabpanel" aria-labelledby="composer-tab-program" hidden><p class="hint">A place step uses the object picked immediately before it. Push requires an empty hand and a flat goal. Up to 8 steps.</p><div id="composer-steps"></div><button class="secondary" type="button" id="composer-add-step">Add skill step</button></div>
        <div class="composer-body" id="composer-variation" role="tabpanel" aria-labelledby="composer-tab-variation" hidden><p class="hint">Seeded variation changes each attempt while keeping the same task and control contract. These ranges define a distribution, not a success guarantee.</p><div class="composer-variation">
          <label>Workspace<select id="composer-room" aria-label="Task workspace"><option value="lab">Robotics lab</option><option value="warehouse">Warehouse workcell</option></select></label>
          <label>Layout seed<input aria-label="Task layout seed" id="composer-seed" type="number" min="0" max="89999" value="0"></label>
          ${[
            ["position", "Object position ± cm", 0, 3, 0.1, 100],
            ["mass", "Object mass ± %", 0, 30, 1, 100],
            ["friction", "Contact friction ± %", 0, 30, 1, 100],
            ["lighting", "Lighting ± %", 0, 30, 1, 100],
            ["camera", "Camera position ± cm", 0, 2.5, 0.1, 100],
          ]
            .map(
              ([key, label, min, max, step, scale]) =>
                `<label>${label}<input data-variation="${key}" type="number" min="${min}" max="${max}" step="${step}" data-scale="${scale}"></label>`,
            )
            .join("")}</div></div>
        <div class="composer-live" id="composer-live" aria-live="polite"></div>
        <div class="composer-validation" id="composer-validation" role="status">Checking program…</div>
        <div class="composer-footer"><select id="composer-preset" aria-label="Task starter">${Object.entries(
          catalog.program_presets,
        )
          .map(([id, row]) => `<option value="${id}">${esc(row.name)}</option>`)
          .join(
            "",
          )}</select><button class="secondary" type="button" id="composer-apply-preset">Apply starter</button><button class="secondary" type="button" id="composer-save">Save program JSON</button><button class="secondary" type="button" id="composer-load">Load program JSON</button><input type="file" id="composer-file" accept="application/json,.json" hidden></div>`;
      this.q = (selector) => root.querySelector(selector);
      this.q(".composer-tabs").onclick = (event) => {
        const button = event.target.closest("[data-tab]");
        if (button) this.showTab(button.dataset.tab);
      };
      this.q("#composer-items").onclick = (event) => {
        const button = event.target.closest("[data-select]");
        if (button) this.select(button.dataset.select);
      };
      this.q("#composer-add-object").onclick = () => this.add(false);
      this.q("#composer-add-goal").onclick = () => this.add(true);
      this.q("#composer-add-step").onclick = () => {
        if (this.value.steps.length >= 8)
          return this.message("Use at most 8 steps.");
        this.value.steps.push({
          skill: "reach",
          object: this.value.objects[0]?.id,
        });
        this.changed();
      };
      this.q("#composer-steps").onchange = (event) => {
        const field = event.target.closest("[data-step-field]");
        if (!field) return;
        const row = this.value.steps[Number(field.dataset.index)];
        const name = field.dataset.stepField;
        row[name] = ["attempts", "timeout"].includes(name)
          ? Number(field.value)
          : field.value;
        if (name === "skill") {
          row.timeout = catalog.program_skills[row.skill].timeout;
          if (!catalog.program_skills[row.skill].goal) delete row.goal;
          else row.goal ||= this.value.goals[0]?.id;
        }
        this.changed();
      };
      this.q("#composer-steps").onclick = (event) => {
        const button = event.target.closest("[data-step-action]");
        if (!button) return;
        const i = Number(button.dataset.index),
          action = button.dataset.stepAction;
        if (action === "remove") this.value.steps.splice(i, 1);
        else {
          const j = i + (action === "up" ? -1 : 1);
          if (j < 0 || j >= this.value.steps.length) return;
          [this.value.steps[i], this.value.steps[j]] = [
            this.value.steps[j],
            this.value.steps[i],
          ];
        }
        this.changed();
      };
      this.q("#composer-properties").onchange = (event) => {
        const field = event.target.closest("[data-property]");
        if (!field) return;
        const row = this.item();
        const key = field.dataset.property;
        if (key === "x" || key === "y")
          row.position[key === "x" ? 0 : 1] = Number(field.value);
        else
          row[key] = ["mass", "friction"].includes(key)
            ? Number(field.value)
            : field.value;
        this.changed();
      };
      this.q("#composer-properties").onclick = (event) => {
        if (!event.target.closest("[data-remove-item]")) return;
        const row = this.item();
        if (
          this.value.steps.some(
            (step) => step.object === row.id || step.goal === row.id,
          )
        )
          return this.message(
            "This item is used in the sequence. Edit or remove those steps first.",
          );
        const key = this.value.objects.includes(row) ? "objects" : "goals";
        this.value[key] = this.value[key].filter((item) => item.id !== row.id);
        this.selected = this.value.objects[0]?.id;
        this.changed();
      };
      this.q("#composer-room").onchange = (event) => {
        this.value.room = event.target.value;
        this.changed();
      };
      this.q("#composer-seed").onchange = (event) =>
        onSeed(Number(event.target.value));
      root.querySelectorAll("[data-variation]").forEach(
        (input) =>
          (input.onchange = () => {
            this.value.variation ||= {};
            this.value.variation[input.dataset.variation] =
              Number(input.value) / Number(input.dataset.scale);
            this.changed();
          }),
      );
      this.q("#composer-apply-preset").onclick = () =>
        this.set(
          catalog.program_presets[this.q("#composer-preset").value].program,
        );
      this.q("#composer-save").onclick = () => {
        const url = URL.createObjectURL(
          new Blob([JSON.stringify(this.value, null, 2) + "\n"], {
            type: "application/json",
          }),
        );
        const a = document.createElement("a");
        a.href = url;
        a.download = "roboscenario-program.json";
        a.click();
        setTimeout(() => URL.revokeObjectURL(url), 1000);
      };
      this.q("#composer-load").onclick = () => this.q("#composer-file").click();
      this.q("#composer-file").onchange = async () => {
        try {
          const file = this.q("#composer-file").files[0];
          if (!file) return;
          if (file.size > 100000)
            throw Error("Program JSON must be smaller than 100 KB");
          const value = JSON.parse(await file.text());
          const result = await this.check(value.program || value);
          this.set(result.program);
        } catch (error) {
          this.message("Could not load program: " + error.message);
        } finally {
          this.q("#composer-file").value = "";
        }
      };
      this.attachMap();
      this.render();
      this.validate();
    }
    item() {
      return [...this.value.objects, ...this.value.goals].find(
        (row) => row.id === this.selected,
      );
    }
    label(row) {
      if (!row) return "Choose item";
      const kind = row.kind.startsWith("ycb_")
        ? this.catalog.program_assets[row.kind].name
        : `${row.color} ${row.kind === "region" ? "zone" : row.kind}`;
      return kind;
    }
    select(id) {
      this.selected = id;
      this.renderMap();
      this.renderProperties();
      this.renderItems();
    }
    set(value) {
      this.value = structuredClone(value);
      this.selected = this.value.objects[0]?.id;
      this.live = null;
      this.changed();
    }
    setSeed(value) {
      this.q("#composer-seed").value = value;
    }
    showTab(tab) {
      this.tab = tab;
      for (const name of ["scene", "program", "variation"]) {
        this.q(`#composer-${name}`).hidden = name !== tab;
        this.q(`#composer-tab-${name}`).setAttribute(
          "aria-selected",
          String(name === tab),
        );
      }
    }
    message(text) {
      const node = this.q("#composer-validation");
      node.textContent = text;
      node.dataset.valid = "false";
    }
    changed() {
      this.revision++;
      this.valid = false;
      this.live = null;
      this.render();
      this.onChange(this.value, false);
      clearTimeout(this.timer);
      this.timer = setTimeout(() => this.validate(), 180);
    }
    async check(value) {
      const response = await fetch("/api/program/validate", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(value),
      });
      const result = await response.json();
      if (!response.ok)
        throw Error(result.detail || "Program could not be validated");
      return result;
    }
    async validate() {
      const revision = this.revision;
      this.q("#composer-validation").textContent =
        "Checking references, hand state, placement space and push paths…";
      try {
        const result = await this.check(this.value);
        if (revision !== this.revision) return;
        this.value = result.program;
        this.valid = true;
        this.q("#composer-validation").dataset.valid = "true";
        this.q("#composer-validation").textContent =
          `Ready to preview · ${this.value.objects.length} objects · ${this.value.goals.length} destinations · ${result.steps} ordered skills. Native physics determines success.`;
        this.q("#composer-instruction").textContent = result.instruction;
        this.onChange(this.value, true);
      } catch (error) {
        if (revision !== this.revision) return;
        this.valid = false;
        this.message(error.message);
        this.onChange(this.value, false);
      }
    }
    render() {
      this.renderMap();
      this.renderProperties();
      this.renderItems();
      this.renderSteps();
      this.q("#composer-room").value = this.value.room || "lab";
      this.root
        .querySelectorAll("[data-variation]")
        .forEach(
          (input) =>
            (input.value = Number(
              (
                (this.value.variation?.[input.dataset.variation] || 0) *
                Number(input.dataset.scale)
              ).toFixed(4),
            )),
        );
    }
    renderItems() {
      this.q("#composer-items").innerHTML = [
        ...this.value.objects,
        ...this.value.goals,
      ]
        .map(
          (row) =>
            `<button type="button" data-select="${row.id}" aria-pressed="${row.id === this.selected}">${esc(this.label(row))}</button>`,
        )
        .join("");
    }
    renderProperties() {
      const row = this.item();
      if (!row) {
        this.q("#composer-properties").innerHTML =
          "<p>Select an item to edit it.</p>";
        return;
      }
      const goal = this.value.goals.includes(row),
        scan = row.kind.startsWith("ycb_");
      const kinds = goal
        ? { tray: { name: "Tray" }, region: { name: "Flat goal region" } }
        : this.catalog.program_assets;
      this.q("#composer-properties").innerHTML =
        `<h3>${goal ? "Destination" : "Task object"}</h3><label>Shape<select aria-label="Selected shape" data-property="kind">${Object.entries(
          kinds,
        )
          .map(
            ([key, asset]) =>
              `<option value="${key}" ${key === row.kind ? "selected" : ""}>${esc(asset.name)}</option>`,
          )
          .join(
            "",
          )}</select></label><label>Color<select aria-label="Selected color" data-property="color" ${scan ? "disabled" : ""}>${Object.keys(
          this.catalog.colors,
        )
          .map(
            (color) =>
              `<option value="${color}" ${color === row.color ? "selected" : ""}>${color}</option>`,
          )
          .join(
            "",
          )}</select></label><div class="composer-pair"><label>X · metres<input aria-label="Selected X" data-property="x" type="number" min="-.32" max=".32" step=".01" value="${row.position[0]}"></label><label>Y · metres<input aria-label="Selected Y" data-property="y" type="number" min="-.32" max=".32" step=".01" value="${row.position[1]}"></label></div>${goal ? "" : `<div class="composer-pair"><label>Mass · kg<input aria-label="Selected mass" data-property="mass" type="number" min=".01" max=".7" step=".01" value="${row.mass ?? 0.06}"></label><label>Friction<input aria-label="Selected friction" data-property="friction" type="number" min=".1" max="2" step=".1" value="${row.friction ?? 1}"></label></div>`}<p class="hint">${scan ? "Original scan textures · downloads this object on first use. " : ""}${esc(row.id)} · ${goal ? "Fixed physical tray or visual table region." : "Dynamic native body with collision, mass and friction."}</p><button class="secondary" data-remove-item type="button">Remove ${goal ? "destination" : "object"}</button>`;
    }
    renderSteps() {
      const options = (rows, current) =>
        rows
          .map(
            (row) =>
              `<option value="${row.id}" ${row.id === current ? "selected" : ""}>${esc(this.label(row))}</option>`,
          )
          .join("");
      this.q("#composer-steps").innerHTML = this.value.steps
        .map(
          (row, i) =>
            `<div class="composer-step" data-step="${i}"><div class="composer-step-head"><strong>STEP ${i + 1}</strong><div class="composer-step-buttons"><button type="button" data-step-action="up" data-index="${i}" aria-label="Move step ${i + 1} up" ${i === 0 ? "disabled" : ""}>↑</button><button type="button" data-step-action="down" data-index="${i}" aria-label="Move step ${i + 1} down" ${i === this.value.steps.length - 1 ? "disabled" : ""}>↓</button><button type="button" data-step-action="remove" data-index="${i}" aria-label="Remove step ${i + 1}">×</button></div></div><div class="composer-step-fields"><label>Skill<select data-step-field="skill" data-index="${i}" aria-label="Step ${i + 1} skill">${Object.entries(
              this.catalog.program_skills,
            )
              .map(
                ([id, skill]) =>
                  `<option value="${id}" ${row.skill === id ? "selected" : ""}>${esc(skill.name)}</option>`,
              )
              .join(
                "",
              )}</select></label><label>Object<select data-step-field="object" data-index="${i}" aria-label="Step ${i + 1} object">${options(this.value.objects, row.object)}</select></label>${this.catalog.program_skills[row.skill]?.goal ? `<label>Destination<select data-step-field="goal" data-index="${i}" aria-label="Step ${i + 1} destination"><option value="">Choose destination</option>${options(this.value.goals, row.goal)}</select></label>` : ""}</div><details><summary>Attempts and deadline</summary><div class="composer-pair"><label>Attempts<input type="number" min="1" max="3" data-step-field="attempts" data-index="${i}" value="${row.attempts || 2}"></label><label>Deadline · control steps<input type="number" min="30" max="600" data-step-field="timeout" data-index="${i}" value="${row.timeout || this.catalog.program_skills[row.skill]?.timeout || 260}"></label></div></details></div>`,
        )
        .join("");
      this.q("#composer-add-step").disabled = this.value.steps.length >= 8;
    }
    renderMap() {
      const scale = 500,
        x = (v) => (v + 0.4) * scale,
        y = (v) => (0.4 - v) * scale;
      let svg = `<rect x="2" y="2" width="396" height="396" rx="9" fill="var(--surface-0)"/>`;
      for (let i = 0; i <= 400; i += 50)
        svg += `<path d="M${i} 0V400M0 ${i}H400" stroke="var(--stroke)" stroke-width=".6"/>`;
      svg += `<rect x="65" y="60" width="270" height="280" rx="3" fill="none" stroke="var(--stroke-strong)" stroke-dasharray="4 4"/><text x="8" y="17" fill="var(--text-muted)" font-size="9">+Y</text><text x="373" y="392" fill="var(--text-muted)" font-size="9">+X</text><rect x="7" y="165" width="28" height="70" rx="10" fill="var(--surface-2)" stroke="var(--stroke-strong)"/><text x="11" y="202" fill="var(--text-muted)" font-size="8">ARM</text>`;
      for (const row of [...this.value.goals, ...this.value.objects]) {
        const goal = this.value.goals.includes(row),
          rgb = this.catalog.colors[row.color] || [0.5, 0.5, 0.5, 1],
          color = `rgb(${rgb
            .slice(0, 3)
            .map((v) => Math.round(v * 255))
            .join(",")})`,
          size = goal
            ? [0.077, 0.077]
            : this.catalog.program_assets[row.kind]?.size || [0.025, 0.025],
          width = size[0] * 1000,
          height = size[1] * 1000;
        svg += `<g data-item="${row.id}" tabindex="0" role="button" aria-label="Move ${esc(this.label(row))}" transform="translate(${x(row.position[0])},${y(row.position[1])})"><title>${esc(this.label(row))} · ${row.position.join(", ")} m</title><rect class="item-outline" x="${-width / 2 - 4}" y="${-height / 2 - 4}" width="${width + 8}" height="${height + 8}" rx="5" fill="none" stroke="${this.selected === row.id ? "var(--accent)" : "transparent"}" stroke-width="2"/>${row.kind === "cylinder" || row.kind.startsWith("ycb_") ? `<ellipse rx="${width / 2}" ry="${height / 2}" fill="${color}" stroke="var(--text-secondary)"/>` : `<rect x="${-width / 2}" y="${-height / 2}" width="${width}" height="${height}" rx="${goal ? 5 : 2}" fill="${color}" fill-opacity="${goal ? 0.22 : 1}" stroke="${goal ? color : "var(--text-secondary)"}" stroke-width="${row.kind === "tray" ? 4 : 1}" ${row.kind === "region" ? 'stroke-dasharray="4 3"' : ""}/>`}<text y="${height / 2 + 12}" x="0" text-anchor="middle" font-size="8" fill="var(--text-secondary)">${esc(this.label(row))}</text></g>`;
      }
      this.q("#composer-map").innerHTML = svg;
    }
    attachMap() {
      const map = this.q("#composer-map");
      let drag = null;
      map.addEventListener("pointerdown", (event) => {
        const item = event.target.closest("[data-item]");
        if (!item) return;
        this.selected = item.dataset.item;
        drag = { id: this.selected, pointer: event.pointerId };
        map.setPointerCapture(event.pointerId);
        this.select(this.selected);
        event.preventDefault();
      });
      map.addEventListener("pointermove", (event) => {
        if (!drag) return;
        const point = new DOMPoint(
          event.clientX,
          event.clientY,
        ).matrixTransform(map.getScreenCTM().inverse());
        const row = this.item();
        row.position = [
          Math.max(-0.26, Math.min(0.26, point.x / 500 - 0.4)),
          Math.max(-0.27, Math.min(0.27, 0.4 - point.y / 500)),
        ].map((v) => Math.round(v * 100) / 100);
        this.renderMap();
        this.renderProperties();
      });
      const end = (event) => {
        if (!drag) return;
        drag = null;
        if (map.hasPointerCapture(event.pointerId))
          map.releasePointerCapture(event.pointerId);
        this.changed();
      };
      map.addEventListener("pointerup", end);
      map.addEventListener("pointercancel", end);
      map.addEventListener("keydown", (event) => {
        const item = event.target.closest("[data-item]");
        if (
          !item ||
          !["ArrowLeft", "ArrowRight", "ArrowUp", "ArrowDown"].includes(
            event.key,
          )
        )
          return;
        this.selected = item.dataset.item;
        const row = this.item(),
          axis =
            event.key === "ArrowLeft" || event.key === "ArrowRight" ? 0 : 1;
        row.position[axis] = Number(
          (
            row.position[axis] +
            (["ArrowRight", "ArrowUp"].includes(event.key) ? 0.01 : -0.01)
          ).toFixed(3),
        );
        event.preventDefault();
        this.changed();
        this.q(`[data-item="${row.id}"]`)?.focus();
      });
    }
    add(goal) {
      const rows = goal ? this.value.goals : this.value.objects;
      if (rows.length >= (goal ? 6 : 8))
        return this.message(
          `Use at most ${goal ? 6 : 8} ${goal ? "destinations" : "objects"}.`,
        );
      const kind = this.q(
          goal ? "#composer-add-goal-kind" : "#composer-add-kind",
        ).value,
        colors = Object.keys(this.catalog.colors);
      let color =
        colors.find(
          (color) =>
            !rows.some((row) => row.kind === kind && row.color === color),
        ) || colors[0];
      let number = 1;
      const prefix = goal ? "goal_" : "object_";
      while (
        [...this.value.objects, ...this.value.goals].some(
          (row) => row.id === prefix + number,
        )
      )
        number++;
      const id = prefix + number;
      const item = {
        id,
        kind,
        color,
        position: goal ? [0.14, 0] : [-0.1, 0],
        ...(goal ? {} : { mass: 0.06, friction: 1 }),
      };
      const size = goal
        ? [0.077, 0.077]
        : this.catalog.program_assets[kind].size;
      let found = false;
      for (const px of goal ? [0.14, 0.04, -0.15] : [-0.12, -0.02, 0.12]) {
        for (const py of [-0.19, 0, 0.19]) {
          const clear = [...this.value.objects, ...this.value.goals].every(
            (row) => {
              const ext = this.value.goals.includes(row)
                ? [0.077, 0.077]
                : this.catalog.program_assets[row.kind].size;
              return (
                Math.abs(px - row.position[0]) > size[0] + ext[0] + 0.04 ||
                Math.abs(py - row.position[1]) > size[1] + ext[1] + 0.04
              );
            },
          );
          if (clear) {
            item.position = [px, py];
            found = true;
            break;
          }
        }
        if (found) break;
      }
      rows.push(item);
      this.selected = id;
      this.changed();
    }
    updateLive(frame) {
      const status = frame?.diagnostics?.scenario;
      const recorded = frame?.environment_config?.kwargs?.program;
      const canonical = (value) =>
        JSON.stringify(value, (key, entry) =>
          entry && typeof entry === "object" && !Array.isArray(entry)
            ? Object.fromEntries(
                Object.keys(entry)
                  .sort()
                  .map((name) => [name, entry[name]]),
              )
            : entry,
        );
      const same = recorded && canonical(recorded) === canonical(this.value);
      if (!recorded) {
        this.q("#composer-live").textContent = "";
        return;
      }
      this.q("#composer-live").textContent = !same
        ? "The recorded scene differs from this draft. Preview or generate to apply your changes."
        : status?.validator === "ordered-physical-program-v1"
          ? `Recorded program · ${status.program_step}/${status.program_steps} steps passed · ${status.active_skill} · attempt ${status.attempt}${status.failure_reason ? " · " + status.failure_reason : ""}`
          : "Native preview matches this program. Generate episodes to execute the skill sequence.";
      this.root.querySelectorAll("[data-step]").forEach((node) => {
        node.dataset.status =
          same && status?.validator === "ordered-physical-program-v1"
            ? Number(node.dataset.step) < status.program_step
              ? "passed"
              : Number(node.dataset.step) === status.program_step
                ? "active"
                : "pending"
            : "pending";
      });
    }
  }
  window.TaskComposer = TaskComposer;
})();
