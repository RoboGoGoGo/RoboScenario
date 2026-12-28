import { bindReplay, displayFrame } from "./sensors.js";
import { Stage } from "./stage.js";

const $ = (id) => document.getElementById(id);
const svgPaths = {
  x: "m6 6 12 12M6 18 18 6",
  history: "M3 12a9 9 0 1 0 2-6M3 3v5h5m4-1v5l3 2",
  cube: "m12 2 9 5v10l-9 5-9-5V7zm0 10 9-5m-9 5L3 7m9 5v10",
  top: "M3 3h18v18H3zM3 13h10V3m0 10h3m-3 0v3",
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
let trial, recordings = [], busy = false;
let times = [], cursor = 0, frame = 0, mode = "policy", speed = 1;
let generation = 0, playback = 0, animation = 0, playing = false;

async function api(url) {
  const response = await fetch(url);
  if (!response.ok) throw Error("Recording unavailable. Choose another saved pickup.");
  return response.json();
}
function message(text, error = false) {
  $("message").className = error ? "error" : "";
  $("message").textContent = text;
  $("message").hidden = !text;
}
function setURL() {
  if (!trial) return;
  const params = new URLSearchParams({
    seed: trial.seed, trial: trial.id, mode, tick: Math.round(times[frame] * trial.hz),
  });
  history.replaceState(null, "", "/?" + params);
}

function describeResult(data) {
  const o = data.outcome;
  return (o.failure ? pretty(o.failure) + " · " : "") + "Peak lift " + mm(o.peak_rise_m) +
    " · Final height gain " + mm(o.final_delta_m[2]) +
    (!data.vla ? " · Not eligible for VLA export" : "");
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
  heading.append(downloadButton(data));
  out.replaceChildren(heading, node("p", describeResult(data)));
}

function showTrial(data, requested, tick) {
  trial = data;
  $("scene-title").textContent = pretty(data.scene);
  $("summary").textContent = pretty(data.robot) + " · Seed " + data.seed;
  $("instruction").textContent = data.instruction;
  $("recipe").textContent = pretty(data.design.fronts) + " cabinets · " + pretty(data.design.counter) + " counter";
  $("inspector").hidden = $("timeline").hidden = false;
  showOutcome(data);
  $("capture").href = "/api/trials/" + data.id + "/capture.zip";
  $("vla").href = "/api/trials/" + data.id + "/vla.zip";
  $("vla").hidden = !data.vla;
  $("deck").hidden = false;
  $("deck").classList.remove("large");
  $("expand").textContent = "Expand";
  $("stream").replaceChildren();
  $("stream").hidden = true;
  const hd = !!data.sensors.trials[0].demos?.length;
  const views = document.querySelectorAll("[data-view]");
  for (const button of views) {
    const view = button.dataset.view;
    button.hidden = view === "vla" ? !data.vla : view !== "policy" && !hd;
  }
  for (const id of ["play", "seek", "rewind", "speed"]) $(id).disabled = false;
  const view = Array.from(views).find(b => !b.hidden && b.dataset.view === requested);
  setMode(view?.dataset.view || "policy", (Number(tick) || 0) / data.hz, true);
}
function setMode(next, time, opening = false) {
  pause();
  mode = next;
  $("pair").hidden = mode !== "vla";
  times = bindReplay(trial, mode === "vla" ? "policy" : mode);
  $("streams").scrollTop = 0;
  $("seek").max = times.length - 1;
  document
    .querySelectorAll("[data-view]")
    .forEach((b) => b.setAttribute("aria-pressed", b.dataset.view === next));
  frame = times.reduce((best, t, i) => Math.abs(time - t) < Math.abs(time - times[best]) ? i : best, 0);
  if (opening) stage.load(trial, Math.round(times[frame] * trial.hz));
  setURL();
  seek(frame);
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
  try {
    if (!(await displayFrame(index)) || id !== generation) return;
    frame = index;
    if (!playing) setURL();
    const tick = Math.round(times[index] * trial.hz);
    $("frame").textContent = times[index].toFixed(3) + " s";
    stage.pose(trial.motion, tick);
    if (mode === "vla") renderPair(index, tick);
    const visible = mode === "demo" ? [] :
      Object.values(trial.visibility[index]).map(camera => camera[trial.item] || 0);
    const warning = visible.length && Math.max(...visible) < 8 ? " · Target occluded or too small" : "";
    const poses = trial.motion[trial.item + ".body"];
    const rise = poses[tick][11] - poses[0][11];
    $("readout").textContent = pretty(trial.object) + " · Height change " + mm(rise) + " · Tick " + tick + warning;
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
$("expand").onclick = () => {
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

async function perform(fn) {
  if (busy) return;
  busy = true;
  pause();
  $("history").disabled = $("shuffle").disabled = true;
  try {
    await fn();
  } catch (error) {
    message(error.message, true);
  } finally {
    busy = false;
    $("history").disabled = $("shuffle").disabled = false;
  }
}
async function refreshRecordings() {
  recordings = await api("/api/trials");
  $("count").textContent = recordings.length;
  $("shuffle").hidden = recordings.length < 2;
}
async function reopen(id, view, tick) {
  message("Loading pickup…");
  const data = await api("/api/trials/" + id);
  showTrial(data, view, tick);
}
$("shuffle").onclick = () => perform(async () => {
  const others = recordings.filter(row => row.id !== trial?.id);
  const different = others.filter(row => row.scene !== trial?.scene && row.object !== trial?.object);
  const choices = different.length ? different : others;
  await reopen(choices[Math.floor(Math.random() * choices.length)].id);
});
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
  await refreshRecordings();
  $("history-search").value = "";
  $("history-search").oninput = () => listHistory(recordings);
  listHistory(recordings);
  $("trials").showModal();
});
$("close-history").onclick = () => $("trials").close();
perform(async () => {
  await refreshRecordings();
  const params = new URLSearchParams(location.search);
  const id = params.get("trial");
  const seed = params.get("seed");
  const saved = id ? recordings.find(row => row.id === id)
    : seed !== null ? recordings.find(row => String(row.seed) === seed) : recordings[0];
  if (!saved) {
    $("summary").textContent = "";
    message(recordings.length ? "Pickup unavailable. Choose a saved pickup." : "No saved pickups yet.");
    return;
  }
  await reopen(saved.id, params.get("mode"), params.get("tick"));
});
