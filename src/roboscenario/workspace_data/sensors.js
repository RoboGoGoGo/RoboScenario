// Work from recorded observations alone. Never advance the simulator during playback.
const $ = (id) => document.getElementById(id);
const robot = $("robot"),
  recording = $("recording"),
  trial = $("trial") || { value: "0" };
const seek = $("seek"),
  play = $("play"),
  speed = $("speed"),
  channels = $("channels");
const offline = window.sensorArchive;
const label = (name) =>
  name
    .replaceAll("__", " / ")
    .replaceAll("_", " ")
    .replace(/\b\w/g, (c) => c.toUpperCase())
    .replace("Scara", "SCARA")
    .replace("Imu", "IMU");
const el = (tag, text, cls) => {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (cls) node.className = cls;
  return node;
};
let library,
  source,
  attempt,
  current,
  position,
  playing,
  timer,
  revision = 0;
const cache = new Map();
const track = $("track"),
  modes = document.querySelectorAll("[data-profile]");
let profile,
  demo,
  deadline,
  labels = {};

async function get(path) {
  if (offline) return path === "" ? offline.catalog : structuredClone(offline.frames[path]);
  const response = await fetch("/api/sensors" + path);
  if (!response.ok) throw Error("Recording unavailable");
  return response.json();
}

async function bytes(string) {
  const data = atob(string),
    raw = new Uint8Array(data.length);
  for (let i = 0; i < data.length; i++) raw[i] = data.charCodeAt(i);
  const stream = new Blob([raw]).stream().pipeThrough(new DecompressionStream("deflate"));
  return new Response(stream).arrayBuffer();
}

async function decode(frame) {
  await Promise.all(
    Object.values(frame.cameras).map(async (view) => {
      if (view.rgb) view.rgb = new Uint8Array(await bytes(view.rgb));
      if (view.instance) view.instance = new Uint32Array(await bytes(view.instance));
      if (view.depth) view.depth = new Float32Array(await bytes(view.depth));
    }),
  );
  return frame;
}

async function studio(i) {
  const { id, views, width, height, inspection = [], encoding = "png" } = demo;
  const base = "/api/sensors/" + id + "/" + trial.value + "/" + i + "/";
  // Keep the saved view index when selecting a subset of the HD cameras.
  const selected = views.map((name, index) => [name, index]).filter(([name]) => {
    if (profile === "demo") return true;
    const context = inspection.includes(name);
    return profile === "policy" ? context : !context;
  });
  const pairs = await Promise.all(
    selected.map(async ([name, n]) => {
      const response = await fetch(base + n + "." + encoding);
      if (!response.ok) throw Error("Demo image unavailable");
      const bitmap = await createImageBitmap(await response.blob());
      if (bitmap.width !== width || bitmap.height !== height) throw Error("Demo dimensions changed");
      return [name, bitmap];
    }),
  );
  return Object.fromEntries(pairs);
}

async function loadFrame(path, i) {
  const policyOnly = profile === "policy" && (!demo?.inspection?.length || $("recording"));
  const [frame, images] = await Promise.all([
    profile === "demo" ? { cameras: {}, signals: {}, scans: {} } : get(path).then(decode),
    policyOnly ? {} : studio(profile === "demo" ? i : demo.matched[i]),
  ]);
  return { ...frame, images };
}

function read(i) {
  const path = "/" + source.id + "/" + trial.value + "/" + i;
  if (!cache.has(path)) {
    const promise = loadFrame(path, i);
    cache.set(path, promise);
    promise.catch(() => {
      if (cache.get(path) === promise) cache.delete(path);
    });
    if (cache.size > 5) cache.delete(cache.keys().next().value);
  }
  return cache.get(path);
}

function panel(title, width, height, stream) {
  const card = el("section", undefined, "sensor");
  const header = el("header"),
    canvas = el("canvas"),
    footer = el("footer");
  const info = el("span"),
    value = el("output");
  canvas.width = width;
  canvas.height = height;
  canvas.setAttribute("aria-label", title);
  header.append(el("h2", title));
  footer.append(info, value);
  card.append(header, canvas, footer);
  card.dataset.stream = stream;
  channels.append(card);
  return { header, canvas, info, value };
}

