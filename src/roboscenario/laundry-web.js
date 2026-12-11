"use strict";

const byId = (id) => document.getElementById(id);
const roomKind = document.documentElement.dataset.room || "laundry";
const endpoint = `/api/${roomKind}/interaction`;
const actions = [...document.querySelectorAll("[data-action]")];
const cameras = [...document.querySelectorAll("[data-camera]")];
let stations = {
  washer: "Washer", basket: "Basket cart", counter: "Appliance worktop",
  sink: "Sink", supplies: "Supply shelf", folding: "Folding station",
  storage: "Wall cupboard", drying: "Drying rack",
};
let viewStations = {
  overview: Object.keys(stations), transfer: ["washer", "basket", "counter"],
  storage: ["sink", "storage"], folding: ["folding"],
  supplies: ["supplies"], cupboard: ["storage"],
};
let scene, frame, busy = false, selected = null, viewId = "overview";
let robotJob = null, robotRecording = null, robotTimer = null;
let robotDismissed = false;
let cleanupPreview = false;
let robotView = null, robotViewTimer = null, robotControlMode = "base", robotGrip = -1;
const robotKeys = new Set();
let sceneDrag = null, sceneOrbitCommand = null;
let manualTimer = null, manualPoll = null;
const robotViewEndpoint = `/api/${roomKind}/robot-view`;

const robotKey = `roboscenario.${roomKind}.robot-trial`;
function mobileCleanup() { return robotJob?.kind === "household-cleanup"; }
function robotRecordingReady() { return Boolean(robotJob?.summary) && (!mobileCleanup() || robotJob.summary.camera_samples > 0); }
function robotTrialPath() { return `/api/${roomKind}/${mobileCleanup() ? "cleanup-trials" : "robot-trials"}/${robotJob.id}`; }
function robotActive() { return robotJob && ["queued", "preparing", "running", "stopping"].includes(robotJob.status); }
function graspActive() { return ["planning", "running"].includes(robotView?.grasp?.status); }
async function graspToy(asset) {
  robotKeys.clear();
  robotView = await request(`${robotViewEndpoint}/${robotView.session}`, {grasp:asset});
  byId("robot-grasp-toy").value = asset;
  tab("controls-tab");
}

