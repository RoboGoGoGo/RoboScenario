import { bindReplay, displayFrame } from "./sensors.js";
import { Stage } from "./stage.js";

const $ = (id) => document.getElementById(id);
const svgPaths = {
  x: "m6 6 12 12M6 18 18 6",
  history: "M3 12a9 9 0 1 0 2-6M3 3v5h5m4-1v5l3 2",
  cube: "m12 2 9 5v10l-9 5-9-5V7zm0 10 9-5m-9 5L3 7m9 5v10",
  top: "M3 3h18v18H3zM3 13h10V3m0 10h3m-3 0v3",
  focus: "M3 8V3h5m8 0h5v5M3 16v5h5m8 0h5v-5M8 12a4 4 0 1 0 8 0 4 4 0 1 0-8 0",
  reset: "M3 11a9 9 0 1 1 2 7M3 4v7h7",
  mouse: "M5 10a7 7 0 0 1 14 0v4a7 7 0 1 1-14 0zm7-4v4",
  plus: "M4 12h16M12 4v16",
  minus: "M4 12h16",
  rewind: "M5 5v14m14 0L9 12l10-7z",
  play: "M6 4.5v15L19 12Z",
  pause: "M6 5h4v14H6zm8 0h4v14h-4Z",
  download: "M12 3v12m-5-5 5 5 5-5M4 16v4h16v-4",
};
function icon(name) {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  const path = document.createElementNS(svg.namespaceURI, "path");
  for (const [k, v] of Object.entries({
    viewBox: "0 0 24 24",
    stroke: "currentColor",
    "stroke-width": 1.7,
    "stroke-linecap": "round",
    "stroke-linejoin": "round",
    fill: ["play", "pause"].includes(name) ? "currentColor" : "none",
    "aria-hidden": true,
  }))
    svg.setAttribute(k, v);
  path.setAttribute("d", svgPaths[name] || svgPaths.cube);
  svg.append(path);
  return svg;
}
document.querySelectorAll("[data-icon]").forEach((el) => el.replaceChildren(icon(el.dataset.icon)));
function node(tag, text, cls) {
  const el = document.createElement(tag);
  if (text) el.textContent = text;
  if (cls) el.className = cls;
  return el;
}
function button(label, fn, image) {
  const el = node("button", label);
  if (image) el.prepend(icon(image));
  el.onclick = fn;
  return el;
}
const pretty = key => key.replaceAll("_", " ").replace(/\b\w/g, c => c.toUpperCase());
const mm = n => (n * 1000).toFixed(1) + " mm";
const stage = new Stage();
let scene, trial, catalog, busy = false, stopping = false;
let times = [], cursor = 0, frame = 0, mode = "policy", speed = 1;
let generation = 0, playback = 0, animation = 0, playing = false;

async function api(url, data) {
  const response = await fetch(
    url,
    data
      ? {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(data),
        }
      : {},
  );
  if (url === "/api/tasks" && response.status === 404)
    throw Error("Run make roboscenario/run again to restart the previous server, then reload.");
  const result = await response.json();
  if (!response.ok) throw Error(result.error || "Could not complete the request.");
  return result;
}
function message(text, error = false) {
  $("message").className = error ? "error" : "";
  $("message").textContent = text;
  $("message").hidden = !text;
}
function setURL() {
  if (!scene) return;
  const params = new URLSearchParams({seed: scene.seed});
  if (trial?.id) {
    params.set("trial", trial.id);
    params.set("mode", mode);
    params.set("tick", Math.round((times[frame] || 0) * trial.hz));
  }
  history.replaceState(null, "", "/?" + params);
}

function preview(data) {
  stage.load(data?.instances || scene.instances);
  stage.pose(scene.start_motion, 0);
  stage.select(scene);
  if (data) stage.reset("focus");
}

async function loadRound(seed) {
  pause();
  message("Setting up pickup…");
  const next = await api("/api/tasks/shuffle/" + seed);
  clearTrial();
  scene = next;
  const target = catalog.targets.find(t => t.key === scene.object);
  $("scene-title").textContent = "Lift · " + target.label;
  $("summary").textContent = pretty(scene.scene) + " · " + pretty(scene.subject);
  $("instruction").textContent = scene.instruction;
  $("recipe").replaceChildren();
  for (const [key, value] of [
    ["Kitchen", pretty(scene.scene)], ["Cabinets", pretty(scene.design.fronts)],
    ["Counter", pretty(scene.design.counter)], ["Robot", pretty(scene.subject)],
    ["Seed", String(scene.seed)],
  ]) $("recipe").append(node("dt", key), node("dd", value));
  preview();
  message("");
  setURL();
}