function presentation(name) {
  const { width, height } = current.images[name];
  const { canvas, header, info, value } = panel(
    (demo.external ? "External view" : label(name)) + (profile === "policy" ? " · Context" : " · Demo"),
    width,
    height,
    name,
  );
  const ctx = canvas.getContext("2d", { alpha: false });
  info.textContent = width + " × " + height + " · Studio RGB";
  canvas.classList.add("studio");
  if (videoLinks[name]) {
    const download = el("a", "↓ MP4", "video-link");
    download.href = videoLinks[name];
    download.download = "";
    download.title = "Download " + label(name) + " video · " + height + "p";
    download.setAttribute("aria-label", download.title);
    header.append(download);
  }
  const expand = el("button", "Full screen");
  expand.onclick = () => canvas.requestFullscreen();
  if (document.fullscreenEnabled) header.append(expand);
  return () => {
    ctx.drawImage(current.images[name], 0, 0);
    value.textContent = attempt.times[position].toFixed(3) + " s";
  };
}

function camera(name) {
  const initial = current.cameras[name],
    { width, height } = initial;
  const { header, canvas, info, value } = panel(
    label(name) + (profile === "compare" ? " · Policy" : " camera"),
    width,
    height,
    name,
  );
  const ctx = canvas.getContext("2d"),
    image = ctx.createImageData(width, height);
  const modes = el("div", undefined, "modes");
  let mode = initial.rgb ? "rgb" : "depth",
    pixel;
  for (const [key, text] of [
    ["rgb", "RGB"],
    ["depth", "Depth"],
    ["instance", "IDs"],
  ]) {
    if (!initial[key]) continue;
    const button = el("button", text);
    button.dataset.mode = key;
    button.onclick = () => {
      mode = key;
      draw();
    };
    modes.append(button);
  }
  header.append(modes);
  function inspect() {
    const view = current.cameras[name];
    if (pixel === undefined) {
      value.textContent =
        mode === "instance"
          ? "Evaluation · point to inspect"
          : view.depth
            ? "Point to inspect depth"
            : "Point to inspect RGB";
      return;
    }
    const depth = view.depth?.[pixel];
    const measurement =
      mode === "instance"
        ? labels[view.instance[pixel]] || "ID " + view.instance[pixel]
        : view.depth
          ? Number.isFinite(depth)
            ? depth.toFixed(3) + " m"
            : "No return"
          : "RGB " + view.rgb.slice(pixel * 3, pixel * 3 + 3).join(" ");
    value.textContent = (pixel % width) + ", " + Math.floor(pixel / width) + " px · " + measurement;
  }
  canvas.onpointermove = canvas.onpointerdown = (event) => {
    const rect = canvas.getBoundingClientRect();
    const scale = Math.min(rect.width / width, rect.height / height);
    const x = Math.floor((event.clientX - rect.left - rect.width / 2) / scale + width / 2);
    const y = Math.floor((event.clientY - rect.top - rect.height / 2) / scale + height / 2);
    pixel = x >= 0 && x < width && y >= 0 && y < height ? y * width + x : undefined;
    inspect();
  };
  canvas.onpointerleave = () => {
    pixel = undefined;
    inspect();
  };
  function draw() {
    const view = current.cameras[name],
      rgba = image.data;
    for (const button of modes.children)
      button.setAttribute("aria-pressed", button.dataset.mode === mode);
    for (let i = 0; i < width * height; ++i) {
      const j = i * 4;
      if (mode === "rgb") {
        rgba[j] = view.rgb[i * 3];
        rgba[j + 1] = view.rgb[i * 3 + 1];
        rgba[j + 2] = view.rgb[i * 3 + 2];
      } else if (mode === "instance") {
        const id = view.instance[i];
        const color = Math.imul(id, 0x9e3779b1);
        rgba[j + 1] = (color >>> 8) & 255;
        rgba[j + 2] = color & 255;
        rgba[j] = (color >>> 16) & 255;
      } else {
        const d = view.depth[i],
          a = 1 / (1 + d);
        // Bright near surfaces, dark blue at distance. Missing samples remain black.
        rgba[j] = 255 * a ** 4;
        rgba[j + 1] = 255 * a;
        rgba[j + 2] = 255 * Math.sqrt(a);
      }
      rgba[j + 3] = 255;
    }
    ctx.putImageData(image, 0, 0);
    info.textContent = width + " × " + height + (mode === "depth" ? " · Brighter is nearer" : "");
    inspect();
  }
  return draw;
}