function entries() {
  return [...scene.fixtures.map(x => ({ ...x, fixed: true })), ...scene.assets.map(x => ({...x, name:robotView?.asset_labels?.[x.id] || x.name}))];
}
function viewFor(item) {
  if (scene?.asset_views) return item.fixed ? item.view : scene.asset_views[item.id];
  return item.fixed ? item.view : {
    washer: "transfer", basket: "transfer", counter: "transfer", sink: "storage",
    supplies: "supplies", folding: "folding", storage: "cupboard", drying: "overview",
  }[item.station];
}
function saveSelection() {
  try { localStorage.setItem(`roboscenario.${roomKind}.selection`, JSON.stringify({ viewId, selected: selected?.id })); } catch {}
}
function message(text, error = false) {
  byId("message").textContent = text;
  byId("message").dataset.error = String(error);
}
async function request(url, body) {
  const response = await fetch(url, body === undefined ? { cache: "no-store" } : {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
  });
  if (response.status === 204) return null;
  const value = await response.json();
  if (!response.ok) throw Object.assign(new Error(value.detail || "The laundry request did not complete."), { status: response.status });
  return value;
}
async function start() {
  if (robotView) throw new Error("End robot view before starting manual live view.");
  if (robotActive()) throw new Error("Finish or stop the robot trial before starting live view.");
  robotRecording = null;
  cleanupPreview = false;
  robotDismissed = true;
  if (!frame) {
    const selection = { seed: Number(byId("seed").value), view: viewId };
    if (scene.asset_profile === "scanned") selection.assets = "scanned";
    if (scene.layout && scene.layout !== "original") selection.layout = scene.layout;
    frame = await request(endpoint, selection);
  }
}
async function send(body) {
  if (manualPoll) await manualPoll;
  await start();
  frame = await request(`${endpoint}/${frame.session}`, body);
  if (scene?.kind && body.action === "put-away") viewId = frame.view;
}
async function focusSelected() {
  if (selected) await send({ focus: selected.id });
}
async function perform(task, waiting) {
  if (busy) return;
  busy = true;
  render();
  message(waiting);
  try {
    if (manualPoll) await manualPoll;
    await task();
    message(robotView ? robotView.message : frame ? frame.message || "Live view ready. Select an asset to interact." : "Saved view · choose an asset or start live view.");
  } catch (error) {
    if ([404, 503].includes(error.status)) frame = null;
    message(error.message, true);
  } finally {
    busy = false;
    saveSelection();
    render();
  }
}
function scheduleManualFrame() {
  clearTimeout(manualTimer);
  if (busy || manualPoll || !frame?.simulation_running || robotView) return;
  manualTimer = setTimeout(async () => {
    if (busy || !frame?.simulation_running || robotView) return;
    const session = frame.session;
    manualPoll = (async () => {
      try {
        const next = await request(`${endpoint}/${session}`, {action:"frame"});
        if (frame?.session === session) {
          const previousMessage = frame.message;
          frame = next;
          if (!busy && next.message && next.message !== previousMessage) message(next.message);
        }
      } catch (error) {
        if (frame?.session === session) {
          frame = null;
          message(error.message, true);
        }
      }
    })();
    await manualPoll;
    manualPoll = null;
    render();
  }, 120);
}
function tab(id) {
  for (const [button, panel] of [["assets-tab", "inventory"], ["controls-tab", "room-controls"]]) {
    const active = id === button;
    byId(button).setAttribute("aria-selected", String(active));
    byId(button).tabIndex = active ? 0 : -1;
    byId(panel).hidden = !active;
  }
}
async function select(item) {
  robotRecording = null;
  cleanupPreview = false;
  robotDismissed = true;
  if (frame?.held && frame.held !== item.id) throw new Error("Place or drop the held item before switching assets.");
  if (robotView) robotView = await request(`${robotViewEndpoint}/${robotView.session}`, {focus:item.id});
  else if (frame) await send({ focus: item.id });
  selected = item;
  viewId = viewFor(item);
}
function inventory() {
  if (!scene) return;
  const model = selected && (robotView ? robotView.asset_models : scene.asset_models)?.[selected.id];
  byId("asset-model").hidden = !model;
  byId("asset-model").textContent = model ? [model.representation, model.visual_triangles ? `${model.visual_triangles.toLocaleString()} visual triangles` : null, model.source, model.license].filter(Boolean).join(" · ") : "";
  const query = byId("asset-search").value.trim().toLowerCase();
  const filter = byId("zone-choices").value;
  const matching = entries().filter(item => {
    const location = item.fixed ? scene.views.find(x => x.id === item.view)?.label : stations[item.station];
    if (!`${item.name} ${location} ${item.kind || "fixture"}`.toLowerCase().includes(query)) return false;
    if (filter === "all") return true;
    if (filter === "view") return viewId === "overview" || (item.fixed ? item.view === viewId || viewId === "cupboard" && item.id === "storage" : viewStations[viewId].includes(item.station));
    return item.fixed ? viewStations[item.view].includes(filter) : item.station === filter;
  });
  byId("asset-count").textContent = `${scene.assets.length} objects`;
  byId("fixture-count").textContent = String(scene.fixtures.length);
  function list(fixed) {
    return matching.filter(x => Boolean(x.fixed) === fixed).map(item => {
      const li = document.createElement("li"), b = document.createElement("button");
      b.type = "button"; b.dataset.asset = item.id;
      b.setAttribute("aria-pressed", String(selected?.id === item.id));
      const label = document.createElement("strong"), meta = document.createElement("span");
      label.textContent = item.name;
      meta.textContent = item.fixed ? item.switch ? "Switchable" : item.joint ? "Articulated" : "Surface" : stations[item.station];
      b.append(label, meta); b.disabled = busy || Boolean(frame?.held && frame.held !== item.id);
      b.onclick = async () => {
        await perform(() => select(item), "Selecting asset…");
        if (matchMedia("(max-width:700px)").matches) byId("asset-detail").scrollIntoView({block:"nearest"});
      };
      li.append(b); return li;
    });
  }
  byId("fixture-list").replaceChildren(...list(true));
  byId("asset-list").replaceChildren(...list(false));
  if (query && matching.some(x => x.fixed)) byId("fixture-group").open = true;
  byId("no-assets").hidden = matching.length > 0;
  byId("asset-detail").hidden = !selected;
  if (!selected) return;
  byId("asset-name").textContent = robotView?.asset_labels?.[selected.id] || selected.name;
  const measured = frame?.assets?.find(x => x.id === selected.id);
  let status = "Fixed work surface";
  if (selected.switch) {
    const power = frame?.fixture_states?.[selected.id];
    status = power === undefined ? "Switchable device" : power ? "Power on" : "Power off";
    if (selected.id.endsWith("-drum")) {
      const drum = frame?.drums?.[selected.id.split("-")[0]];
      status = drum ? `${drum.speed_rpm.toFixed(1)} rpm · ${drum.running ? "Spinning" : "Stopped"}` : "Powered drum · door interlock";
    }
  } else if (selected.joint) {
    const key = selected.joint;
    if (scene.kind) {
      const fraction = frame?.fixture_states?.[selected.id];
      const reading = frame?.fixture_readings?.[selected.id];
      status = reading ? `${reading.value.toFixed(reading.unit === "mm" ? 0 : 1)}${reading.unit} open` :
        fraction === undefined ? "Articulated fixture" : `${Math.round(fraction * 100)}% open`;
    } else if (key.startsWith("drawer_")) {
      const meters = frame?.drawer_travel_m?.[key.replace("drawer_", "")];
      status = meters === undefined ? "Sliding drawer" : `${Math.round(meters * 1000)} mm open`;
    } else {
      const degrees = key === "washer" ? frame?.door_deg : frame?.fixtures?.[key];
      status = degrees === undefined ? "Articulated fixture" : `${degrees.toFixed(1)}° open`;
    }
  }
  byId("asset-status").textContent = selected.fixed ? status :
    frame?.held === selected.id ? "Held · click in the scene or use the arrows to move" : measured ?
    `${stations[selected.station]} · ${Math.round(measured.mass_kg * 1000)} g · ${measured.supported ? "Supported" : "Not supported"}` :
    `${stations[selected.station]} · movable object`;
  const robotTask = scene.robot_trials?.find(task => task.asset === selected.id && !["basket", "close"].includes(task.goal));
  const robotPlace = scene.robot_trials?.find(task => task.asset === selected.id && task.goal === "basket");
  const robotClose = scene.robot_trials?.find(task => task.asset === selected.id && task.goal === "close");
  byId("asset-robot").hidden = !robotTask;
  byId("asset-robot").disabled = busy || Boolean(frame) || robotActive() || !scene.runtime_ready;
  byId("asset-robot").textContent = robotTask?.goal === "move" ? "Robot: push" : robotTask?.goal === "open" ? "Robot: open" : "Robot: pick up";
  byId("asset-robot").title = frame ? "End live view before starting a separate robot trial." : "Run a scripted Panda trial from a fresh scene.";
  byId("asset-robot-place").hidden = !robotPlace;
  byId("asset-robot-place").disabled = byId("asset-robot").disabled;
  byId("asset-robot-place").title = byId("asset-robot").title;
  byId("asset-robot-close").hidden = !robotClose;
  byId("asset-robot-close").disabled = byId("asset-robot").disabled;
  byId("asset-robot-close").title = frame ? byId("asset-robot").title : "Start from open storage in a fresh robot scene.";
  for (const id of ["asset-focus", "asset-pick", "asset-place", "asset-drop", "asset-put-away", "asset-open", "asset-close", "clear-selection"]) {
    byId(id).disabled = busy || id !== "asset-focus" && id !== "clear-selection" && !scene.runtime_ready;
  }
  byId("clear-selection").disabled = busy || Boolean(frame?.held);
  byId("asset-pick").hidden = selected.fixed || Boolean(frame?.held);
  byId("asset-place").hidden = byId("asset-drop").hidden = frame?.held !== selected.id;
  byId("asset-move").hidden = frame?.held !== selected.id;
  byId("asset-put-away").hidden = !selected.put_away || frame?.held !== selected.id;
  byId("asset-open").hidden = byId("asset-close").hidden = !selected.joint && !selected.switch;
  const gate = scene.kind ? (frame ? measured?.blocked_by : selected.gate) : measured?.blocked_by || (selected.station === "storage" && (!frame || frame.fixtures.storage < 66) ? "storage" :
    selected.id === "practice_block" && (!frame || frame.stored && !frame.door_open) ? "washer" : null);
  if (gate) {
    byId("asset-pick").hidden = true;
    byId("asset-open").hidden = false;
    byId("asset-open").textContent = scene.kind ? `Open ${scene.fixtures.find(x => x.id === gate)?.name || "storage"}` : gate === "storage" ? "Open cupboard" : gate === "dryer" ? "Open dryer" : "Open washer";
    byId("asset-open").dataset.gate = gate;
  } else {
    byId("asset-open").textContent = selected.open_label || (selected.joint === "tap" ? "Turn lever" : "Open");
    delete byId("asset-open").dataset.gate;
  }
  byId("asset-close").textContent = selected.close_label || (selected.joint === "tap" ? "Return lever" : "Close");
  byId("asset-pick").textContent = robotView ? "Grasp with rover" : "Pick up";
  if (robotView) {
    const supported = robotView.grasp_toys?.includes(selected.id);
    byId("asset-pick").hidden = !supported;
    byId("asset-pick").disabled = busy || graspActive() || robotGrip > 0;
    for (const id of ["asset-place", "asset-drop", "asset-put-away", "asset-open", "asset-close", "asset-robot", "asset-robot-place", "asset-robot-close", "asset-move"]) byId(id).hidden = true;
    if (robotView.grasp?.asset === selected.id) byId("asset-status").textContent = robotView.grasp.grasped ? "Gripped by the rover" : robotView.grasp.message;
  }
  if (selected.open_label && frame && !selected.switch) byId("asset-status").textContent += frame.fixture_states?.[selected.id] ? " · Light on" : " · Light off";
}
function render() {
  if (!scene) return;
  byId("room-dimensions").textContent = scene.room_dimensions_m ? `${scene.room_dimensions_m.join(" × ")} m` : "";
  byId("detail-snapshot").hidden = !scene.detailed_rendering || Boolean(robotView);
  byId("detail-snapshot").disabled = busy || robotActive();
  byId("studio").setAttribute("aria-busy", String(busy));
  const view = scene.views.find(x => x.id === viewId);
  const progress = robotJob?.robot_progress;
  const liveSource = !robotDismissed && progress?.frame_ready ? `${robotTrialPath()}/frame?step=${progress.steps}&updated=${progress.updated_at}` : null;
  const previewSource = cleanupPreview ? (cleanupPreview === "final" ? scene.cleanup_preview?.frame_url : scene.cleanup_preview?.recording_url) : null;
  const primaryCamera = robotView?.primary_camera || "scene";
  const primaryFeed = robotView?.cameras?.[primaryCamera];
  const source = primaryFeed?.image ? "data:image/jpeg;base64," + primaryFeed.image : previewSource || robotRecording || liveSource || (frame?.image ? "data:image/jpeg;base64," + frame.image : view?.preview);
  byId("frame-wrap").classList.toggle("robot-recording", Boolean(previewSource || robotRecording || liveSource));
  byId("frame").hidden = !source;
  if (frame?.rendering && !robotView) byId("frame").alt = "Path-traced snapshot of the current native room and camera";
  byId("empty").hidden = Boolean(source);
  byId("empty").textContent = "Start live view to see this room.";
  if (source && byId("frame").getAttribute("src") !== source) byId("frame").src = source;
  byId("view-label").textContent = robotView ? `Live · ${primaryFeed?.name || "Front camera"}` : cleanupPreview ? (cleanupPreview === "final" ? "Recorded result · all six toys put away" : "Recorded cleanup example · six toys · 5× playback") : robotRecording ? (mobileCleanup() ? "Recorded mobile toy cleanup · 5× playback" : "Recorded scripted Panda trial") : liveSource ? `${robotActive() && progress.phase === "running" && Date.now()/1000 - progress.updated_at < 8 ? "Live" : mobileCleanup() && robotJob.summary?.passed ? "Final frame" : "Last frame"} · ${mobileCleanup() ? `scripted mobile robot · ${progress.completed}/${progress.total} toys put away` : `scripted Panda · step ${progress.steps}/${progress.max_steps}`}` : `${view?.label || "Room overview"}${frame ? " · Live" : ""}`;
  byId("studio").classList.toggle("robot-live-mode", Boolean(robotView));
  byId("studio").classList.toggle("front-camera-mode", Boolean(robotView) && primaryCamera === "front");
  byId("frame-wrap").parentElement.classList.toggle("robot-cameras", Boolean(robotView));
  byId("wrist-panel").hidden = !robotView;
  byId("main-camera-label").hidden = !robotView;
  byId("main-camera-label").textContent = primaryFeed?.name || "Front camera";
  byId("robot-camera-choices").hidden = !robotView;
  if (frame?.rendering && !robotView) byId("view-label").textContent = `Detailed snapshot · ${view?.label || viewId} · ${frame.rendering.wall_seconds.toFixed(1)} s render`;
  for (const name of ["front", "scene"]) {
    byId("robot-camera-" + name).setAttribute("aria-pressed", String(primaryCamera === name));
    byId("robot-camera-" + name).disabled = busy;
  }
  if (robotView) byId("frame").alt = primaryCamera === "front" ? "Native forward-facing camera mounted on the rover" : "External scene camera overlooking the room";
  if (robotView?.cameras?.wrist?.image) {
    const wristSource = "data:image/jpeg;base64," + robotView.cameras.wrist.image;
    if (byId("wrist-frame").getAttribute("src") !== wristSource) byId("wrist-frame").src = wristSource;
  }
  byId("view-download").hidden = !source;
  if (source) byId("view-download").href = source;
  byId("asset-pin").hidden = !frame?.pin || frame.selected !== selected?.id;
  if (frame?.pin) {
    byId("asset-pin").style.left = `${frame.pin.x * 100}%`;
    byId("asset-pin").style.top = `${frame.pin.y * 100}%`;
  }
  for (const b of document.querySelectorAll("[data-view]")) {
    b.disabled = busy || robotActive() && !robotDismissed;
    b.setAttribute("aria-pressed", String(b.dataset.view === viewId && !(robotView && primaryCamera === "front")));
  }
  byId("seed").disabled = busy || Boolean(frame) || Boolean(robotView) || robotActive() || !scene.runtime_ready;
  byId("start").hidden = Boolean(frame || robotView);
  byId("start").disabled = busy || Boolean(robotView) || robotActive() || !scene.runtime_ready;
  byId("stop").hidden = !frame;
  byId("stop").disabled = busy;
  for (const b of actions) b.disabled = busy || !frame || b.dataset.action === "transfer" && !(frame.door_open && frame.stored);
  for (const b of cameras) b.disabled = busy || !(frame || robotView) || Boolean(robotView && primaryCamera === "front");
  for (const b of document.querySelectorAll("[data-nudge]")) b.disabled = busy || !frame?.held;
  if (!scene.kind) {
    for (const name of ["dryer", "storage"]) byId(name + "-angle").textContent = frame?.fixtures ? `${frame.fixtures[name].toFixed(1)}°` : "—";
    byId("angle").textContent = frame ? `${frame.door_deg.toFixed(1)}°` : "—";
    byId("support").textContent = frame?.placed ? "Settled in basket" : frame?.stored ? "Inside washer" : frame ? "Outside target" : "—";
  }
  if (scene.kind) {
    const total = frame?.task?.total;
    byId("room-progress").hidden = !total;
    byId("task-score").hidden = !total;
    const score = `${frame?.task?.stored.length || 0} / ${total} toys put away`;
    byId("room-progress").textContent = score;
    byId("task-score").textContent = score;
    byId("robot-controls").hidden = !scene.robot_trials?.length;
    byId("robot-run").disabled = busy || Boolean(frame) || Boolean(robotView) || robotActive() || !scene.runtime_ready;
    byId("robot-task").disabled = busy || robotActive();
    byId("mobile-cleanup-controls").hidden = !scene.cleanup_available && !scene.robot_view_available;
    byId("mobile-cleanup-run").disabled = busy || Boolean(frame) || Boolean(robotView) || robotActive() || !scene.runtime_ready;
    byId("mobile-cleanup-watch").hidden = !scene.cleanup_preview || Boolean(robotView);
    byId("mobile-cleanup-watch").disabled = busy || Boolean(frame) || Boolean(robotView) || robotActive();
    byId("mobile-cleanup-run").hidden = !scene.cleanup_available;
    byId("robot-view-start").hidden = !scene.robot_view_available || Boolean(robotView);
    byId("robot-view-start").disabled = busy || Boolean(frame) || robotActive() || !scene.runtime_ready;
    byId("robot-assets-note").hidden = !robotView?.material_scope;
    byId("robot-assets-note").textContent = robotView?.material_scope || "";
    byId("robot-view-stop").hidden = !robotView;
    byId("robot-view-controls").hidden = !robotView;
    byId("robot-mode-base").setAttribute("aria-pressed", String(robotControlMode === "base"));
    byId("robot-mode-arm").setAttribute("aria-pressed", String(robotControlMode === "arm"));
    byId("robot-keyboard-help").textContent = robotControlMode === "base" ? "WASD: drive · Q/E: turn · Space: gripper" : "WASD: move arm · R/F: up/down · Q/E: rotate · Z/C: roll · T/G: tilt · Space: gripper";
    byId("robot-gripper").textContent = robotGrip > 0 ? "Open gripper" : "Close gripper";
    byId("robot-gripper").disabled = busy || graspActive();
    byId("robot-grasp").disabled = busy || graspActive() || robotGrip > 0 || !robotView?.grasp_toys?.length;
    byId("robot-grasp-controls").hidden = !robotView?.grasp_toys?.length && !robotView?.grasp;
    byId("robot-grasp-toy").disabled = busy || graspActive();
    byId("robot-grasp-cancel").hidden = !graspActive();
    byId("robot-grasp-cancel").disabled = busy;
    for (const button of document.querySelectorAll("[data-robot-key]")) button.disabled = busy || graspActive();
    byId("robot-grasp-status").hidden = !robotView?.grasp;
    if (robotView?.grasp) {
      const g = robotView.grasp;
      byId("robot-grasp-status").textContent = `${g.message}${g.grasped ? ` Both fingers in contact · ${(g.lift_m * 100).toFixed(1)} cm lifted.` : g.status === "complete" ? " Toy released." : ""}`;
    }
    byId("robot-wrist-controls").hidden = robotControlMode !== "arm";
    for (const button of document.querySelectorAll('[data-robot-key="KeyR"], [data-robot-key="KeyF"]')) button.hidden = robotControlMode !== "arm";
    if (robotView) byId("robot-live-status").textContent = robotView.message;
    byId("room-task").hidden = Boolean(robotView);
    byId("room-scope").hidden = Boolean(robotView);
    byId("mobile-cleanup-back").hidden = !cleanupPreview;
    byId("mobile-cleanup-result").hidden = !cleanupPreview;
    byId("mobile-cleanup-result").textContent = cleanupPreview === "final" ? "Replay example" : "Show result";
    const chosen = scene.robot_trials[Number(byId("robot-task").value)];
    byId("robot-task-note").textContent = chosen?.goal === "close" ? "Starts with this storage open in a fresh scene. The robot must close it and withdraw its hand." : chosen?.goal === "open" ? "Starts with this storage closed in a fresh scene. The robot must open it and withdraw its hand." : "";
    byId("robot-stop").hidden = !robotActive();
    byId("robot-stop").disabled = busy || robotJob?.status === "stopping";
    byId("robot-watch").hidden = !robotJob?.robot_progress?.frame_ready && !robotRecordingReady();
    byId("robot-watch").disabled = busy;
    byId("robot-watch").textContent = mobileCleanup() && !robotActive() ? "Replay recording" : "View robot";
    if (robotJob) {
      const row = robotJob.summary?.runs?.[0];
      const evidence = mobileCleanup() && robotJob.summary ? ` ${robotJob.summary.results?.filter(toy => toy.passed).length || 0}/6 toys placed. Final settling ${robotJob.summary.passed ? "passed" : "failed"}.` : trialEvidence(row, robotJob.goal);
      byId("robot-status").textContent = robotJob.message + evidence;
      if (!robotActive() && (mobileCleanup() ? scene.cleanup_task_revision : scene.robot_task_revision) && robotJob.task_revision !== (mobileCleanup() ? scene.cleanup_task_revision : scene.robot_task_revision)) byId("robot-status").textContent += " Saved result from a different task version.";
      if (robotActive() && progress) byId("robot-status").textContent += mobileCleanup() ? ` ${progress.completed}/${progress.total} toys put away · ${(scene.assets.find(item => item.id === progress.asset)?.name || progress.asset || "Preparing")} · ${progress.stage.replaceAll("-", " ")}.` : ` Step ${progress.steps}/${progress.max_steps} · ${progress.stage.replaceAll("-", " ")}.`;
      if (robotActive() && robotJob.goal === "move" && Number.isFinite(progress?.move_progress_m)) byId("robot-status").textContent += ` ${(progress.move_progress_m * 100).toFixed(1)} cm forward.`;
      if (robotActive() && !["open", "close", "move"].includes(robotJob.goal) && Number.isFinite(progress?.lift_m)) byId("robot-status").textContent += ` ${progress.grasped ? "Gripped" : progress.released ? "Hand released" : "Contact"} · ${(progress.lift_m * 100).toFixed(1)} cm above start.${progress.inside && progress.supported && progress.released ? " Settling in storage." : ""}`;
      if (robotActive() && Number.isFinite(progress?.fixture_fraction)) byId("robot-status").textContent += ` ${Math.round(Math.max(0, Math.min(1, progress.fixture_fraction)) * 100)}% open.`;
    } else byId("robot-status").textContent = frame ? "End live view before running the robot." : "Ready for a scripted robot trial.";
  }
  inventory();
  scheduleManualFrame();
}
function trialEvidence(row, goal) {
  if (!row) return "";
  if (["open", "close"].includes(goal)) {
    const travel = row.fixture_travel * (row.fixture_unit === "m" ? 100 : 180 / Math.PI);
    return ` Storage ${row.fixture_passed ? "passed" : "failed"}; ${(Math.max(0, Math.min(1, row.fixture_fraction)) * 100).toFixed(1)}% open; travel ${travel.toFixed(1)}${row.fixture_unit === "m" ? " cm" : "°"}. Handle contact ${row.handle_contact_passed ? "passed" : "failed"}.`;
  }
  if (goal === "move") return ` Movement ${row.move_passed ? "passed" : "failed"}; ${(row.move_progress_m * 100).toFixed(1)} cm forward.`;
  return ` Grasp ${row.grasp_passed ? "passed" : "failed"}; lift ${row.lift_passed ? "passed" : "failed"}; peak ${(row.peak_lift_m * 100).toFixed(1)} cm.${goal !== "lift" ? ` Placement ${row.placement_passed ? "passed" : "failed"}.` : ""}`;
}
function stopUrl() { return frame && `${endpoint}/${frame.session}/stop`; }
async function startRobotView() {
  cleanupPreview = false; robotRecording = null; robotDismissed = true;
  const selection = {seed:Number(byId("seed").value)};
  if (scene.asset_profile === "scanned") selection.assets = "scanned";
  if (scene.layout && scene.layout !== "original") selection.layout = scene.layout;
  robotView = await request(robotViewEndpoint, selection);
  robotGrip = robotView.gripper_closed ? 1 : -1;
  byId("robot-grasp-toy").replaceChildren(...(robotView.grasp_toys || []).map(id => new Option(robotView.asset_labels?.[id] || scene.assets.find(asset => asset.id === id)?.name || id, id)));
  robotKeys.clear(); viewId = scene.views.some(view => view.id === "play") ? "play" : "overview"; tab("controls-tab");
  robotViewLoop();
}
async function endRobotView() {
  clearTimeout(robotViewTimer); robotKeys.clear();
  const session = robotView?.session; robotView = null;
  if (session) await request(`${robotViewEndpoint}/${session}/stop`, {});
}
async function robotViewLoop() {
  clearTimeout(robotViewTimer);
  if (!robotView) return;
  if (busy) { robotViewTimer = setTimeout(robotViewLoop, 100); return; }
  const session = robotView.session;
  const axis = (positive, negative) => Number(robotKeys.has(positive)) - Number(robotKeys.has(negative));
  const movement = [axis("KeyW", "KeyS"), axis("KeyA", "KeyD"), axis("KeyQ", "KeyE")];
  const payload = sceneOrbitCommand ? {camera:sceneOrbitCommand} : { drive: robotControlMode === "base" ? movement : [0,0,0],
    arm: robotControlMode === "arm" ? [movement[0], movement[1], axis("KeyR", "KeyF"),axis("KeyZ", "KeyC"),axis("KeyT", "KeyG"),movement[2]] : [0,0,0,0,0,0], gripper: robotGrip };
  sceneOrbitCommand = null;
  try {
    const next = await request(`${robotViewEndpoint}/${session}`, payload);
    if (robotView?.session !== session) return;
    if (graspActive() || ["planning", "running"].includes(next.grasp?.status)) robotGrip = next.gripper_closed ? 1 : -1;
    robotView = next; message(next.message); render();
    robotViewTimer = setTimeout(robotViewLoop, 80);
  } catch (error) {
    robotKeys.clear();
    if (error.status === 404 || error.status === 503) robotView = null;
    message(error.message, true); render();
  }
}
async function launchRobotTrial() {
  const task = scene.robot_trials[Number(byId("robot-task").value)];
  robotRecording = null;
  cleanupPreview = false;
  robotDismissed = false;
  byId("robot-links").hidden = true;
  robotJob = await request(`/api/${roomKind}/robot-trials`, { asset: task.asset, goal: task.goal, seed: Number(byId("seed").value) });
  try { localStorage.setItem(robotKey, robotJob.id); } catch {}
  pollRobot(robotJob.id);
}
function watchCleanupExample() {
  if (!scene.cleanup_preview || frame || robotActive()) return;
  robotRecording = null;
  robotDismissed = true;
  cleanupPreview = "recording";
  render();
  message("Playing the existing recorded cleanup example. No new run has started.");
}
async function launchMobileCleanup() {
  robotRecording = null;
  cleanupPreview = false;
  robotDismissed = false;
  byId("robot-links").hidden = true;
  robotJob = await request(`/api/${roomKind}/cleanup-trials`, { seed: Number(byId("seed").value) });
  try { localStorage.setItem(robotKey, robotJob.id); } catch {}
  pollRobot(robotJob.id);
}
async function pollRobot(identity) {
  clearTimeout(robotTimer);
  try {
    const job = await request(`/api/runs/${identity}`);
    if (robotJob && robotJob.id !== identity) return;
    if (!["household-robot", "household-cleanup"].includes(job.kind) || job.room !== roomKind) throw new Error("This robot trial belongs to a different room.");
    if (!robotJob) {
      const task = scene.robot_trials.findIndex(task => task.asset === job.asset && task.goal === job.goal);
      if (task >= 0) byId("robot-task").value = task;
      if (scene.seeds.includes(job.seed)) byId("seed").value = job.seed;
    }
    robotJob = job;
    const ready = Boolean(job.summary) && !robotActive();
    byId("robot-links").hidden = !ready;
    byId("robot-episode").textContent = mobileCleanup() ? "Native trace" : "Episode";
    for (const [id, name] of [["robot-episode", mobileCleanup() ? "trace.json" : "episode.rwepisode"], ["robot-receipt", "trial.json"], ["robot-log", "run.log"]]) {
      byId(id).href = `/api/runs/${identity}/files/${name}`;
    }
    if (ready && !mobileCleanup() && robotRecordingReady() && !frame && !robotDismissed) robotRecording = `${robotTrialPath()}/recording`;
    render();
    if (robotActive()) robotTimer = setTimeout(() => pollRobot(identity), 1000);
  } catch (error) {
    byId("robot-status").textContent = error.message;
    if (error.status === 404) {
      robotJob = null;
      try { localStorage.removeItem(robotKey); } catch {}
    } else robotTimer = setTimeout(() => pollRobot(identity), 5000);
  }
}
async function init() {
  scene = await request(`/api/${roomKind}`);
  if (scene.interaction_scope) byId("room-scope").textContent = scene.interaction_scope;
  const url = new URL(location.href);
  url.searchParams.delete("layout");
  url.searchParams.delete("assets");
  history.replaceState(null, "", url);
  if(byId("cloth-room-link")&&scene.cloth_robot_url){byId("cloth-room-link").href=scene.cloth_robot_url;byId("cloth-room-link").hidden=false;}
  if (scene.native_backend === "mujoco-4.1.0" && byId("cloth-room-link")) {
    byId("cloth-room-link").textContent = "Panda cloth experiment →";
    byId("cloth-room-link").title = "Separate qualified Panda fixture. Robot handling in the current CAD room remains to be qualified.";
  }
  if (scene.stations) stations = scene.stations;
  if (scene.view_stations) viewStations = scene.view_stations;
  byId("room-switch").value = roomKind;
  byId("room-switch").onchange = event => { location.href = "/" + event.target.value; };
  if (scene.kind) {
    byId("room-name").textContent = scene.name;
    byId("laundry-metrics").hidden = true;
    document.querySelector('[data-action="transfer"]').hidden = true;
    byId("room-task").hidden = false;
    byId("room-task").textContent = scene.task;
    byId("room-scope").textContent = scene.scope;
    byId("robot-task").replaceChildren(...scene.robot_trials.map((task, index) => new Option(task.label, index)));
    byId("robot-task").onchange = render;
    byId("robot-run").onclick = () => perform(launchRobotTrial, "Starting robot trial…");
    byId("mobile-cleanup-run").onclick = () => perform(launchMobileCleanup, "Starting mobile toy cleanup…");
    byId("robot-view-start").onclick = () => perform(startRobotView, "Opening front and wrist cameras…");
    for (const name of ["front", "scene"]) byId("robot-camera-" + name).onclick = () => perform(async () => {
      robotKeys.clear(); sceneOrbitCommand = null; sceneDrag = null;
      robotView = await request(`${robotViewEndpoint}/${robotView.session}`, {primary_camera:name});
    }, "Switching robot camera…");
    byId("robot-view-stop").onclick = () => perform(endRobotView, "Closing robot view…");
    for (const mode of ["base", "arm"]) byId("robot-mode-" + mode).onclick = () => { robotControlMode = mode; robotKeys.clear(); render(); };
    byId("robot-gripper").onclick = () => { robotGrip *= -1; render(); };
    byId("robot-grasp").onclick = () => perform(() => graspToy(byId("robot-grasp-toy").value), "Planning a live toy grasp…");
    byId("robot-grasp-cancel").onclick = () => perform(async () => {
      robotKeys.clear();
      robotView = await request(`${robotViewEndpoint}/${robotView.session}`, {action:"cancel-grasp"});
      robotGrip = robotView.gripper_closed ? 1 : -1;
    }, "Cancelling the grasp…");
    byId("robot-reset").onclick = () => perform(async () => { robotKeys.clear(); robotGrip = -1; robotView = await request(`${robotViewEndpoint}/${robotView.session}`, {action:"reset"}); robotViewLoop(); }, "Resetting robot and room…");
    for (const button of document.querySelectorAll("[data-robot-key]")) {
      button.onpointerdown = event => { if (!robotView) return; event.preventDefault(); button.setPointerCapture(event.pointerId); robotKeys.add(button.dataset.robotKey); };
      for (const event of ["pointerup", "pointercancel", "lostpointercapture"]) button.addEventListener(event, () => robotKeys.delete(button.dataset.robotKey));
    }
    byId("mobile-cleanup-watch").onclick = watchCleanupExample;
    byId("mobile-cleanup-result").onclick = () => { cleanupPreview = cleanupPreview === "final" ? "recording" : "final"; render(); };
    byId("mobile-cleanup-back").onclick = () => { cleanupPreview = false; render(); message("Choose an asset to interact, or start live view."); };
    byId("robot-watch").onclick = () => {
      robotDismissed = false;
      robotRecording = robotRecordingReady() && !robotActive() ? `${robotTrialPath()}/recording` : null;
      render();
    };
    byId("asset-robot").onclick = () => {
      byId("robot-task").value = scene.robot_trials.findIndex(task => task.asset === selected.id && !["basket", "close"].includes(task.goal));
      tab("controls-tab");
      perform(launchRobotTrial, "Starting robot trial…");
    };
    byId("asset-robot-place").onclick = () => {
      byId("robot-task").value = scene.robot_trials.findIndex(task => task.asset === selected.id && task.goal === "basket");
      tab("controls-tab");
      perform(launchRobotTrial, "Starting robot trial…");
    };
    byId("asset-robot-close").onclick = () => {
      byId("robot-task").value = scene.robot_trials.findIndex(task => task.asset === selected.id && task.goal === "close");
      tab("controls-tab");
      perform(launchRobotTrial, "Starting robot trial…");
    };
    byId("robot-stop").onclick = () => perform(async () => {
      robotJob = await request(`/api/runs/${robotJob.id}/stop`, {});
      pollRobot(robotJob.id);
    }, "Stopping robot trial and saving completed transitions…");
  }
  try {
    const saved = JSON.parse(localStorage.getItem(`roboscenario.${roomKind}.selection`));
    if (scene.views.some(x => x.id === saved?.viewId)) viewId = saved.viewId;
    selected = entries().find(x => x.id === saved?.selected) || null;
  } catch {}
  byId("seed").replaceChildren(...scene.seeds.map(seed => new Option(seed, seed)));
  byId("zone-choices").replaceChildren(new Option("Current camera view", "view"), new Option("All stations", "all"), ...Object.entries(stations).map(([id, label]) => new Option(label, id)));
  byId("asset-search").oninput = inventory;
  byId("zone-choices").onchange = inventory;
  byId("camera-choices").replaceChildren(...scene.views.map(view => {
    const b = document.createElement("button"); b.type = "button"; b.className = "quiet-button";
    b.dataset.view = view.id; b.textContent = view.label;
    b.onclick = () => perform(async () => {
      robotRecording = null;
      cleanupPreview = false;
      robotDismissed = true;
      if (robotView) robotView = await request(`${robotViewEndpoint}/${robotView.session}`, {view:view.id});
      else if (frame) await send({ view: view.id });
      viewId = view.id;
      byId("zone-choices").value = "view";
    }, "Switching camera…");
    return b;
  }));
  byId("clear-selection").onclick = () => { selected = null; saveSelection(); render(); byId("inventory").scrollTop = 0; };
  byId("asset-focus").onclick = () => perform(async () => {
    robotRecording = null;
    cleanupPreview = false;
    robotDismissed = true;
    viewId = viewFor(selected);
    if (robotView) robotView = await request(`${robotViewEndpoint}/${robotView.session}`, {focus:selected.id});
    else if (frame) await focusSelected();
  }, "Finding asset…");
  for (const action of ["pick", "place", "drop"]) byId("asset-" + action).onclick = () => perform(async () => {
    if (robotView && action === "pick") { await graspToy(selected.id); return; }
    if (action === "pick") await focusSelected();
    await send({ action });
  }, "Moving asset…");
  byId("asset-put-away").onclick = () => perform(() => send({ action: "put-away" }), "Moving toy to the chest…");
  for (const action of ["open", "close"]) byId("asset-" + action).onclick = () => perform(async () => {
    if (frame?.held !== selected.id) await focusSelected();
    await send({ fixture: byId("asset-" + action).dataset.gate || selected.id, open: action === "open" });
  }, selected.open_label === "Turn on" ? "Switching power…" : "Moving fixture…");
  for (const b of document.querySelectorAll("[data-nudge]")) b.onclick = () => perform(() => send({ nudge: b.dataset.nudge.split(",").map(Number) }), "Moving asset…");
  byId("start").onclick = () => perform(async () => { await start(); await focusSelected(); }, "Starting the native room…");
  byId("detail-snapshot").onclick = () => perform(() => send({action:"detail"}), "Rendering the current room with detailed lighting. This may take 20–40 seconds on CPU…");
  byId("stop").onclick = () => perform(async () => { await request(stopUrl(), {}); frame = null; }, "Closing live view…");
  for (const b of actions) b.onclick = () => perform(async () => {
    await send({ action: b.dataset.action });
    if (b.dataset.action === "reset") selected = null;
  }, "Stepping native physics…");
  for (const b of cameras) b.onclick = () => perform(async () => {
    if (robotView) robotView = await request(`${robotViewEndpoint}/${robotView.session}`, {camera:b.dataset.camera});
    else await send({camera:b.dataset.camera});
  }, "Moving scene camera…");
  byId("frame").onerror = () => { byId("frame").hidden = true; byId("empty").hidden = false; };
  byId("frame").onpointerdown = event => {
    if (!robotView || robotView.primary_camera === "front" || event.button !== 0) return;
    event.preventDefault(); event.target.setPointerCapture(event.pointerId);
    sceneDrag = {x:event.clientX,y:event.clientY};
  };
  byId("frame").onpointermove = event => {
    if (!robotView || robotView.primary_camera === "front" || !sceneDrag) return;
    const dx=event.clientX-sceneDrag.x, dy=event.clientY-sceneDrag.y;
    if (Math.max(Math.abs(dx),Math.abs(dy)) < 8) return;
    sceneOrbitCommand = Math.abs(dx)>Math.abs(dy) ? (dx>0 ? "right" : "left") : (dy>0 ? "up" : "down");
    sceneDrag = {x:event.clientX,y:event.clientY};
  };
  for (const event of ["pointerup","pointercancel","lostpointercapture"]) byId("frame").addEventListener(event,()=>{sceneDrag=null;});
  byId("frame").addEventListener("wheel",event=>{if(robotView && robotView.primary_camera !== "front"){event.preventDefault();sceneOrbitCommand=event.deltaY<0?"near":"far";}},{passive:false});
  byId("frame").onclick = event => { if (robotView || cleanupPreview || robotRecording || robotActive()) return; perform(async () => {
    const r = byId("frame").getBoundingClientRect();
    await send({ point: [(event.clientX - r.left) / r.width, (event.clientY - r.top) / r.height] });
    const id = frame.selected || frame.selected_fixture;
    if (id) selected = entries().find(x => x.id === id) || selected;
  }, frame?.held ? "Moving asset…" : "Selecting in scene…"); };
  const tabs = ["assets-tab", "controls-tab"];
  for (const id of tabs) {
    byId(id).onclick = () => tab(id);
    byId(id).onkeydown = event => {
      if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) return;
      event.preventDefault();
      const next = event.key === "Home" ? tabs[0] : event.key === "End" ? tabs[1] : tabs.find(x => x !== id);
      tab(next); byId(next).focus();
    };
  }
  byId("fullscreen").hidden = !document.fullscreenEnabled;
  byId("fullscreen").onclick = async () => {
    try { if (document.fullscreenElement) await document.exitFullscreen(); else await document.documentElement.requestFullscreen(); }
    catch (error) { message(error.message, true); }
  };
  document.addEventListener("fullscreenchange", () => { byId("fullscreen-label").textContent = document.fullscreenElement ? "Exit full screen" : "Full screen"; });
  addEventListener("keydown", event => {
    if (!robotView || graspActive() || ["INPUT","SELECT","TEXTAREA"].includes(event.target.tagName)) return;
    if (["KeyW","KeyA","KeyS","KeyD","KeyQ","KeyE","KeyR","KeyF","KeyZ","KeyC","KeyT","KeyG"].includes(event.code)) { event.preventDefault(); robotKeys.add(event.code); }
    if (event.code === "Space") { event.preventDefault(); if (!event.repeat) { robotGrip *= -1; render(); } }
  });
  addEventListener("keyup", event => robotKeys.delete(event.code));
  addEventListener("blur", () => robotKeys.clear());
  addEventListener("pagehide", () => { clearTimeout(robotViewTimer); robotKeys.clear(); if (robotView) fetch(`${robotViewEndpoint}/${robotView.session}/stop`, {method:"POST",keepalive:true}).catch(()=>{}); robotView = null; });
  addEventListener("pagehide", () => { const url = stopUrl(); if (url) fetch(url, { method: "POST", keepalive: true }).catch(() => {}); frame = null; });
  addEventListener("pageshow", render);
  message(scene.runtime_ready ? "Choose an asset to interact, or start live view." : "Saved views · local native runtime unavailable.");
  render();
  if (scene.kind) {
    try { const id = localStorage.getItem(robotKey); if (/^[0-9a-f]{32}$/.test(id || "")) await pollRobot(id); } catch {}
    if (location.hash === "#cleanup-example") watchCleanupExample();
    if (location.hash === "#robot-view" && scene.robot_view_available && !robotActive()) await perform(startRobotView, "Opening front and wrist cameras…");
  }
}
init().catch(error => message(error.message, true));
