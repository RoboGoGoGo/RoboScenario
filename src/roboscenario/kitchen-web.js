"use strict";

const byId = (id) => document.getElementById(id);
byId("room-switch").onchange = event => { location.href = "/" + event.target.value; };
const active = new Set(["queued", "preparing", "running", "stopping"]);
const title = (name) => name.replaceAll("_", " ").replaceAll("-", " ");
const state = { scene: null, job: null, camera: "room-overview", filter: "all", selected: null, part: null, poll: null };
const drawer = { loading: false, frame: null, pending: null, sending: false, drag: null };
const zoneLabel = (zone) => state.scene.zone_labels?.[zone] || title(zone);
const checkedImages = () => {
  const { job } = state;
  return job?.summary && ["complete", "error"].includes(job.status)
    && (!job.summary.rendering || job.summary.rendering.status === "complete");
};
const imageEvidence = () => checkedImages() ? state.job.summary : state.scene.showcase_summary;
const viewFilter = (view) => view?.stations?.length ? `view:${view.id}` : "all";
const currentView = () => state.scene.views.find((view) => view.id === state.camera) || state.scene.views[0];

function rememberSelection() {
  const address = new URL(location.href);
  if (state.camera === "room-overview") address.searchParams.delete("view");
  else address.searchParams.set("view", state.camera);
  if (state.selected) address.searchParams.set("object", state.selected.name);
  else address.searchParams.delete("object");
  if (state.filter === viewFilter(currentView())) address.searchParams.delete("filter");
  else address.searchParams.set("filter", state.filter);
  history.replaceState(null, "", address);
}

async function request(url, options) {
  const response = await fetch(url, { cache: "no-store", ...options });
  const data = await response.json();
  if (!response.ok) throw Error(data.detail || "The local server did not complete the request.");
  return data;
}

function showNotice(message = "") {
  const node = byId("notice");
  node.hidden = !message;
  node.textContent = message;
}

function choice(text, pressed, action) {
  const button = document.createElement("button");
  button.type = "button";
  button.className = "quiet-button";
  button.textContent = text;
  button.setAttribute("aria-pressed", String(pressed));
  button.addEventListener("click", action);
  return button;
}

function renderCamera() {
  if (drawer.frame || drawer.loading) return renderDrawer();
  const view = currentView();
  const source = checkedImages()
    ? `/api/kitchen/checks/${state.job.id}/views/${view.id}`
    : view.image;
  const picture = byId("view-image"), download = byId("view-download");
  picture.hidden = download.hidden = !source;
  byId("view-empty").hidden = Boolean(source);
  if (source && picture.getAttribute("src") !== source) picture.src = source;
  picture.alt = `Cedar & Sage native view, ${view.label}`;
  if (source) download.href = source;
  byId("view-label").textContent = view.label;
  const anchor = imageEvidence()?.observer_pins?.[view.id]?.[state.selected?.name];
  const pin = byId("object-pin");
  pin.hidden = !anchor || !source || !picture.complete || picture.naturalWidth === 0;
  if (anchor) {
    pin.style.left = `${anchor.x * 100}%`;
    pin.style.top = `${anchor.y * 100}%`;
    pin.dataset.align = anchor.x > 0.72 ? "left" : "right";
    byId("object-pin-label").textContent = title(state.selected.name);
  }
  for (const button of byId("camera-choices").children) {
    button.setAttribute("aria-pressed", String(button.dataset.camera === view.id));
  }
}

function partSpec(key) {
  return state.scene.interactive_parts?.find((item) => item.id === key);
}