function lidar(name) {
  const { header, canvas, info, value } = panel(
    label(name).replace(/Lidar/g, "LiDAR") + (name.endsWith("lidar") ? " scan" : " · LiDAR"),
    800,
    500,
    name,
  );
  const ctx = canvas.getContext("2d");
  const ring = el("select");
  ring.setAttribute("aria-label", label(name) + " elevation");
  const angles = current.scans[name].angles,
    colors = ["#54e9cc", "#ffbf63", "#8cc4ff", "#fc92bf"];
  if (angles.length > 1) ring.add(new Option("All elevations", "all"));
  angles.forEach((a, i) => ring.add(new Option(a + "° elevation", i)));
  header.append(ring);
  let pointer;
  ring.onchange = () => {
    pointer = null;
    draw();
  };
  canvas.onpointermove = canvas.onpointerdown = (e) => {
    const r = canvas.getBoundingClientRect();
    pointer = [((e.clientX - r.left) * 800) / r.width, ((e.clientY - r.top) * 500) / r.height];
    draw();
  };
  canvas.onpointerleave = () => {
    pointer = null;
    draw();
  };
  function draw() {
    const scan = current.scans[name],
      n = scan.ranges[0].length;
    const rows = ring.value === "all" ? angles.map((_, i) => i) : [Number(ring.value)];
    const cx = 400,
      cy = 250,
      radius = 208;
    let max = 0,
      hits = 0,
      closest = Infinity,
      pick = null,
      distance = Infinity;
    for (const i of rows)
      for (const d of scan.ranges[i]) {
        if (d === null) continue;
        max = Math.max(max, d);
        closest = Math.min(closest, d);
        hits++;
      }
    const limit = Math.min(scan.maximum, Math.max(1, Math.ceil(max || scan.maximum)));
    ctx.fillStyle = "#0c1b26";
    ctx.fillRect(0, 0, 800, 500);
    ctx.font = "18px system-ui";
    ctx.lineWidth = 1.5;
    ctx.strokeStyle = "#2a4451";
    ctx.fillStyle = "#9ab5c6";
    ctx.beginPath();
    ctx.moveTo(cx, cy - radius);
    ctx.lineTo(cx, cy + radius);
    ctx.moveTo(cx - radius, cy);
    ctx.lineTo(cx + radius, cy);
    ctx.stroke();
    for (let j = 1; j <= 4; ++j) {
      ctx.beginPath();
      ctx.arc(cx, cy, (radius * j) / 4, 0, 2 * Math.PI);
      ctx.stroke();
      if (j % 2 === 0) ctx.fillText((limit * j) / 4 + " m", cx + (radius * j) / 4 + 6, cy - 8);
    }
    ctx.fillText("+X  forward", cx - 48, 26);
    ctx.fillText("+Y  left", cx - radius - 87, cy + 6);
    for (const i of rows) {
      ctx.fillStyle = colors[i % colors.length];
      if (rows.length > 1 && rows.length <= 8) ctx.fillText(angles[i] + "°", 26, 37 + 26 * i);
      scan.ranges[i].forEach((d, j) => {
        if (d === null) return;
        const theta = (j * 2 * Math.PI) / n;
        // Polar range per ring, +X upwards and +Y to the left.
        const r = (d / limit) * radius,
          x = cx - r * Math.sin(theta),
          y = cy - r * Math.cos(theta);
        ctx.fillRect(x - 2.5, y - 2.5, 5, 5);
        if (pointer) {
          const delta = (pointer[0] - x) ** 2 + (pointer[1] - y) ** 2;
          if (delta < distance) {
            distance = delta;
            pick = { x, y, d, i, j };
          }
        }
      });
    }
    ctx.fillStyle = "white";
    ctx.beginPath();
    ctx.moveTo(cx, cy - 9);
    ctx.lineTo(cx - 6, cy + 6);
    ctx.lineTo(cx + 6, cy + 6);
    ctx.fill();
    info.textContent = hits + " / " + n * rows.length + " returns";
    if (pick) {
      ctx.strokeStyle = "white";
      ctx.beginPath();
      ctx.arc(pick.x, pick.y, 8, 0, 2 * Math.PI);
      ctx.stroke();
      value.textContent =
        pick.d.toFixed(3) +
        " m · " +
        ((pick.j * 360) / n).toFixed(1) +
        "° az · " +
        angles[pick.i] +
        "° el";
    } else
      value.textContent = hits ? "Nearest " + closest.toFixed(3) + " m · Point to inspect" : "No returns";
  }
  return draw;
}