function describeResult(data) {
  const o = data.outcome;
  return (o.failure ? pretty(o.failure) + " · " : "") + "Peak lift " + mm(o.peak_rise_m) +
    " · Final height gain " + mm(o.final_delta_m[2]) +
    (data.id && !data.vla ? " · Not eligible for VLA export" : "");
}
function download(data) {
  const href = URL.createObjectURL(new Blob([JSON.stringify(data)], { type: "application/json" }));
  const a = node("a");
  a.href = href;
  a.download = data.scene + "-" + data.task + "-" + data.control + ".json";
  a.click();
  setTimeout(() => URL.revokeObjectURL(href), 2000);
}
function downloadButton(data) {
  const b = button("", () => download(data), "download");
  b.className = "icon";
  b.title = "Download trace";
  b.setAttribute("aria-label", b.title);
  return b;
}
function showOutcome(data) {
  const out = $("outcome");
  out.hidden = false;
  out.className = data.outcome.passed ? "" : "bad";
  const heading = node("header", data.outcome.passed ? "Passed" : "Failed");
  if (data.id) heading.append(downloadButton(data));
  out.replaceChildren(heading, node("p", describeResult(data)));
}

function showPreview(data) {
  trial = data;
  times = data.times;
  showOutcome(data);
  $("summary").textContent = "Simulation · " + pretty(scene.subject) + " · Unsaved";
  $("seek").max = times.length - 1;
  for (const id of ["play", "seek", "rewind", "speed"]) $(id).disabled = false;
  message("");
  stage.reset("focus");
  seek(0);
  play();
}