function renderDrawer() {
  const frame = drawer.frame;
  const live = Boolean(frame || drawer.loading);
  byId("observer-frame").hidden = byId("camera-choices").hidden = live;
  byId("interaction-frame").hidden = !frame;
  byId("drawer-empty").hidden = Boolean(frame) || !drawer.loading;
  byId("live-tools").hidden = !live;
  byId("stop-drawer").hidden = !frame;
  if (!live) return;
  byId("view-empty").hidden = byId("view-download").hidden = true;
  const name = frame?.object ? title(frame.object) : partSpec(frame?.part)?.name || "Kitchen";
  byId("view-label").textContent = `${name} · live native view`;
  if (!frame) return;
  const image = byId("drawer-image");
  image.alt = `Live native view · ${name}`;
  const source = "data:image/jpeg;base64," + frame.image;
  if (image.getAttribute("src") !== source) image.src = source;
  const marker = (id, point) => {
    const element = byId(id);
    element.hidden = !point || point.some((coordinate) => coordinate < 0 || coordinate > 1);
    if (point) {
      element.style.left = `${point[0] * 100}%`;
      element.style.top = `${point[1] * 100}%`;
    }
  };
  marker("drawer-handle", frame.object || state.part !== frame.part ? null : frame.handle);
  byId("drawer-handle").setAttribute("aria-label", `Drag handle · ${name}`);
  marker("live-object-pin", frame.blocked_by || state.selected?.name !== frame.object ? null : frame.item_pin);
  const percent = Math.round(frame.fraction * 100);
  if (!drawer.drag && !drawer.sending) byId("drawer-travel").value = percent;
  const position = frame.angle_deg == null ? `${Math.round(frame.travel_m * 1000)} mm` : `${Math.round(frame.angle_deg)}°`;
  byId("drawer-reading").value = `${percent}% of available opening · ${position}`;
}

function closeDrawer() {
  const session = drawer.frame?.session;
  drawer.frame = drawer.pending = drawer.drag = null;
  if (session) fetch(`/api/kitchen/interaction/${session}/stop`, {
    method: "POST", keepalive: true,
  }).catch(() => {});
}

const drawerRequest = (url, value) => request(url, {
  method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(value),
});

function acceptFrame(frame, selectFromScene = false) {
  drawer.frame = frame;
  if (selectFromScene) {
    state.selected = state.scene.objects.find((item) => item.name === frame.object) || null;
    state.part = state.selected ? null : frame.part;
    if (state.part) byId("fixture-group").open = true;
    rememberSelection();
    markSelected();
  }
  byId("drawer-status").textContent = frame.message || "Live · native physics";
  renderDrawer();
  renderObjectDetail();
}

async function sendLive(command) {
  return drawerRequest(`/api/kitchen/interaction/${drawer.frame.session}`, command);
}

function selection(item = state.selected) {
  return item ? { object: item.name, view: bestView(item).id } : { part: state.part };
}

async function openLive(target) {
  drawer.loading = true;
  byId("drawer-status").textContent = "Starting MuJoCo…";
  renderDrawer();
  try {
    return await drawerRequest("/api/kitchen/interaction", {
      seed: Number(byId("scene-seed").value), ...target,
    });
  } finally {
    drawer.loading = false;
  }
}

async function perform(action) {
  if (drawer.sending) return;
  drawer.sending = true;
  showNotice();
  renderObjectDetail();
  try {
    await action();
  } catch (error) {
    if (error.message.includes("session ended") || error.message.includes("did not respond")) closeDrawer();
    showNotice(error.message);
  } finally {
    drawer.sending = false;
    renderDrawer();
    renderCamera();
    renderObjectDetail();
  }
}

async function selectLive(target) {
  if (!drawer.frame) acceptFrame(await openLive(target));
  else if (target.part ? target.part !== drawer.frame.part || drawer.frame.object : target.object !== drawer.frame.object) {
    acceptFrame(await sendLive(target));
  }
}

function queueDrawer(value) {
  if (!drawer.frame || !state.part) return;
  drawer.pending = Math.max(0, Math.min(1, value));
  if (drawer.sending) return;
  perform(async () => {
    while (drawer.pending !== null && drawer.frame) {
      const fraction = drawer.pending;
      drawer.pending = null;
      acceptFrame(await sendLive({ fraction }));
    }
  });
}