function signals() {
  const card = el("section", undefined, "sensor vectors"),
    head = el("header"),
    list = el("dl");
  card.dataset.stream = "@readings";
  head.append(el("h2", "Instrument and joint readings"));
  card.append(head, list);
  channels.append(card);
  const units = {
    specific_force_m_s2: "Specific force (m/s²)",
    gyro_rad_s: "Gyroscope (rad/s)",
    force_n: "Contact force (N)",
    normal_n: "Pad loads (N)",
  };
  const values = Object.keys(current.signals).map((key) => {
    let title = { q: "Joint positions (rad or m)", v: "Joint velocities (rad/s or m/s)" }[key];
    for (const [suffix, text] of Object.entries(units)) {
      if (key.endsWith("_" + suffix)) {
        title = label(key.slice(0, -suffix.length - 1)) + " · " + text;
        break;
      }
    }
    const item = el("div"),
      output = el("dd");
    item.append(el("dt", title || label(key)), output);
    list.append(item);
    return () => (output.textContent = current.signals[key].map((x) => x.toFixed(3)).join("   "));
  });
  return () => values.forEach((update) => update());
}

let draws, videoLinks = {};
function setup() {
  channels.replaceChildren();
  const views = Object.keys(current.cameras).sort(
    (a, b) => Number(a.includes("__")) - Number(b.includes("__")),
  );
  const scans = Object.keys(current.scans).sort(
    (a, b) => Number(a.includes("__")) - Number(b.includes("__")),
  );
  draws = [];
  const external = profile === "compare" && demo.external;
  channels.classList.toggle("external", external);
  if (external && scans.length) draws.push(lidar(scans.shift()));
  const signalsFirst = external && !draws.length && Object.keys(current.signals).length;
  if (signalsFirst) draws.push(signals());
  for (const name of Object.keys(current.images)) {
    const n = views.indexOf(name);
    if (n !== -1) draws.push(camera(views.splice(n, 1)[0]));
    draws.push(presentation(name));
  }
  if (views.length) draws.push(camera(views.shift()));
  if (scans.length) draws.push(lidar(scans.shift()));
  draws.push(...views.map(camera), ...scans.map(lidar));
  if (!signalsFirst && Object.keys(current.signals).length) draws.push(signals());
  const picker = $("stream");
  if (picker) {
    const keys = [...new Set(Array.from(channels.children, (c) => c.dataset.stream))];
    const last = picker.value;
    const four = channels.querySelectorAll(".sensor canvas").length === 4;
    picker.replaceChildren(new Option(four ? "All four views" : "All streams (" + keys.length + ")", ""));
    for (const key of keys)
      picker.add(
        new Option(
          key === "@readings" ? "Joint & sensor readings" : label(key).replace(/Lidar/g, "LiDAR"),
          key,
        ),
      );
    picker.hidden = keys.length < 2;
    picker.value = keys.includes(last) ? last : "";
    picker.onchange = () => {
      channels.classList.toggle("four-views", four && !picker.value);
      for (const card of channels.children)
        card.hidden = !!picker.value && card.dataset.stream !== picker.value;
      $("streams").scrollTop = 0;
    };
    picker.onchange();
  }
}

function pause() {
  playing = false;
  deadline = 0;
  clearTimeout(timer);
  play.textContent = "Play";
}

function schedule() {
  if (!playing) return;
  if (position === attempt.times.length - 1) return pause();
  const duration = attempt.times[position + 1] - attempt.times[position];
  const now = performance.now();
  deadline = Math.max(deadline || now, now - 100) + (1000 * duration) / Number(speed.value);
  timer = setTimeout(() => show(position + 1), Math.max(0, deadline - now));
}