function showTrial(data, requested) {
  trial = data;
  showOutcome(data);
  $("exports").hidden = false;
  $("capture").href = "/api/trials/" + data.id + "/capture.zip";
  $("vla").href = "/api/trials/" + data.id + "/vla.zip";
  $("vla").hidden = !data.vla;
  $("deck").hidden = false;
  $("deck").classList.remove("folded");
  $("fold").textContent = "Hide";
  const hd = !!data.sensors.trials[0].demos?.length;
  $("render-hd").hidden = hd;
  document
    .querySelectorAll("[data-view]")
    .forEach(
      (b) => (b.disabled = b.dataset.view === "vla" ? !data.vla : b.dataset.view !== "policy" && !hd),
    );
  for (const id of ["play", "seek", "rewind", "speed"]) $(id).disabled = false;
  preview(data);
  $("summary").textContent =
    pretty(data.robot) + " · Saved trial " + data.id.slice(0, 8);
  const view =
    (data.vla && requested === "vla") || (hd && ["demo", "compare"].includes(requested))
      ? requested
      : "policy";
  setMode(view, Number(data.tick || 0) / data.hz);
}
function setMode(next, time) {
  pause();
  mode = next;
  $("pair").hidden = mode !== "vla";
  frame = 0;
  times = bindReplay(trial, mode === "vla" ? "policy" : mode);
  $("streams").scrollTop = 0;
  $("seek").max = times.length - 1;
  document
    .querySelectorAll("[data-view]")
    .forEach((b) => b.setAttribute("aria-pressed", b.dataset.view === next));
  setURL();
  seek(times.reduce((best, t, i) => (Math.abs(time - t) < Math.abs(time - times[best]) ? i : best), 0));
}
function renderPair(index, tick) {
  const panel = $("pair");
  const end = trial.frames[index + 1];
  panel.replaceChildren(node("h3", "Instruction"), node("p", trial.instruction));
  for (const [camera, targets] of Object.entries(trial.visibility[index])) {
    const counts = Object.entries(targets).map(
      ([target, count]) => pretty(target) + " · " + count + " px",
    );
    panel.append(node("small", pretty(camera) + " · " + counts.join(" / ")));
  }
  if (end === undefined) {
    panel.append(node("p", "Terminal observation · No next action"));
    return;
  }
  const names = trial.joints.length ? trial.joints : ["left", "right"];
  panel.append(node("h3", pretty(trial.action) + " · " + trial.hz + " Hz"));
  const table = node("table"),
    head = node("tr");
  for (const title of ["Tick", ...names]) head.append(node("th", pretty(title)));
  table.append(head);
  for (let i = tick; i < end; i++) {
    const row = node("tr");
    row.append(node("td", String(i)), ...trial.commands[i].map((x) => node("td", x.toFixed(4))));
    table.append(row);
  }
  panel.append(table);
}
async function seek(index) {
  const id = ++generation;
  cursor = index;
  $("seek").value = index;
  if (trial && !trial.id) {
    frame = index;
    stage.pose(trial.motion, index);
    $("frame").textContent = times[index].toFixed(2) + " s";
    return;
  }
  try {
    if (!(await displayFrame(index)) || id !== generation) return;
    frame = index;
    if (!playing) setURL();
    const tick = Math.round(times[index] * trial.hz);
    $("frame").textContent = times[index].toFixed(3) + " s";
    stage.pose(trial.motion, tick);
    if (mode === "vla") renderPair(index, tick);
    const command = trial.commands[tick];
    const visible =
      mode !== "demo" ? Object.values(trial.visibility[index]).flatMap((c) => Object.values(c)) : [];
    const warning = visible.length && Math.max(...visible) < 8 ? " · Target occluded or too small" : "";
    $("readout").textContent =
      trial.instruction +
      " · Tick " +
      tick +
      " · " +
      (command
        ? pretty(trial.action) + " [" + command.map((x) => Number(x).toFixed(3)).join(", ") + "]"
        : "End of trial") +
      warning;
    $("readout").title = $("readout").textContent;
    message("");
  } catch {
    pause();
    message("Recorded frame unavailable. Check the recording files.", true);
  }
}
function pause() {
  if (playing && trial) setURL();
  ++playback;
  playing = false;
  clearTimeout(animation);
  $("play").replaceChildren(icon("play"));
  $("play").setAttribute("aria-label", "Play trial");
}
async function play() {
  if (!trial) return;
  const token = ++playback;
  playing = true;
  $("play").replaceChildren(icon("pause"));
  $("play").setAttribute("aria-label", "Pause playback");
  if (cursor >= times.length - 1) await seek(0);
  let due = performance.now();
  function schedule() {
    if (!playing || playback !== token) return;
    if (cursor >= times.length - 1) return pause();
    due = Math.max(performance.now() - 100, due) + ((times[cursor + 1] - times[cursor]) * 1000) / speed;
    animation = setTimeout(
      async () => {
        await seek(cursor + 1);
        schedule();
      },
      Math.max(0, due - performance.now()),
    );
  }
  schedule();
}
function clearTrial() {
  pause();
  trial = null;
  cursor = frame = 0;
  generation++;
  bindReplay(null);
  $("stream").replaceChildren();
  $("stream").hidden = true;
  $("outcome").hidden = $("exports").hidden = $("deck").hidden = true;
  $("deck").classList.remove("large");
  $("expand").textContent = "Expand";
  $("seek").value = 0;
  $("frame").textContent = "No trial yet";
  for (const id of ["play", "seek", "rewind", "speed"]) $(id).disabled = true;
  stage.pose(scene?.start_motion || {}, 0);
  setURL();
}
$("play").onclick = () => (playing ? pause() : play());
$("seek").oninput = () => {
  pause();
  seek(+$("seek").value);
};
$("rewind").onclick = () => {
  pause();
  seek(0);
};
$("speed").onclick = () => {
  speed = speed === 2 ? 0.25 : speed * 2;
  $("speed").textContent = speed + "×";
};
document
  .querySelectorAll("[data-view]")
  .forEach((b) => (b.onclick = () => setMode(b.dataset.view, times[frame])));
$("fold").onclick = () => {
  $("fold").textContent = $("deck").classList.toggle("folded") ? "Show" : "Hide";
};
$("expand").onclick = () => {
  $("deck").classList.remove("folded");
  $("fold").textContent = "Hide";
  $("expand").textContent = $("deck").classList.toggle("large") ? "Shrink" : "Expand";
};
$("copy").onclick = async () => {
  try {
    setURL();
    await navigator.clipboard.writeText(location.href);
    $("copy").textContent = "Copied";
    setTimeout(() => ($("copy").textContent = "Copy link"), 1400);
  } catch {
    message("Copy the trial URL from your address bar.");
  }
};

