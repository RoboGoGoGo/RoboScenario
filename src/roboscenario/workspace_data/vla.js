// Inspect recorded camera frames, never resimulate from browser controls.
const $ = (id) => document.getElementById(id);
const text = (id, value) => {
  $(id).textContent = value;
};
const node = (tag, content, cls = "") =>
  Object.assign(document.createElement(tag), { textContent: content, className: cls });
const title = (s) => s.replaceAll("_", " ").replace(/^./, (c) => c.toUpperCase());
const mm = (x) => (x * 1000).toFixed(1) + " mm";
const color = { red: "#dc3454", green: "#13a671", orange: "#ed741c", blue: "#2466cb" };
const tasks = { transfer: "Panda transfers", mug: "Panda mug transfers", drawer: "Panda drawer closures" };
const methods = {
  rim: "Rim grasp",
  handle: "Handle grasp",
  weak: "Weak grip",
  close: "Close drawer",
  overtravel: "Overtravel",
};
const controlName = (row) => (catalog.task === "transfer" ? "Weak grip" : methods[row.goal]);
let catalog,
  dir,
  key,
  run,
  frame = 0,
  playing = false,
  raf,
  generation = 0;
const params = new URLSearchParams(location.search);
const get = async (path) => {
  const response = await fetch("/api/vla" + path);
  if (!response.ok)
    throw Error("The dataset is unavailable or has changed. Check it with the VLA audit command.");
  return response.json();
};
function message(error) {
  $("empty").hidden = false;
  $("review").hidden = true;
  if (error) {
    text("empty-title", "Could not open the recording");
    text("notice", error.message);
  }
}
function pair(list, k, v) {
  list.append(node("dt", k), node("dd", v));
}
function dot(name) {
  const mark = node("i", "", "mark");
  mark.style.background = color[name];
  return mark;
}
function label(row) {
  const badge = node("span", "", "choice");
  if (row.goal === "still" || row.goal === "hold") {
    badge.append(node("span", "Ⅱ", "still-mark"), "Keep still");
  } else if (catalog.task !== "transfer") {
    badge.append(methods[row.goal]);
  } else {
    const [target, object] = row.goal.split("-").reverse();
    badge.append(
      dot(object || "red"),
      title(object || "Package"),
      node("span", "→", "arrow"),
      dot(target),
      title(target),
    );
  }
  return badge;
}
function buttons() {
  const row = catalog.episodes[key];
  $("layout").value = row.case;
  const cases = Object.entries(catalog.episodes).filter(([, e]) => e.case === row.case);
  text("attempt-total", cases.length);
  text("start", row.start.slice(0, 10));
  $("start").title = row.start;
  $("attempts").replaceChildren(
    ...cases.map(([id, e]) => {
      const b = node("button", "");
      b.setAttribute("aria-pressed", id === key);
      b.dataset.episode = id;
      const weak = e.control && catalog.task === "transfer";
      const badge = weak
        ? "Weak grip"
        : e.control
          ? "Control"
          : e.status === "failure"
            ? "Failed"
            : title(e.split);
      b.append(
        label(e),
        node(
          "span",
          badge,
          weak ? "failed weak" : e.control ? "partition" : e.status === "failure" ? "failed" : "partition",
        ),
      );
      b.title = e.instruction + " · " + badge;
      b.onclick = () => loadEpisode(id, frame);
      return b;
    }),
  );
  text("instruction", row.instruction);
  text("split", row.training ? "Training" : row.control ? controlName(row) : title(row.split));
  $("split").className = "pill " + (row.training ? "ok" : row.control ? "bad" : "");
  const result = row.measurements;
  text("verdict", title(row.status));
  $("verdict").className = "pill " + (row.status === "success" ? "ok" : "bad");
  const metrics = $("metrics");
  metrics.replaceChildren();
  if (catalog.task === "drawer") {
    pair(metrics, "Drawer travel", mm(result.travel_m));
    pair(metrics, "Final position", mm(result.final_q_m));
    pair(metrics, "Peak mean load", result.peak_mean_load_N.toFixed(1) + " N");
    pair(metrics, "Released", result.released ? "Yes" : "No");
  } else if (catalog.task === "mug") {
    pair(metrics, "Object", title(row.mesh));
    pair(metrics, "Peak lift", mm(result.max_lift_m));
    pair(metrics, "Maximum tilt", result.max_tilt_deg.toFixed(1) + "°");
    if (row.goal !== "hold") pair(metrics, "Placement error", mm(result.placement_error_m));
  } else if (row.goal === "still") {
    pair(metrics, "Package motion", mm(result.object_motion_m));
  } else {
    pair(metrics, "Peak lift", mm(result.peak_lift_m));
    pair(metrics, "Final target error", mm(result.target_error_m));
  }
  if (result.unrequested_motion_m != null) pair(metrics, "Other motion", mm(result.unrequested_motion_m));
  text(
    "eligibility",
    row.training
      ? "Included in training."
      : row.control
        ? controlName(row) + " control. Excluded from training."
        : row.status === "failure"
          ? "Unsuccessful attempt. Excluded from training."
          : row.goal === catalog.reserved
            ? "Reserved pairing. Excluded on every layout."
            : title(row.split) + " layout. Excluded from training.",
  );
}
function cameras() {
  const rig = catalog.cameras.map(({ mount }) => mount);
  $("download-rig").href =
    "data:application/json;charset=utf-8," + encodeURIComponent(JSON.stringify(rig, null, 2) + "\n");
  $("download-rig").download = dir + "-rig.json";
  $("camera-views").replaceChildren();
  $("calibration").replaceChildren();
  for (const [i, { width, height, mount, K }] of catalog.cameras.entries()) {
    const figure = node("figure", ""),
      caption = node("figcaption", "");
    const link = node("a", ""),
      image = node("img", "");
    image.id = "view" + i;
    image.alt = title(mount.name) + " camera";
    link.title = "Download this RGB frame";
    link.append(image);
    caption.append(node("strong", title(mount.name)), node("span", width + " × " + height));
    figure.append(caption, link);
    $("camera-views").append(figure);
    const lens = node("section", "");
    const details = node("dl", "");
    pair(details, "Parent", mount.parent);
    pair(details, "Vertical FOV", mount.fovy_deg + "°");
    pair(details, "Focal length", K[0][0].toFixed(1) + " px");
    const xyz = node("span", "", "pose");
    xyz.id = "pose" + i;
    const axis = node("span", "", "pose");
    axis.id = "axis" + i;
    lens.append(
      node("h3", title(mount.name)),
      details,
      node("p", "World XYZ (m)"),
      xyz,
      node("p", "Viewing direction"),
      axis,
    );
    $("calibration").append(lens);
  }
}
function visibility() {
  const list = $("visibility");
  list.replaceChildren();
  list.hidden = $("camera-info").hidden || !run.visibility;
  if (!run.visibility) return;
  const { object, minimum, seen } = run.visibility;
  const heading = node("div", "", "between");
  heading.append(node("h3", title(object) + " and both fingers"), node("span", minimum + " px per part"));
  list.append(heading);
  for (const [i, lens] of catalog.cameras.entries()) {
    const name = title(lens.mount.name);
    const mask = seen.map((step) => step[i]);
    const gaps = [];
    const bar = node("div", "", "bar");
    bar.id = "coverage" + i;
    for (const [t, visible] of mask.entries()) {
      const tick = node("i", "", visible ? "visible" : "low");
      if (!visible && (!t || mask[t - 1])) gaps.push(t);
      bar.append(tick);
    }
    const count = mask.filter(Boolean).length;
    const track = node("div", "", "track");
    const report = node("span", count + " / " + mask.length, "score");
    report.setAttribute("aria-label", count + " of " + mask.length + " frames above threshold");
    track.append(node("strong", name), bar, report);
    if (gaps.length) {
      const jump = node("button", "Next gap");
      jump.setAttribute("aria-label", "Jump to the next low-visibility interval for " + name);
      jump.title = "Intervals start at frame " + gaps.join(", ");
      jump.onclick = () => seek(gaps.find((t) => t > frame) ?? gaps[0]);
      track.append(jump);
    } else track.append(node("span", "All visible", "all-visible"));
    list.append(track);
  }
  list.append(
    node("p", "Amber marks an action frame below the visibility threshold. Counts use evaluation masks."),
  );
}
function panel(name) {
  for (const item of ["action", "camera"]) {
    $(item + "-tab").setAttribute("aria-pressed", name === item);
    $(item + "-info").hidden = name !== item;
  }
  $("visibility").hidden = name !== "camera" || !run?.visibility;
  if (run) history.replaceState(null, "", link());
}
function show(t) {
  frame = Math.min(run.time.length - 1, Math.max(0, t));
  $("scrub").value = frame;
  $("previous").disabled = frame === 0;
  $("next").disabled = frame === run.action.length;
  text("time", run.time[frame].toFixed(2) + " s / " + run.time.at(-1).toFixed(2) + " s");
  text("frame", "Frame " + frame + " / " + run.action.length);
  const action = run.action[frame];
  text("action-title", action ? "Command " + frame + " → " + (frame + 1) : "Final observation");
  $("coordinates").replaceChildren(
    ...run.tcp[frame].map((v, i) => {
      const tr = node("tr", "");
      tr.append(node("th", "XYZ"[i]), node("td", mm(v)), node("td", action ? mm(action[i]) : "—"));
      return tr;
    }),
  );
  text("grip", action ? action[3].toFixed(1) + " N" : "—");
  text(
    "action-help",
    !action
      ? "Episode complete. No further action."
      : action[3] > 0
        ? "Positive force closes the fingers."
        : action[3] < 0
          ? "Negative force opens the fingers."
          : "No closing force commanded.",
  );
  for (const [i, source] of run.images[frame].entries()) {
    const img = $("view" + i);
    img.src = img.parentElement.href = source;
    img.parentElement.download = key + "-" + catalog.cameras[i].mount.name + "-" + frame + ".png";
    const matrix = run.camera_to_world_cv[frame][i];
    const xyz = (col) =>
      matrix
        .slice(0, 3)
        .map((row) => (Math.abs(row[col]) < 0.0005 ? 0 : row[col]).toFixed(3))
        .join("   ");
    text("pose" + i, xyz(3));
    text("axis" + i, xyz(2));
    const bar = $("coverage" + i);
    if (bar) {
      bar.querySelector(".current")?.classList.remove("current");
      bar.children[frame]?.classList.add("current");
    }
  }
}
function link() {
  const query = new URLSearchParams({ dataset: dir, episode: key, frame });
  if (!$("camera-info").hidden) query.set("panel", "camera");
  return location.origin + "/vla?" + query;
}
function stop() {
  playing = false;
  cancelAnimationFrame(raf);
  $("play").querySelector("path").setAttribute("d", "M6 4v16l13-8Z");
  $("play").setAttribute("aria-label", "Play");
  $("play").title = "Play";
  if (run) history.replaceState(null, "", link());
}
function seek(t) {
  show(t);
  stop();
}
function play() {
  if (playing) {
    stop();
    return;
  }
  if (frame === run.action.length) show(0);
  $("play").querySelector("path").setAttribute("d", "M5 5h5v14H5zm9 0h5v14h-5Z");
  $("play").setAttribute("aria-label", "Pause");
  $("play").title = "Pause";
  playing = true;
  let time = performance.now();
  const tick = (now) => {
    const step = 1000 / (catalog.hz * Number($("speed").value));
    const n = Math.floor((now - time) / step);
    if (n > 0) {
      show(frame + n);
      time += n * step;
    }
    if (frame === run.action.length) stop();
    else raf = requestAnimationFrame(tick);
  };
  raf = requestAnimationFrame(tick);
}
async function loadEpisode(id, t = 0) {
  const epoch = ++generation;
  stop();
  run = null;
  key = id;
  $("player").inert = true;
  $("loading").hidden = false;
  buttons();
  try {
    const loaded = await get("/" + dir + "/" + key);
    if (epoch !== generation) return;
    run = loaded;
    visibility();
    $("scrub").max = run.action.length;
    seek(t);
    $("player").inert = false;
    $("loading").hidden = true;
  } catch (error) {
    if (epoch === generation) message(error);
  }
}
async function loadDataset(name, id, t = 0) {
  const epoch = ++generation;
  stop();
  run = null;
  dir = name;
  $("dataset").value = name;
  $("review").inert = true;
  try {
    const data = await get("/" + name);
    if (epoch !== generation) return;
    catalog = data;
    text("task-title", tasks[catalog.task]);
    const { episodes, training_episodes, training_steps, failure } = catalog.summary;
    text(
      "summary",
      `${episodes} attempts · ${failure} failed · ${training_episodes} training episodes · ${training_steps.toLocaleString("en-US")} action steps for training`,
    );
    text("rate", catalog.hz + " Hz");
    const layouts = new Map(Object.values(catalog.episodes).map((e) => [e.case, e.layout_split]));
    $("layout").replaceChildren(
      ...Array.from(layouts, ([k, split]) => new Option("Layout " + k.slice(7) + " · " + title(split), k)),
    );
    $("review").hidden = false;
    $("review").inert = false;
    cameras();
    if (id && !Object.hasOwn(catalog.episodes, id))
      throw Error("This episode is missing. Open VLA recordings to choose a new attempt.");
    await loadEpisode(id || Object.keys(catalog.episodes)[0], t);
  } catch (error) {
    if (epoch === generation) message(error);
  }
}
$("refresh").onclick = () => location.reload();
$("dataset").onchange = (e) => loadDataset(e.target.value);
$("layout").onchange = (e) => {
  const current = catalog.episodes[key];
  const item = Object.entries(catalog.episodes).find(
    ([, row]) => row.case === e.target.value && row.goal === current.goal && row.control === current.control,
  );
  if (item) loadEpisode(item[0], frame);
};
$("scrub").oninput = (e) => seek(+e.target.value);
$("play").onclick = play;
$("previous").onclick = () => seek(frame - 1);
$("next").onclick = () => seek(frame + 1);
for (const name of ["action", "camera"]) {
  $(name + "-tab").onclick = () => panel(name);
}
if (params.get("panel") === "camera") panel("camera");
$("share").onclick = async () => {
  if (!run) return;
  stop();
  try {
    await navigator.clipboard.writeText(link());
    text("share", "Link copied");
  } catch {
    text("share", "Copy the address bar");
  }
  setTimeout(() => text("share", "Copy frame link"), 2200);
};
document.addEventListener("keydown", (e) => {
  if (!run || e.target.closest("select,input,button,a") || e.metaKey || e.altKey || e.ctrlKey) return;
  if (e.code === "Space") {
    e.preventDefault();
    play();
  }
  if (e.code === "ArrowLeft") seek(frame - 1);
  if (e.code === "ArrowRight") seek(frame + 1);
});
try {
  const names = await get("");
  if (names.length) {
    $("dataset").replaceChildren(...names.map((n) => new Option(n, n)));
    const wanted = params.get("dataset");
    const t = Number(params.get("frame"));
    if (wanted && !names.includes(wanted))
      throw Error("This dataset is missing. Open VLA recordings to choose a local export.");
    await loadDataset(wanted || names[0], params.get("episode"), Number.isInteger(t) ? t : 0);
  } else message();
} catch (error) {
  message(error);
}