async function show(index) {
  const id = ++revision;
  seek.value = index;
  channels.setAttribute("aria-busy", "true");
  try {
    const frame = await read(index);
    if (id !== revision) return;
    current = frame;
    position = index;
    if (!draws) setup();
    draws.forEach((draw) => draw());
    $("error").hidden = true;
    $("previous").disabled = index === 0;
    $("next").disabled = index === attempt.times.length - 1;
    $("stamp").textContent =
      attempt.times[index].toFixed(3) + " s  ·  " + (index + 1) + " / " + attempt.times.length;
    for (let j = index + 1; j < Math.min(index + (playing ? 4 : 2), attempt.times.length); j++)
      read(j).catch(() => {});
    schedule();
  } catch {
    if (id !== revision) return;
    pause();
    draws = null;
    channels.replaceChildren();
    $("error").textContent =
      "Could not load this frame. Refresh the recording list or check the observation files and their checksums.";
    $("error").hidden = false;
    $("stamp").textContent = "Frame unavailable";
  } finally {
    if (id === revision) channels.setAttribute("aria-busy", "false");
  }
}

function openTrial() {
  const tracks = source.trials[Number(trial.value)].demos || [];
  const query = new URLSearchParams(location.search);
  track.replaceChildren();
  for (const d of tracks) track.add(new Option(d.name + " · " + d.width + " × " + d.height, d.name));
  if (tracks.some((d) => d.name === query.get("demo"))) track.value = query.get("demo");
  const wanted = query.get("mode");
  switchProfile(tracks.length && ["demo", "compare"].includes(wanted) ? wanted : "policy");
}

function switchProfile(mode, seconds = 0, keepSpeed = false) {
  pause();
  cache.clear();
  draws = null;
  channels.replaceChildren();
  attempt = source.trials[Number(trial.value)];
  profile = mode;
  demo = attempt.demos?.find((d) => d.name === track.value);
  for (const button of modes) {
    button.disabled = !demo && button.dataset.profile !== "policy";
    button.setAttribute("aria-pressed", button.dataset.profile === mode);
  }
  track.hidden = mode === "policy" || attempt.demos?.length < 2;
  channels.dataset.profile = mode;
  if (mode === "demo") attempt = { ...attempt, times: demo.times };
  $("profile-note").textContent = !demo
    ? "Recorded sensors only · No demo render saved"
    : demo.external && mode !== "policy"
      ? "External camera for replay only · No camera in policy inputs"
      : {
          policy: "Recorded policy inputs",
          demo: "Studio RGB · Saved motion",
          compare: "Same simulation tick · Policy and studio RGB",
        }[mode];
  position = attempt.times.reduce(
    (best, t, i) => (Math.abs(t - seconds) < Math.abs(attempt.times[best] - seconds) ? i : best),
    0,
  );
  $("error").hidden = true;
  $("goal").textContent = attempt.instruction;
  $("result").classList.toggle("failed", !attempt.passed);
  $("result").textContent = attempt.passed
    ? "Passed"
    : "Failed" + (attempt.failure ? " · " + label(attempt.failure) : "");
  seek.max = attempt.times.length - 1;
  if (!keepSpeed) speed.value = attempt.times.at(-1) < 0.5 ? ".05" : "1";
  $("footnote").textContent =
    "Recording · " +
    source.name +
    " · Trial " +
    String(trial.value).padStart(3, "0") +
    " · Time follows the simulation clock. Short trials open in slow motion.";
  $("stamp").textContent = "Loading…";
  $("previous").disabled = $("next").disabled = true;
  play.disabled = attempt.times.length === 1;
  if (!offline)
    history.replaceState(
      null,
      "",
      "?mode=" +
        mode +
        (demo ? "&demo=" + encodeURIComponent(demo.name) : "") +
        "#" +
        source.name.split("/").map(encodeURIComponent).join("/") +
        "/" +
        trial.value,
    );
  show(position);
}

for (const button of modes)
  button.onclick = () => switchProfile(button.dataset.profile, attempt.times[position], true);
if (track) track.onchange = () => switchProfile(profile, attempt.times[position], true);

function chooseRecording(index) {
  source = library.find((r) => r.id === recording.value);
  trial.replaceChildren();
  source.trials.forEach((t, i) => {
    if (t.robot === robot.value)
      trial.add(new Option(i + 1 + " · " + (t.passed ? "Pass" : "Fail") + " · " + t.instruction, i));
  });
  if (index !== undefined) trial.value = index;
  openTrial();
}