function storageGate(item) {
  if (drawer.frame?.object === item.name) return drawer.frame.blocked_by;
  const bay = state.scene.storage?.[item.station];
  const parts = bay?.kind === "refrigerator" ? ["fridge"] :
    bay?.kind === "wall_cabinet" ? ["cupboard-left", "cupboard-right"] : [];
  return parts.find((key) => (drawer.frame?.part_positions?.[key] || 0) < .68);
}

function selectPart(key) {
  if (drawer.sending || drawer.frame?.held) return;
  state.selected = null;
  state.part = key;
  rememberSelection();
  markSelected();
  renderObjectDetail();
  if (drawer.frame) perform(() => selectLive({ part: key }));
  else {
    const view = { fridge: "fridge-open", freezer: "fridge-open", "cupboard-left": "cupboard-open", "cupboard-right": "cupboard-open" };
    // Keep stored goods concealed in the saved view until an explicit action.
    state.camera = view[key] ? (key.startsWith("cupboard") ? "pantry-detail" : "entry-view") : "prep-detail";
    rememberSelection();
    renderCamera();
  }
}

function normalizedPoint(event, element) {
  const rect = element.getBoundingClientRect();
  return [Math.max(0, Math.min(1, (event.clientX - rect.left) / rect.width)),
          Math.max(0, Math.min(1, (event.clientY - rect.top) / rect.height))];
}