function refreshButtons() {
  for (const name of ["setup", "history", "preview", "run", "render-hd"]) $(name).inert = busy;
  $("shuffle").disabled = $("run").disabled = $("preview").disabled = busy || !scene;
  const n = $("rounds").valueAsNumber;
  $("run").textContent = n > 1 ? "Record " + n + " pickups" : "Record pickup";
}
async function perform(fn) {
  if (busy) return;
  busy = true;
  stopping = false;
  $("progress").textContent = "";
  pause();
  refreshButtons();
  try {
    await fn();
  } catch (error) {
    $("progress").textContent = error.message;
    message(error.message, true);
  } finally {
    busy = false;
    $("stop").hidden = true;
    refreshButtons();
  }
}
function nextRound() {
  return loadRound((scene.seed + 1) >>> 0);
}
$("shuffle").onclick = () => perform(nextRound);
$("rounds").oninput = refreshButtons;
$("preview").onclick = () => perform(async () => {
  clearTrial();
  message("Simulating pickup…");
  showPreview(await api("/api/tasks/run", {seed: scene.seed}));
});
$("stop").onclick = () => {
  stopping = true;
  $("stop").disabled = true;
};
$("run").onclick = () => {
  if (!$("rounds").reportValidity()) return;
  perform(async () => {
    const total = $("rounds").valueAsNumber;
    const demo = $("hd").checked;
    $("stop").hidden = total === 1;
    $("stop").disabled = false;
    let eligible = 0;
    for (let i = 1; i <= total; i++) {
      if (i > 1) {
        $("stop").disabled = true;
        await nextRound();
        $("stop").disabled = false;
      }
      clearTrial();
      $("progress").textContent = "Recording " + i + " of " + total;
      message("Simulating and recording cameras…");
      const data = await api("/api/tasks/record", {seed: scene.seed, demo});
      if (data.vla) eligible++;
      $("count").textContent = Number($("count").textContent) + 1;
      $("progress").textContent = i + " recorded · " + eligible + " eligible for VLA";
      if (stopping || i === total) {
        message("");
        showTrial(data, demo ? "compare" : "policy");
        break;
      }
    }
  });
};
$("render-hd").onclick = () => perform(async () => {
  message("Rendering saved motion…");
  const data = await api("/api/trials/render", {id: trial.id});
  showTrial(data, "compare");
});

async function reopen(id, mode, tick) {
  const data = await api("/api/trials/" + id);
  await loadRound(data.seed);
  data.tick = Number(tick) || 0;
  showTrial(data, mode);
}
function listHistory(rows) {
  const entries = $("entries");
  entries.replaceChildren();
  const query = $("history-search").value.toLowerCase();
  for (const row of rows) {
    const title = pretty(row.scene) + " · " + pretty(row.object) + " · " + row.seed;
    if (!title.toLowerCase().includes(query)) continue;
    const entry = button("", () => {
      $("trials").close();
      perform(() => reopen(row.id));
    });
    const name = node("span", title);
    name.append(node("small", new Date(row.created).toLocaleString() + (row.vla ? " · VLA" : "")));
    entry.append(node("span", row.passed ? "Pass" : "Fail", row.passed ? "verdict" : "verdict fail"), name);
    const wrapper = node("div", null, "run-entry");
    wrapper.append(entry);
    entries.append(wrapper);
  }
  if (!entries.children.length) entries.append(node("p", "No matching pickups."));
}
$("history").onclick = () => perform(async () => {
  const rows = await api("/api/trials");
  $("count").textContent = rows.length;
  $("history-search").value = "";
  $("history-search").oninput = () => listHistory(rows);
  listHistory(rows);
  $("trials").showModal();
});
$("close-history").onclick = () => $("trials").close();
perform(async () => {
  const info = await api("/api/tasks");
  catalog = info.actions[0];
  $("criteria").textContent = catalog.criteria;
  $("count").textContent = (await api("/api/trials")).length;
  const params = new URLSearchParams(location.search);
  const saved = params.get("trial");
  if (/^[0-9a-f]{32}$/.test(saved)) return reopen(saved, params.get("mode"), params.get("tick"));
  const value = params.get("seed");
  await loadRound(/^[0-9]{1,10}$/.test(value) && Number(value) < 2 ** 32
    ? Number(value) : Math.floor(Math.random() * 2 ** 32));
});