function chooseRobot(selected, index) {
  recording.replaceChildren();
  for (const r of library) {
    if (!r.trials.some((t) => t.robot === robot.value)) continue;
    const [folder, ...sub] = r.name.split("/");
    recording.add(new Option(sub.length ? sub.join("/") + " · " + folder : folder, r.id));
  }
  if (selected) recording.value = selected.id;
  chooseRecording(index);
}

async function load() {
  pause();
  ++revision;
  $("player").hidden = true;
  $("notice").hidden = false;
  $("notice").textContent = "Finding saved sensor recordings…";
  try {
    library = await get("");
    if (!library.length) {
      $("notice").textContent =
        "No saved sensor recordings found. Save a sensors capture under runs/ in this checkout, or under sensors/ in a custom workspace. Then refresh.";
      return;
    }
    const hash = decodeURIComponent(location.hash.slice(1)),
      split = hash.lastIndexOf("/");
    let selected = library.find((r) => r.name === hash.slice(0, split)),
      index = Number(hash.slice(split + 1));
    if (!selected?.trials[index] || !Number.isInteger(index)) {
      // Prefer an articulated camera for the initial comparison, independent of folder names.
      const wrist = library.filter((r) => r.trials[0].sensors.includes("wrist"));
      selected =
        wrist.sort(
          (a, b) =>
            Number(!!b.trials[0].demos) - Number(!!a.trials[0].demos) ||
            b.trials[0].sensors.length - a.trials[0].sensors.length ||
            b.name.localeCompare(a.name),
        )[0] || library[0];
      index = 0;
    }
    robot.replaceChildren();
    const names = new Set(library.flatMap((r) => r.trials.map((t) => t.robot)));
    for (const name of [...names].sort()) robot.add(new Option(label(name), name));
    robot.value = selected.trials[index].robot;
    $("notice").hidden = true;
    $("player").hidden = false;
    chooseRobot(selected, index);
  } catch {
    $("notice").textContent = "Could not read the sensor library. Refresh to retry.";
  }
}

// Workspace and archive use the same decoder, pixel inspector, lidar and telemetry.
export function bindReplay(data, mode) {
  ++revision;
  cache.clear();
  channels.replaceChildren();
  draws = null;
  if (!data) return [];
  source = data.sensors;
  videoLinks = Object.fromEntries((data.videos || []).map(name =>
    [name, "/api/trials/" + data.id + "/" + name + ".mp4"]
  ));
  profile = mode;
  labels = data.labels;
  attempt = source.trials[0];
  // VLA inspection must load just the actual policy observations.
  const tracks = attempt.demos || [];
  demo = mode === "vla" ? null : tracks.find(track => track.inspection?.length) || tracks[0];
  if (mode === "vla") profile = "policy";
  channels.dataset.profile = mode;
  if (mode === "demo") attempt = { ...attempt, times: demo.times };
  return attempt.times;
}
export async function displayFrame(index) {
  const id = ++revision;
  channels.setAttribute("aria-busy", "true");
  try {
    const frame = await read(index);
    if (id !== revision) return false;
    current = frame;
    position = index;
    if (!draws) setup();
    draws.forEach((draw) => draw());
    for (let j = index + 1; j < Math.min(index + 3, attempt.times.length); j++) read(j).catch(() => {});
    return true;
  } catch (error) {
    if (id !== revision) return false;
    channels.replaceChildren(el("p", "Frame unavailable. Check the recording files."));
    draws = null;
    throw error;
  } finally {
    if (id === revision) channels.setAttribute("aria-busy", "false");
  }
}
if ($("recording")) {
  play.onclick = () => {
    if (playing) return pause();
    playing = true;
    play.textContent = "Pause";
    if (channels.getAttribute("aria-busy") === "true") return;
    if (position === attempt.times.length - 1) show(0);
    else schedule();
  };
  $("previous").onclick = () => {
    pause();
    show(Math.max(0, position - 1));
  };
  $("next").onclick = () => {
    pause();
    show(Math.min(attempt.times.length - 1, position + 1));
  };
  speed.onchange = () => {
    if (playing && channels.getAttribute("aria-busy") !== "true") {
      clearTimeout(timer);
      schedule();
    }
  };
  seek.oninput = () => {
    pause();
    show(Number(seek.value));
  };
  robot.onchange = () => chooseRobot();
  recording.onchange = () => chooseRecording();
  trial.onchange = openTrial;
  $("refresh").onclick = load;
  window.onhashchange = load;
  load();
}