function setupDrawer() {
  byId("start-drawer").onclick = () => perform(() => selectLive(selection()));
  byId("stop-drawer").onclick = () => {
    if (drawer.sending) return;
    closeDrawer();
    renderDrawer();
    renderCamera();
    renderObjectDetail();
  };
  for (const [id, action] of [["asset-pick", "pick"], ["asset-place", "place"], ["asset-drop", "drop"]]) {
    byId(id).onclick = () => perform(async () => {
      await selectLive(selection());
      acceptFrame(await sendLive({ action }));
    });
  }
  for (const [id, fraction] of [["fixture-open", 1], ["fixture-close", 0]]) {
    byId(id).onclick = () => perform(async () => {
      await selectLive(selection());
      acceptFrame(await sendLive({ fraction }));
    });
  }
  byId("asset-gate").onclick = () => perform(async () => {
    const item = state.selected;
    const part = storageGate(item);
    if (!part) return;
    await selectLive({ part });
    acceptFrame(await sendLive({ fraction: 1 }));
    acceptFrame(await sendLive(selection(item)));
  });
  byId("aim-pad").querySelectorAll("button").forEach((button) => {
    button.onclick = () => perform(async () => acceptFrame(await sendLive({
      nudge: button.dataset.nudge.split(",").map(Number),
    })));
  });
  byId("interaction-frame").onclick = (event) => {
    if (!drawer.frame || event.target.closest("button")) return;
    const point = normalizedPoint(event, byId("interaction-frame"));
    const selecting = !drawer.frame.held;
    perform(async () => acceptFrame(await sendLive({ point }), selecting));
  };
  byId("view-image").onclick = (event) => {
    const [x, y] = normalizedPoint(event, byId("view-image"));
    const pins = imageEvidence()?.observer_pins?.[currentView().id] || {};
    const nearby = Object.entries(pins).map(([name, p]) => [name, Math.hypot(x - p.x, y - p.y)])
      .sort((a, b) => a[1] - b[1])[0];
    if (nearby?.[1] < .04) selectObject(state.scene.objects.find((item) => item.name === nearby[0]));
  };
  byId("drawer-travel").oninput = (event) => queueDrawer(Number(event.target.value) / 100);
  const handle = byId("drawer-handle");
  handle.onpointerdown = (event) => {
    if (!drawer.frame || !event.isPrimary) return;
    const rect = byId("interaction-frame").getBoundingClientRect();
    const [ax, ay] = drawer.frame.drag_axis;
    drawer.drag = { x: event.clientX, y: event.clientY, f: drawer.frame.fraction, dx: ax * rect.width, dy: ay * rect.height };
    handle.setPointerCapture(event.pointerId);
  };
  handle.onpointermove = (event) => {
    const d = drawer.drag;
    if (!d || !handle.hasPointerCapture(event.pointerId)) return;
    const delta = ((event.clientX - d.x) * d.dx + (event.clientY - d.y) * d.dy) / (d.dx ** 2 + d.dy ** 2);
    if (Number.isFinite(delta)) queueDrawer(d.f + delta);
  };
  handle.onlostpointercapture = () => { drawer.drag = null; renderDrawer(); };
  handle.onkeydown = (event) => {
    if (!drawer.frame || !["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) return;
    event.preventDefault();
    const target = { Home: 0, End: 1, ArrowLeft: drawer.frame.fraction - .1, ArrowRight: drawer.frame.fraction + .1 };
    queueDrawer(target[event.key]);
  };
  window.addEventListener("pagehide", closeDrawer);
  window.addEventListener("pageshow", () => { renderCamera(); renderObjectDetail(); });
}

function bestView(item) {
  const pins = imageEvidence()?.observer_pins || {};
  const ranked = state.scene.views.slice().sort((left, right) => {
    const size = (view) => pins[view.id]?.[item.name]?.visible_pixels || 0;
    return size(right) - size(left);
  });
  return ranked.find((view) => view.stations?.includes(item.station) && pins[view.id]?.[item.name])
    || ranked.find((view) => pins[view.id]?.[item.name])
    || ranked.find((view) => view.stations?.includes(item.station))
    || ranked[0];
}

function renderObjectDetail() {
  const item = state.selected, part = partSpec(state.part);
  const frame = drawer.frame;
  const held = Boolean(item && frame?.held === item.name);
  const current = item && frame?.object === item.name;
  const gate = item && storageGate(item);
  const busy = drawer.sending || drawer.loading;
  const ready = Boolean(state.scene.runtime_ready);
  const describe = (id, shown, enabled = true) => {
    byId(id).hidden = !shown;
    byId(id).disabled = busy || !enabled;
  };
  byId("object-detail").hidden = !item && !part;
  if (!item && !part) return;
  byId("detail-name").textContent = item ? title(item.name) : part.name;
  const receipt = state.job?.summary || state.scene.showcase_summary;
  const measured = item && receipt?.runs[0]?.items.find((row) => row.name === item.name);
  const details = item ? [zoneLabel(item.station)] : ["Native fixture"];
  if (current) {
    details.length = 0;
    details.push(held ? "Held · click in the scene or use the arrow buttons to move" :
      gate ? "Inside closed storage" : frame.item_supported ? "Resting on a surface" : "Loose object");
  } else if (measured) {
    details.push(measured.passed ? "Support verified" : "Support check needs review");
    details.push(`${Math.round(measured.native_mass_kg * 1000)} g in simulation`);
  }
  byId("detail-location").textContent = details.join(" · ");
  describe("show-location", Boolean(item && !frame && !drawer.loading));
  describe("start-drawer", !frame, ready);
  describe("asset-pick", Boolean(item && !held && !gate), ready);
  const gatePart = partSpec(gate);
  if (gatePart) byId("asset-gate").textContent = `Open ${gatePart.name.toLowerCase()} first`;
  describe("asset-gate", Boolean(item && !held && gatePart), ready);
  describe("asset-place", held);
  describe("asset-drop", held);
  byId("aim-pad").hidden = !held;
  byId("aim-pad").querySelectorAll("button").forEach((button) => { button.disabled = busy; });
  const fraction = frame?.part_positions?.[state.part] || 0;
  describe("fixture-open", Boolean(part), ready && fraction < .97);
  describe("fixture-close", Boolean(part), ready && fraction > .025);
  byId("drawer-controls").hidden = !part || frame?.part !== part.id || Boolean(frame.object);
  byId("clear-selection").disabled = busy || held;
  byId("stop-drawer").disabled = busy;
}

function locateSelection() {
  if (!state.selected) return;
  state.camera = bestView(state.selected).id;
  rememberSelection();
  renderCamera();
  byId("camera-choices").querySelector('[aria-pressed="true"]')
    ?.scrollIntoView({ block: "nearest", inline: "nearest" });
}

function markSelected() {
  for (const card of byId("object-list").querySelectorAll("button")) {
    card.setAttribute("aria-pressed", String(card.dataset.object === state.selected?.name));
  }
  for (const card of byId("fixture-list").querySelectorAll("button")) {
    card.setAttribute("aria-pressed", String(card.dataset.part === state.part));
  }
}

function selectObject(item) {
  if (drawer.sending || drawer.frame?.held) return;
  state.part = null;
  state.selected = item;
  markSelected();
  renderObjectDetail();
  if (item) {
    locateSelection();
    if (drawer.frame) perform(() => selectLive(selection()));
  } else {
    rememberSelection();
    renderCamera();
  }
}

function stationsForFilter() {
  if (state.filter === "all") return null;
  if (!state.filter.startsWith("view:")) return new Set([state.filter]);
  const scoped = state.scene.views.find((view) => viewFilter(view) === state.filter);
  return scoped ? new Set(scoped.stations) : null;
}

function applyFilter(filter) {
  state.filter = filter;
  byId("zone-choices").value = filter;
  const stations = stationsForFilter();
  if (state.selected && stations && !stations.has(state.selected.station)) state.selected = null;
  rememberSelection();
  renderCamera();
  renderObjectDetail();
  renderInventory();
}

function chooseCamera(view) {
  state.camera = view.id;
  applyFilter(viewFilter(view));
}

function renderInventory() {
  const filter = byId("object-search").value.toLowerCase().trim();
  const list = byId("object-list");
  const stations = stationsForFilter();
  const fixtures = (state.scene.interactive_parts || []).filter((part) => part.name.toLowerCase().includes(filter));
  byId("fixture-count").textContent = fixtures.length;
  byId("fixture-group").hidden = !fixtures.length;
  if (filter && fixtures.length) byId("fixture-group").open = true;
  byId("fixture-list").replaceChildren(...fixtures.map((item) => {
    const entry = document.createElement("li"), name = document.createElement("strong");
    const button = document.createElement("button"), detail = document.createElement("span");
    name.textContent = item.name;
    detail.textContent = item.kind;
    button.type = "button";
    button.dataset.part = item.id;
    button.setAttribute("aria-pressed", String(state.part === item.id));
    button.onclick = () => selectPart(item.id);
    button.append(name, detail);
    entry.append(button);
    return entry;
  }));
  const items = state.scene.objects.filter((object) => {
    const matches = title(object.name + " " + object.asset.split("/")[1]).includes(filter);
    return matches && (!stations || stations.has(object.station));
  });
  list.replaceChildren(...items.map((item) => {
    const entry = document.createElement("li"), name = document.createElement("strong");
    const button = document.createElement("button");
    const detail = document.createElement("span");
    name.textContent = title(item.name);
    detail.textContent = zoneLabel(item.station);
    entry.title = item.asset;
    button.type = "button";
    button.dataset.object = item.name;
    button.setAttribute("aria-pressed", String(state.selected?.name === item.name));
    button.addEventListener("click", () => selectObject(item));
    button.append(name, detail);
    entry.append(button);
    return entry;
  }));
  byId("no-objects").hidden = items.length > 0;
  const total = state.scene.objects.length;
  byId("object-count").textContent = items.length === total ? total : `${items.length} of ${total}`;
  byId("type-count").textContent = new Set(items.map((item) => item.asset.split("/")[1])).size;
  list.parentElement.scrollTop = 0;
}

function setupInspector() {
  const tabs = [...document.querySelectorAll(".inspector-tabs [role=tab]")];
  function activate(tab, focus = false) {
    for (const item of tabs) {
      const current = item === tab;
      item.setAttribute("aria-selected", String(current));
      item.tabIndex = current ? 0 : -1;
      byId(item.getAttribute("aria-controls")).hidden = !current;
    }
    if (focus) tab.focus();
  }
  for (const [index, tab] of tabs.entries()) {
    tab.addEventListener("click", () => activate(tab));
    tab.addEventListener("keydown", (event) => {
      const next = {
        ArrowRight: (index + 1) % tabs.length,
        ArrowLeft: (index + tabs.length - 1) % tabs.length,
        Home: 0,
        End: tabs.length - 1,
      }[event.key];
      if (next === undefined) return;
      event.preventDefault();
      activate(tabs[next], true);
    });
  }
}

function setupFullscreen() {
  const button = byId("fullscreen");
  if (!document.fullscreenEnabled || !document.documentElement.requestFullscreen) return;
  function update() {
    byId("fullscreen-label").textContent = document.fullscreenElement ? "Exit full screen" : "Full screen";
  }
  document.addEventListener("fullscreenchange", update);
  button.hidden = false;
  button.addEventListener("click", async () => {
    try {
      if (document.fullscreenElement) await document.exitFullscreen();
      else await document.documentElement.requestFullscreen();
    } catch {
      showNotice("This browser could not enter full screen.");
    }
  });
}

function renderCheck() {
  const { job, scene } = state;
  const pending = job && active.has(job.status);
  byId("check-tab").dataset.running = String(Boolean(pending));
  const tag = byId("status-tag"), msg = byId("check-message"), log = byId("check-log");
  const receiptLink = byId("check-receipt");
  byId("run-check").disabled = Boolean(pending) || !scene.runtime_ready;
  byId("scene-seed").disabled = Boolean(pending);
  byId("stop-check").hidden = !pending || job.status === "stopping";
  log.hidden = !job;
  if (job) log.href = "/api/runs/" + job.id + "/files/run.log";
  receiptLink.hidden = !job?.summary;
  if (job?.summary) receiptLink.href = "/api/runs/" + job.id + "/files/summary.json";
  const result = (job && job.summary?.runs[0]) || (!job && scene.showcase_summary?.runs[0]);
  const counts = result
    ? `${result.items.filter((item) => item.passed).length}/${result.items.length} objects settled on their intended surfaces. `
    : "";
  const fixtures = result?.appliance_visibility
    ? (result.appliance_visibility.passed ? "The appliance visibility check passed. " : "An appliance visibility check failed. ")
    : "";
  const doorPaths = Object.values(result?.door_paths || {});
  const doors = doorPaths.length
    ? (doorPaths.every((row) => row.passed) ? "Sampled door paths clear. " : "A door path needs review. ")
    : "";
  const renderFailed = job?.summary?.rendering?.status === "failed";
  tag.dataset.state = job?.status || "ready";
  if (pending) {
    tag.textContent = job.status === "stopping" ? "Stopping" : "Checking";
    const elapsed = Math.max(0, Math.floor(Date.now() / 1000 - job.created_at));
    msg.textContent = `${job.message} ${elapsed}s elapsed. The saved view stays available.`;
  } else if (job) {
    tag.textContent = { complete: renderFailed ? "Physics passed" : "Passed", error: "Needs review", cancelled: "Stopped", interrupted: "Interrupted" }[job.status] || job.status;
    const cameraStatus = renderFailed && job.status !== "complete" ? "Camera rendering also failed. " : "";
    msg.textContent = counts + fixtures + doors + cameraStatus + (job.status !== "complete" || renderFailed ? job.message : `Seed ${job.seed}.`);
  } else if (!scene.runtime_ready) {
    tag.textContent = "Preview only";
    msg.textContent = "Testing needs the installed native RoboCasa runtime. Open this app from the configured workstation checkout.";
  } else if (counts) {
    tag.textContent = "Saved check";
    msg.textContent = counts + fixtures + doors + "Run a fresh scene check to try another seed.";
  } else {
    tag.textContent = "Ready";
    msg.textContent = "Choose a seed to run a fresh check.";
  }
}

async function track(job) {
  state.job = job;
  renderCheck();
  if (!active.has(job.status)) {
    renderCamera();
    renderObjectDetail();
    return;
  }
  clearTimeout(state.poll);
  state.poll = setTimeout(async () => {
    try {
      await track(await request("/api/runs/" + job.id));
    } catch (error) {
      showNotice(error.message);
      state.poll = setTimeout(() => track(job), 2000);
    }
  }, 850);
}

async function init() {
  const scene = await request("/api/kitchen");
  if (!scene.available) {
    showNotice("Open RoboScenario from the workstation checkout to use its kitchen scene.");
    return;
  }
  state.scene = scene;
  const requested = new URLSearchParams(location.search);
  const requestedView = requested.get("view");
  if (scene.views.some((view) => view.id === requestedView)) state.camera = requestedView;
  state.selected = scene.objects.find((item) => item.name === requested.get("object")) || null;
  byId("view-image").addEventListener("load", renderCamera);
  byId("view-image").addEventListener("error", () => {
    byId("view-image").hidden = byId("object-pin").hidden = byId("view-download").hidden = true;
    byId("view-empty").hidden = false;
    byId("view-empty").textContent = "This view did not load. Switch cameras or run a fresh scene check.";
  });
  byId("footprint").textContent = `${scene.dimensions_m[0]} × ${scene.dimensions_m[1]} m`;
  for (const view of scene.views) {
    const button = choice(view.label, view.id === state.camera, () => chooseCamera(view));
    button.dataset.camera = view.id;
    byId("camera-choices").append(button);
  }
  byId("scene-seed").replaceChildren(...scene.seeds.map((seed) => new Option(seed, seed)));
  if (scene.latest) byId("scene-seed").value = scene.latest.seed;
  const usedZones = new Set(scene.objects.map((item) => item.station));
  const zones = [...scene.stations.map((item) => item.name), ...Object.keys(scene.storage || {})];
  const zonePicker = byId("zone-choices");
  const cameraOptions = document.createElement("optgroup");
  cameraOptions.label = "Camera views";
  for (const view of scene.views.filter((view) => view.stations?.length)) {
    cameraOptions.append(new Option(`View · ${view.label}`, viewFilter(view)));
  }
  const stationOptions = document.createElement("optgroup");
  stationOptions.label = "Stations";
  stationOptions.append(...zones
    .filter((zone) => usedZones.has(zone))
    .map((zone) => {
      const label = zoneLabel(zone);
      return new Option(label[0].toUpperCase() + label.slice(1), zone);
    }));
  zonePicker.replaceChildren(new Option("All stations", "all"), cameraOptions, stationOptions);
  const requestedFilter = requested.get("filter");
  state.filter = [...zonePicker.options].some((option) => option.value === requestedFilter)
    ? requestedFilter : viewFilter(currentView());
  zonePicker.value = state.filter;
  zonePicker.addEventListener("change", () => {
    const view = scene.views.find((view) => viewFilter(view) !== "all" && viewFilter(view) === zonePicker.value);
    if (view) chooseCamera(view);
    else applyFilter(zonePicker.value);
  });
  byId("object-search").addEventListener("input", renderInventory);
  byId("show-location").addEventListener("click", locateSelection);
  byId("clear-selection").addEventListener("click", () => {
    const row = byId("object-list").querySelector('[aria-pressed="true"]');
    selectObject(null);
    (row || byId("object-search")).focus({ preventScroll: true });
  });
  byId("scene-check").addEventListener("submit", async (event) => {
    event.preventDefault();
    showNotice();
    byId("run-check").disabled = true;
    try {
      const launch = await request("/api/kitchen/checks", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ seed: Number(byId("scene-seed").value) }),
      });
      await track(launch);
    } catch (error) {
      showNotice(error.message);
      renderCheck();
    }
  });
  byId("stop-check").addEventListener("click", async () => {
    try {
      const result = await request("/api/runs/" + state.job.id + "/stop", { method: "POST" });
      await track(result);
    } catch (error) {
      showNotice(error.message);
    }
  });
  setupInspector();
  setupDrawer();
  setupFullscreen();
  byId("studio").hidden = false;
  renderCamera();
  renderInventory();
  renderObjectDetail();
  if (scene.latest) await track(scene.latest);
  else renderCheck();
}

init().catch((error) => showNotice(error.message));
