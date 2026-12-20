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
const tasks = { transfer: "Panda transfers", sort: "Panda package sorting", mug: "Panda mug transfers", drawer: "Panda drawer closures" };
const methods = {
  rim: "Rim grasp",
  handle: "Handle grasp",
  weak: "Weak grip",
  close: "Close drawer",
  overtravel: "Overtravel",
};
const controlName = (row) => (catalog.task === "transfer" ? "Weak grip" : methods[row.goal]);
let recording,
  catalog,
  controller = "",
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
const isHold = (row) => row.goal === "still" || row.goal === "hold";
function label(row) {
  const badge = node("span", "", "choice");
  if (isHold(row)) {
    badge.append(node("span", "Ⅱ", "still-mark"), "Keep still");
  } else if (catalog.task === "sort") {
    const steps = row.goal.split("-then-").map((goal) => {
      const [color, target] = goal.split("-");
      if (target === "lift") return "lift " + color;
      if (target === "return") return "lift and return " + color;
      return color + " → " + target;
    });
    badge.append(steps.join(", then "));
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
  const all = Object.entries(catalog.episodes).filter(([, e]) => e.case === row.case);
  const paths = new Map(
    all.filter(([, e]) => !isHold(e) && e.path_seed != null).map(([, e]) => [e.path_index, e.path_seed]),
  );
  const route = $("route");
  const routeIndex = isHold(row) ? Number(route.value) : row.path_index;
  route.hidden = paths.size < 2;
  route.replaceChildren(...Array.from(paths, ([i, seed]) => new Option(`Path ${i + 1} · Seed ${seed}`, i)));
  if (paths.has(routeIndex)) route.value = String(routeIndex);
  const cases = all.filter(([, e]) => route.hidden || isHold(e) || e.path_index === Number(route.value));
  text("attempt-total", all.length);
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
  text(
    "split",
    row.training
      ? "Training"
      : row.control
        ? controlName(row)
        : row.status === "failure"
          ? "Failed"
          : title(row.split),
  );
  $("split").className =
    "pill " + (row.training ? "ok" : row.control || row.status === "failure" ? "bad" : "");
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
  } else if (row.goal.includes("-then-")) {
    if (result.reason) {
      pair(metrics, "Order check", result.reason);
    } else {
      pair(metrics, "Handoff frame", result.handoff_tick);
      pair(metrics, "First final error", mm(result.first_final_error_m));
      pair(metrics, "Second final error", mm(result.second.target_error_m));
    }
  } else if (row.goal === "still") {
    pair(metrics, "Package motion", mm(result.object_motion_m));
  } else {
    pair(metrics, "Peak lift", mm(result.peak_lift_m));
    if (result.held != null) pair(metrics, "Held up", result.held ? "Yes" : "No");
    else pair(metrics, "Final target error", mm(result.target_error_m));
  }
  if (result.unrequested_motion_m != null) pair(metrics, "Other motion", mm(result.unrequested_motion_m));
  text(
    "eligibility",
    controller
      ? title(row.layout_split) + " policy rollout. Excluded from training."
      : row.training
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
let plotCursors = [];
function plots() {
  plotCursors = [];
  const container = $("plots");
  container.replaceChildren();
  const xy = (p) => p.slice(0, 2).map((n) => n * 1000);
  const z = (p, t) => [t, p[2] * 1000];
  const chart = (name, project, isTop) => {
    const measured = run.tcp.map(project);
    const targets = run.action.map(project);
    const lo = [Infinity, Infinity],
      hi = [-Infinity, -Infinity];
    for (const point of [...measured, ...targets]) {
      point.forEach((a, i) => {
        lo[i] = Math.min(a, lo[i]);
        hi[i] = Math.max(a, hi[i]);
      });
    }
    const h = isTop ? 132 : 84;
    const sx = 200 / Math.max(hi[0] - lo[0], 1);
    const sy = (h - 24) / Math.max(hi[1] - lo[1], 10);
    const scale = Math.min(sx, sy, 2);
    const x = (a) => 110 + (a - (lo[0] + hi[0]) / 2) * (isTop ? scale : sx);
    const y = (a) => h / 2 - (a - (lo[1] + hi[1]) / 2) * (isTop ? scale : sy);
    const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    svg.setAttribute("viewBox", `0 0 220 ${h}`);
    svg.setAttribute("aria-label", name);
    svg.setAttribute("role", "img");
    function add(tag, attrs) {
      const el = document.createElementNS(svg.namespaceURI, tag);
      for (const [k, v] of Object.entries(attrs)) el.setAttribute(k, v);
      svg.append(el);
      return el;
    }
    const header = node("div", "", "between");
    header.append(
      node("h3", name),
      node("span", isTop ? "X →   Y ↑" : Math.round(lo[1]) + "–" + Math.round(hi[1]) + " mm"),
    );
    container.append(header, svg);
    if (isTop) {
      add("path", { d: `M10 120v3h${50 * scale}v-3`, class: "ruler" });
      add("text", { x: 10, y: 116 }).textContent = "50 mm";
    } else {
      const line = add("line", { y1: 0, y2: h, class: "ruler" });
      plotCursors.push((t) => {
        line.setAttribute("x1", x(t));
        line.setAttribute("x2", x(t));
      });
    }
    for (const [points, style] of [
      [measured, "measured"],
      [targets, "target"],
    ]) {
      add("polyline", {
        points: points.map(([a, b]) => x(a) + "," + y(b)).join(" "),
        class: style,
      });
    }
    for (const [points, style] of [
      [targets, "target"],
      [measured, "measured"],
    ]) {
      const cursor = add("circle", { r: 4, class: style });
      plotCursors.push((t) => {
        cursor.setAttribute("visibility", points[t] ? "visible" : "hidden");
        if (!points[t]) return;
        cursor.setAttribute("cx", x(points[t][0]));
        cursor.setAttribute("cy", y(points[t][1]));
      });
    }
  };
  chart("Top view", xy, true);
  chart("Height over time", z, false);
  const stats = $("path-stats");
  stats.replaceChildren();
  const distance = run.tcp
    .slice(1)
    .reduce((acc, p, i) => acc + Math.hypot(...p.map((v, j) => v - run.tcp[i][j])), 0);
  pair(stats, "Tool travel", mm(distance));
  pair(stats, "Controls", run.action.length);
  const row = catalog.episodes[key];
  if (row.path_seed != null && !isHold(row)) pair(stats, "Path seed", row.path_seed);
  const link = $("download-path");
  link.href = "data:application/json;charset=utf-8," + encodeURIComponent(JSON.stringify(run.action) + "\n");
  link.download = downloadStem() + "-actions.json";
}
const downloadStem = () => (controller ? controller + "-" + key : key);
function pythonPath() {
  // Only the Python path format contains a complete reset plan in the export.
  const enabled = recording.episodes[key].path_index != null;
  $("python-path").hidden = !enabled;
  if (!enabled) return;
  const asset = {
    mug: "turbosquid_objects",
    drawer: "articulated_objects/white_cabinet.xml",
  }[catalog.task];
  const quote = JSON.stringify;
  const script = [
    '"""Run with ./roboscenario python FILE.py from your RoboScenario checkout."""',
    "",
    ...(asset ? ["import os"] : []),
    "from pathlib import Path",
    "",
    "from roboscenario import load_path",
    "",
    'workspace = Path("runs/workspace")',
    "scene, remaining = load_path(",
    '    workspace / "vla" / ' + quote(dir) + ",",
    "    " + quote(key) + ",",
    "    frame=" + frame + ",",
    ...(asset ? ['    asset=Path(os.environ["LIBERO_ASSETS"]) / ' + quote(asset) + ","] : []),
    ...(controller ? ['    policy=workspace / "policies" / ' + quote(controller) + ","] : []),
    ")",
    "print(scene.instruction, scene.steps)",
    "",
    "# Edit the remaining XYZ targets (m) and per-finger force (N) here.",
    "observation = scene.observe()",
    "for action in remaining:",
    "    observation = scene.step(action)",
    "print(scene.score())",
    "",
    "# To save the modified run, choose a fresh directory and uncomment.",
    '# scene.save(workspace / "vla" / "edited-path")',
    "",
  ].join("\n");
  const a = $("download-python");
  a.href = "data:text/plain;charset=utf-8," + encodeURIComponent(script);
  a.download = downloadStem() + "-frame-" + frame + ".py";
  a.textContent = "Download Python at frame " + frame;
  text(
    "python-note",
    "Uses this local recording. " +
      (asset ? "Set LIBERO_ASSETS before running." : "Edit the script to try another motion."),
  );
}
function panel(name) {
  for (const item of ["action", "path", "camera"]) {
    $(item + "-tab").setAttribute("aria-pressed", name === item);
    $(item + "-info").hidden = name !== item;
  }
  $("visibility").hidden = name !== "camera" || !run?.visibility;
  if (run) history.replaceState(null, "", link());
}
function show(t) {
  frame = Math.min(run.time.length - 1, Math.max(0, t));
  pythonPath();
  $("scrub").value = frame;
  $("previous").disabled = frame === 0;
  $("next").disabled = frame === run.action.length;
  text("time", run.time[frame].toFixed(2) + " s / " + run.time.at(-1).toFixed(2) + " s");
  text("frame", "Frame " + frame + " / " + run.action.length);
  const action = run.action[frame];
  for (const update of plotCursors) update(frame);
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
    img.parentElement.download = downloadStem() + "-" + catalog.cameras[i].mount.name + "-" + frame + ".png";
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
  if (controller) query.set("policy", controller);
  if (!$("camera-info").hidden) query.set("panel", "camera");
  if (!$("path-info").hidden) query.set("panel", "path");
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
    const prefix = controller ? "policy/" + controller + "/" : "";
    const loaded = await get("/" + dir + "/" + prefix + key);
    if (epoch !== generation) return;
    run = loaded;
    visibility();
    plots();
    $("scrub").max = run.action.length;
    seek(t);
    $("player").inert = false;
    $("loading").hidden = true;
  } catch (error) {
    if (epoch === generation) message(error);
  }
}
function selectController(name, id, t) {
  stop();
  run = null;
  controller = name;
  $("controller").value = controller;
  const policy = controller ? recording.policies[controller] : null;
  catalog = policy ? { ...recording, episodes: policy.episodes } : recording;
  if (policy) {
    const { success, episodes, failure, error, split } = policy.summary;
    const sensors = policy.views.map(title).join(" + ") || "No RGB input";
    const interval = policy.replan_every;
    text(
      "summary",
      `${title(split)} · ${success}/${episodes} passed · ${failure} failed · ${error} errors · ${sensors} · ${interval} control${interval === 1 ? "" : "s"} per plan`,
    );
  } else {
    const { episodes, training_episodes, training_steps, failure } = catalog.summary;
    text(
      "summary",
      `${episodes} attempts · ${failure} failed · ${training_episodes} training episodes · ${training_steps.toLocaleString("en-US")} action steps for training`,
    );
  }
  const layouts = new Map(Object.values(catalog.episodes).map((e) => [e.case, e.layout_split]));
  $("layout").replaceChildren(
    ...Array.from(
      layouts,
      ([k, split]) => new Option("Layout " + k.replace(/^layout-/, "") + " · " + title(split), k),
    ),
  );
  if (id && !Object.hasOwn(catalog.episodes, id))
    throw Error("This episode is missing. Open VLA recordings to choose a new attempt.");
  return loadEpisode(id || Object.keys(catalog.episodes)[0], t);
}
async function loadDataset(name, id, t = 0, selected = "") {
  const epoch = ++generation;
  stop();
  run = null;
  dir = name;
  $("dataset").value = name;
  $("review").inert = true;
  try {
    const data = await get("/" + name);
    if (epoch !== generation) return;
    recording = data;
    const policies = Object.entries(recording.policies);
    $("controller-label").hidden = !policies.length;
    $("controller").replaceChildren(
      new Option("Recorded paths", ""),
      ...policies.map(([value, policy]) => {
        const option = new Option(policy.summary.policy, value);
        option.title = value;
        option.disabled = !Object.keys(policy.episodes).length;
        return option;
      }),
    );
    if (
      selected &&
      (!Object.hasOwn(recording.policies, selected) ||
        !Object.keys(recording.policies[selected].episodes).length)
    )
      throw Error("This policy has no playable run for this dataset.");
    text("task-title", tasks[recording.task]);
    text("rate", recording.hz + " Hz");
    $("review").hidden = false;
    $("review").inert = false;
    catalog = recording;
    cameras();
    await selectController(selected, id, t);
  } catch (error) {
    if (epoch === generation) message(error);
  }
}
$("refresh").onclick = () => location.reload();
$("dataset").onchange = (e) => loadDataset(e.target.value);
$("controller").onchange = (e) => {
  const name = e.target.value;
  const rows = name ? recording.policies[name].episodes : recording.episodes;
  const current = catalog.episodes[key];
  const matching = Object.entries(rows).filter(([, row]) => row.goal === current.goal);
  const same = matching.find(([, row]) => row.case === current.case);
  selectController(name, Object.hasOwn(rows, key) ? key : (same ?? matching[0])?.[0], frame);
};
$("layout").onchange = $("route").onchange = (e) => {
  const current = catalog.episodes[key];
  const item = Object.entries(catalog.episodes).find(([, row]) => {
    if (row.case !== $("layout").value) return false;
    if (isHold(current) && e.target === $("route")) {
      return !isHold(row) && row.path_index === Number($("route").value);
    }
    return (
      row.goal === current.goal &&
      row.control === current.control &&
      ($("route").hidden || isHold(row) || row.path_index === Number($("route").value))
    );
  });
  if (item) loadEpisode(item[0], frame);
  else if (controller) {
    const fallback = Object.keys(catalog.episodes).find(
      (id) => catalog.episodes[id].case === $("layout").value,
    );
    if (fallback) loadEpisode(fallback, frame);
  }
};
$("scrub").oninput = (e) => seek(+e.target.value);
$("play").onclick = play;
$("previous").onclick = () => seek(frame - 1);
$("next").onclick = () => seek(frame + 1);
for (const name of ["action", "path", "camera"]) {
  $(name + "-tab").onclick = () => panel(name);
}
if (["path", "camera"].includes(params.get("panel"))) panel(params.get("panel"));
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
    await loadDataset(
      wanted || names[0],
      params.get("episode"),
      Number.isInteger(t) ? t : 0,
      params.get("policy") || "",
    );
  } else message();
} catch (error) {
  message(error);
}
