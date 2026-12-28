import { bindReplay, displayFrame } from "./sensors.js";
import { Stage } from "./stage.js";

const $ = (id) => document.getElementById(id);
const svgPaths = {
  menu: "M3 6h18M3 12h18M3 18h18",
  x: "m6 6 12 12M6 18 18 6",
  history: "M3 12a9 9 0 1 0 2-6M3 3v5h5m4-1v5l3 2",
  search: "M16 10a6.5 6.5 0 1 1-13 0 6.5 6.5 0 0 1 13 0Zm-1.5 4.5L21 21",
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
  robot: "M4 7h16v12H4zM12 7V3m-2 0h4M1 11v4m22-4v4M8 11v2m8-2v2m-6 3h4",
  chevron: "m6 9 6 6 6-6",
  cafe: "M3 8h14v5a6 6 0 0 1-6 6H9a6 6 0 0 1-6-6zm14 1h2a3 3 0 0 1 0 6h-2M6 2v2m4-2v2m4-2v2",
  arm: "M3 21h13M6 21v-4h7v4M8 17 5 9m6 8-2-7M5 9a3 3 0 1 1 4-4l7 1 1 4-9 1M18 7l3 3-2 3 2 2m-4-4-2 2 2 3",
  home: "m2 11 10-9 10 9-2-2v12h-6v-7h-4v7H4V9",
  hotel: "M4 21V4h12v17M2 21h20m-6-12h4v12M8 8h1m3 0h1m-5 4h1m3 0h1m-5 4h1m3 0h1",
  fixture: "M4 4h16v16H4zm0 8h16M10 8h4m-4 8h4",
  machine:
    "M3 7h8m4 0h6M3 17h3m4 0h11m-10-10a2 2 0 1 1 4 0 2 2 0 1 1-4 0m-5 10a2 2 0 1 1 4 0 2 2 0 1 1-4 0",
  dock: "M5 20H3V4h18v16h-2m-7 0V9m-4 4 4-4 4 4",
  wait: "M3 5h18M12 20V9m-5 5 5-5 5 5",
  hold: "M3 12a9 9 0 1 0 18 0 9 9 0 1 0-18 0m7-3v6m4-6v6",
  transfer: "M3 8h15l-4-4m7 12H6l4 4",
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
const names = {
  mobile_panda: "Mobile Panda",
  porcelain_demitasse: "Porcelain cup",
  salad_tomato: "Tomato",
  tomato_bowl: "Tomato in bowl",
  egg_bowl: "Egg in bowl",
  lime_bowl: "Lime in bowl",
  plum_bowl: "Plum in bowl",
  lift_mug: "Lift the mug",
  lift_cup: "Lift the porcelain cup",
  mug_grinder: "Mug by grinder",
  cup_grinder: "Porcelain cup by grinder",
  mug_beans: "Mug by coffee beans",
  cups_hold: "Hold still",
  robot_cafe: "Robot café",
  scara_relays: "SCARA relay bench",
  scara_pick_robot: "SCARA pick robot",
  cnc_mill: "CNC mill",
  service_robot_dock: "Charging station",
  television_remote: "TV remote",
};
const pretty = (key) => names[key] || key.replaceAll("_", " ").replace(/^./, (c) => c.toUpperCase());
function counterName(t) {
  const key = t.id.split("_")[1];
  return {
    slide: "Slide " + key,
    carry: "Carry " + key,
    show: "Show " + key,
    swap: "Swap " + key + " first",
    stack: pretty(key) + " on " + t.ingredients.find(k => k !== key),
  }[t.skill];
}
function shuttleName(t) {
  const [a, b] = t.ingredients;
  return {
    gather: "Bring " + b + " back",
    exchange: "Exchange " + a + " for " + b,
    stack_island: pretty(a) + " on " + b + " · island",
    stack_counter: pretty(b) + " on " + a + " · counter",
  }[t.landmark];
}
const taskName = (t) =>
  t.bowls ? pretty(t.id.split("_").slice(1,3).join(" + ")) + " → left bowl" :
  t.meal ? pretty(t.id) :
  t.trips ? pretty(t.id.split("_")[2]) + " first · " + t.landmark :
  t.storage ? pretty(t.id.split("_")[2]) + " → " + t.landmark :
  t.stacked ? {
    unstack: "Unstack " + t.ingredients[1] + " · " + t.landmark,
    invert: "Reverse stack · " + t.landmark,
    spread: pretty(t.ingredients[1]) + " " + t.landmark + ", slide " + t.ingredients[0],
    rebuild: "Rebuild stack · " + t.landmark,
  }[t.skill] :
  t.shuttle ? shuttleName(t) :
  t.refrigerated ? pretty(t.id.split("_")[1]) + (t.landmark === "bowl" ? " → bowl" : " → table " + t.landmark) :
  t.delivery ? pretty(t.id.split("_")[1]) + " → island by " + t.landmark :
  t.skill && t.kind === "kitchen" ? counterName(t) :
  t.moves ? pretty(t.id.replace("_board_", " → ")) :
  t.kind === "kitchen"
    ? t.ingredients
      ? t.instruction.replace(" and keep it raised.", "").replace(/\.$/, "")
      : names[t.id] || (t.goal === "lift" ? "Lift the mug" : "Place mug by grinder")
    : t.kind === "inspection"
      ? "Aim at an object"
      : t.operator
        ? "Open door"
        : t.tracking
          ? "Inspect " + pretty(t.goal).toLowerCase()
          : { dock: "Dock at station", wait: "Stop 10 cm short", hold: "Hold position" }[t.goal] ||
            (t.kind === "arm"
              ? pretty(t.goal.replace("-", " relay → "))
              : "Move " + pretty(t.goal).toLowerCase());
const mm = (n) => +(n * 1000).toFixed(2) + " mm";
const angle = (n) => +((n * 180) / Math.PI).toFixed(1) + "°";
const tasksTab = $("tasks-tab"),
  objectsTab = $("objects-tab");
let stage, selectBatchTask, action, targetObject;
let trials = [],
  times = [],
  cursor = 0,
  mode = "policy",
  generation = 0;
let catalog = [],
  scene,
  task,
  control,
  trial,
  busy = false,
  frame = 0,
  speed = 1,
  playing = false;
let requestId = 0,
  animation = 0,
  playback = 0;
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
  const result = await response.json();
  if (!response.ok) throw Error(result.error || "Could not complete the request.");
  return result;
}
function message(text, error = false) {
  $("message").className = error ? "error" : "";
  $("message").textContent = text;
  $("message").hidden = !text;
}
function showLibrary(open) {
  $("library").classList.toggle("show", open);
  $("menu").setAttribute("aria-expanded", open);
  $("curtain").hidden = !open;
  if (open) $("search").focus();
}
$("menu").onclick = () => showLibrary(!$("library").classList.contains("show"));
$("close-library").onclick = $("curtain").onclick = () => showLibrary(false);
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape") showLibrary(false);
});
function openTarget(target) {
  if (busy) return;
  const seed = $("seed").checkValidity() ? $("seed").valueAsNumber : 100;
  return openScene(catalog[0].id, target.command, null, target.ingredients, seed);
}

function actionButton(entry) {
  const el = button(entry.label, () => {
    const target = entry.targets.find(t => t.asset === task?.target) || entry.targets[0];
    openTarget(target);
  });
  el.dataset.action = entry.action;
  el.setAttribute("aria-pressed", entry === action);
  return el;
}

function renderLibrary() {
  const list = $("scenes");
  list.replaceChildren();
  const query = $("search").value.trim().toLowerCase();
  const home = catalog[0];
  if (!query) {
    list.append(node("h3", "Simple tasks"));
    for (const entry of home.actions) {
      const el = actionButton(entry);
      el.prepend(icon(entry.action === "lift" ? "arm" : "transfer"));
      el.append(node("small", entry.targets.length + " objects"));
      list.append(el);
    }
  }
  const groups = new Map();
  for (const id of home.goals) {
    const text = home.instructions[id];
    const keywords = id.startsWith("clear_") ? " unpack groceries" : id.startsWith("bus_") ? " clear dining table" : "";
    const searchable = (id.replaceAll("_", " ") + " " + text + keywords).toLowerCase();
    if (!query.replaceAll("_", " ").split(/\s+/).every((word) => searchable.includes(word))) continue;
    const group = home.meals[id] ? "Meal preparation" : home.fridge_goals.includes(id) ? "Refrigerator"
      : home.storage_goals[id] ? pretty(home.storage_goals[id])
      : home.shuttle_goals[id] ? "Island shuttle"
      : home.stacked_goals[id] ? "Stacked pantry"
      : home.island_goals[id] ? "Island delivery"
      : home.board_goals[id] ? "Cutting board"
      : home.counter_goals[id] ? "Open counter"
      : home.food_sets.flat().some(k => id === "lift_" + k || id === k + "_bowl") ? "Bowl"
      : "Coffee station";
    if (!groups.has(group)) groups.set(group, []);
    groups.get(group).push(id);
  }
  const commands = node("details");
  commands.id = "commands";
  commands.open = !!query || (!!task && !action);
  commands.append(node("summary", query ? "Search results" : "All commands"));
  if (groups.size) list.append(commands);
  for (const [heading, goals] of groups) {
    commands.append(node("h3", heading));
    for (const id of goals) {
      const el = button(pretty(id), () => openScene(home.id, id), "arm");
      el.dataset.goal = id;
      el.setAttribute("aria-current", id === task?.id);
      el.title = home.instructions[id];
      commands.append(el);
    }
  }
  if (!groups.size) list.append(node("p", "No matching tasks."));
}
$("search").oninput = renderLibrary;
function pane(objects) {
  tasksTab.setAttribute("aria-pressed", !objects);
  objectsTab.setAttribute("aria-pressed", objects);
  $("objects-pane").hidden = !objects;
  $("task-pane").hidden = objects;
  if (!objects && task) stage.select(stage.task || task);
}
tasksTab.onclick = () => pane(false);
objectsTab.onclick = () => pane(true);
function inspectObjects() {
  $("objects").replaceChildren();
  $("inspect-note").textContent =
    (scene.tasks.length ? "" : "This layout has no runnable tasks yet. ") +
    "Choose an object to inspect it in isolation.";
  for (const obj of scene.instances) {
    const el = button(
      pretty(obj.name),
      () => {
        $("objects")
          .querySelectorAll("button")
          .forEach((b) => b.setAttribute("aria-pressed", b === el));
        stage.inspect(obj);
      },
      "cube",
    );
    el.append(node("small", Object.values(obj.links).flat().length + " parts"));
    $("objects").append(el);
  }
}
function counter(row, data) {
  const enabled = row?.ingredients && !data.diagnostics;
  $("worktop").hidden = !enabled;
  if (!enabled) return;
  const [first = "", second = ""] = data.ingredients || [];
  const one = $("item-one"), two = $("item-two");
  const surface = $("surface");
  const available = data.bare ? row.counter_items : row.ingredients;
  surface.value = data.storage ? "storage" : data.stacked ? "stacked" : data.shuttle ? "shuttle" : data.refrigerated ? "fridge" : data.delivery ? "island" : data.bare ? "counter" : data.board ? "board" : first ? "bowl" : "coffee";
  $("foods").hidden = !first || data.shuttle || data.stacked || !!data.storage;
  $("storage-options").hidden = !data.storage;
  if (data.storage) {
    const routes = $("storage-route");
    const items = $("storage-items");
    routes.replaceChildren(...[...new Set(Object.values(row.storage_goals))].map(key => {
      const [verb, fixture] = key.split("_");
      const label = {
        open: "Open drawer → island",
        stow: "Island → " + fixture,
        retrieve: pretty(fixture) + " → island",
        clear: "Clear island → " + fixture,
        gather: "Two items from " + fixture,
        empty: "Open drawer → two items",
        organize: "Swap positions in " + fixture,
        rearrange: "Swap on island via " + fixture,
        bus: "Clear dining table → fridge",
        serve: "Fridge → dining table",
        reset: "Swap on dining table via fridge",
      }[verb];
      return new Option(label, key);
    }));
    routes.value = data.storage;
    items.replaceChildren(...row.storage_pairs.map(pair => new Option(pair.map(pretty).join(" + "), pair.join(","))));
    items.value = data.ingredients.join(",");
    routes.onchange = items.onchange = () => {
      const pair = items.value.split(",");
      const goal = Object.keys(row.storage_goals).find(key => row.storage_goals[key] === routes.value &&
        String(row.storage_items[key]) === items.value);
      openScene(row.id, goal, null, pair, $("seed").valueAsNumber);
    };
  }
  $("shuttle-options").hidden = !data.shuttle;
  $("stacked-options").hidden = !data.stacked;
  if (data.shuttle || data.stacked) {
    const mode = surface.value;
    const selector = $(mode + "-items");
    selector.replaceChildren(...row[mode + "_pairs"].map(([a, b]) =>
      new Option(data.stacked ? pretty(b) + " on " + a : "Counter " + a + " · Island " + b, [a, b].join(","))));
    selector.value = data.ingredients.join(",");
    selector.onchange = () => openScene(row.id, null, null, selector.value.split(","), $("seed").valueAsNumber, mode);
  }
  $("fridge-options").hidden = !data.refrigerated;
  if (data.refrigerated) {
    const fridge = $("refrigerator");
    const shelf = $("fridge-shelf");
    shelf.replaceChildren(...Object.entries(row.fridge_shelves).map(([key, goals]) => {
      if (row.meals[goals[0]]) return new Option(pretty(key) + " · " + row.meals[goals[0]].length + " deliveries", key);
      const items = [...new Set(goals.map(goal => goal.split("_")[1]))];
      return new Option(pretty(items.join(", ")), key);
    }));
    shelf.value = data.shelf;
    shelf.onchange = () => openScene(row.id, row.fridge_shelves[shelf.value][0], null, null, $("seed").valueAsNumber);
    const models = row.meals[data.tasks[0].id] ? ["column"] : row.refrigerators;
    fridge.disabled = models.length === 1;
    fridge.replaceChildren(...models.map((name, i) => {
      const side = row.refrigerator_handles[name];
      return new Option(pretty(name) + " · " + (side === "paired" ? "paired handles" : side + " handle"), i);
    }));
    fridge.onchange = () => {
      const seed = $("seed");
      const start = seed.valueAsNumber - seed.valueAsNumber % models.length;
      const next = start + fridge.selectedIndex;
      seed.value = next > 4294967295 ? next - models.length : next;
      seed.dispatchEvent(new Event("change"));
    };
  }
  surface.onchange = () => {
    const valid = surface.value === "counter" ? row.counter_items : row.ingredients;
    const keep = data.ingredients?.filter(key => valid[key]);
    const pairs = row[surface.value + "_pairs"];
    const foods = pairs
      ? pairs.find(pair => String(pair) === String(data.ingredients)) || pairs[0]
      : ["coffee", "fridge"].includes(surface.value) ? [] : keep?.length ? keep : row.food_sets[0];
    openScene(row.id, null, null, foods, $("seed").valueAsNumber, surface.value);
  };
  one.replaceChildren();
  two.replaceChildren(new Option("No second item", ""));
  for (const key of Object.keys(available)) {
    const label = { jar: "Baby food jar", tin: "Paste tin" }[key] || pretty(key);
    one.add(new Option(label, key));
    if (key !== first) two.add(new Option(label, key));
  }
  one.value = first;
  two.value = second;
  one.onchange = two.onchange = () => {
    const items = one.value ? [one.value] : [];
    if (items.length && two.value && two.value !== one.value) items.push(two.value);
    const targets = task?.moves?.map(([name]) => name) || [task?.target];
    const keep = targets.every(name => items.some(k => available[k] === name)) &&
      (task?.skill !== "swap" || items.length === 2) &&
      (task?.skill !== "stack" || (items.includes("tin") && items.includes("jar")));
    openScene(row.id, keep ? task.id : null, null, items, $("seed").valueAsNumber, surface.value);
  };
}
async function openScene(id, taskId = null, saved = null, items = null, seed = null, setup = null) {
  if (busy) return;
  const rid = ++requestId;
  const requested = new URLSearchParams(location.search).get("mode");
  showLibrary(false);
  clearTrial();
  message("Loading " + pretty(id) + "…");
  $("run").disabled = true;
  try {
    const row = catalog.find((r) => r.id === id);
    const single =
      row?.kind === "kitchen" && ["lift", "place"].includes(taskId) && !row.goals.includes(taskId);
    const diagnostics =
      !row || (taskId && !single && !row.goals.includes(taskId)) || saved?.control === "weak";
    const refrigerated = setup === "fridge" || row?.fridge_goals?.includes(taskId);
    const shelf = Object.keys(row?.fridge_shelves || {}).find(key => row.fridge_shelves[key].includes(taskId));
    const fridgePath = shelf && shelf !== "groceries" ? "/fridge/" + encodeURIComponent(shelf) : "/fridge";
    const storage = row?.storage_goals?.[taskId] || (setup === "storage" ? "stow_drawer" : null);
    const stackedItems = row?.stacked_goals?.[taskId];
    const stacked = setup === "stacked" || !!stackedItems;
    const shuttleItems = row?.shuttle_goals?.[taskId];
    const shuttle = setup === "shuttle" || !!shuttleItems;
    const islandItems = row?.island_goals?.[taskId];
    const delivery = setup === "island" || !!islandItems;
    const boardItems = row?.board_goals?.[taskId];
    const counterItems = row?.counter_goals?.[taskId];
    const board = setup === "board" || !!boardItems;
    const bare = setup === "counter" || !!counterItems;
    const ingredients = saved?.ingredients ?? items ?? row?.storage_items?.[taskId] ?? stackedItems ?? shuttleItems ?? islandItems ?? counterItems ?? boardItems ?? row?.food_sets?.find(
      pair => pair.some(k => taskId === "lift_" + k || taskId === k + "_bowl"),
    );
    const path =
      (diagnostics ? "/api/diagnostics/" : "/api/scenes/") +
      encodeURIComponent(id) + (storage ? "/storage/" + encodeURIComponent(storage) : refrigerated ? fridgePath : stacked ? "/stacked" : shuttle ? "/shuttle" : delivery ? "/island" : bare ? "/counter" : board ? "/board" : "") +
      (single ? "/single" : ingredients?.length ? "/items/" + ingredients.map(encodeURIComponent).join(",") : "");
    const startSeed = saved?.seed ?? seed;
    const data = await api(path + (Number.isInteger(startSeed) ? "/start/" + startSeed : ""));
    if (Number.isInteger(startSeed)) data.nextSeed = startSeed;
    data.path = path;
    data.diagnostics = !!diagnostics;
    // Keep bookmarked diagnostics separate from the manipulation task list.
    if (diagnostics && taskId && data.tasks.some((t) => t.id === taskId))
      data.tasks = data.tasks.filter((t) => t.id === taskId);
    if (!saved && seed === null) {
      const preferred = taskId || data.tasks.find((t) => t.kind !== "fixture" || t.operator)?.id;
      const item = trials.find((t) => matchesScene(t, data) && t.task === preferred);
      if (item) {
        try {
          saved = await api("/api/trials/" + item.id);
          saved.mode = requested;
          taskId = preferred;
        } catch {
          /* A stale recording must not prevent scene selection. */
        }
      }
    }
    if (rid !== requestId) return;
    const refocus = scene?.id === id && stage.mode === "focus" && !stage.isolated;
    const changed = scene?.id !== id || scene?.refrigerated !== data.refrigerated || scene?.shelf !== data.shelf || scene?.storage !== data.storage || scene?.stacked !== data.stacked || scene?.shuttle !== data.shuttle || scene?.delivery !== data.delivery || scene?.board !== data.board || scene?.bare !== data.bare || String(scene?.ingredients || "") !== String(data.ingredients || "");
    if (scene && changed) history.replaceState(null, "", location.search);
    scene = data;
    counter(row, data);
    $("subject-label").textContent = diagnostics ? "Diagnostic · Robot or fixture" : "Robot";
    $("scene-name").textContent = pretty(id);
    updateCount();

    task = null;
    stage.load(scene.instances);
    $("scene-title").textContent = pretty(id);
    document.title = pretty(id) + " · RoboScenario";
    $("summary").textContent =
      scene.instances.length +
      " objects · " +
      (scene.tasks.length
        ? scene.tasks.length + (scene.tasks.length === 1 ? " task" : " tasks")
        : "Layout preview");
    tasksTab.querySelector("span").textContent = scene.tasks.length;
    objectsTab.querySelector("span").textContent = scene.instances.length;
    tasksTab.disabled = !scene.tasks.length;
    $("subject").replaceChildren();
    for (const subject of new Set(scene.tasks.map((t) => t.subject))) {
      $("subject").add(
        new Option(subject === "inspector" ? "Pan & tilt inspection robot" : pretty(subject), subject),
      );
    }
    inspectObjects();
    pane(!scene.tasks.length);
    if (scene.tasks.length)
      selectTask(
        scene.tasks.find((t) => t.id === taskId) ||
          scene.tasks.find((t) => t.kind !== "fixture" || t.operator),
        saved,
        changed,
      );
    else setURL();
    if (refocus && task) stage.reset("focus");
    $("setup").scrollTop = 0;
    if (changed) attachCollection();
    else returnToScene();
    const active = $("scenes").querySelector('[aria-current="true"]');
    if (active && $("commands")?.open && !action) active.scrollIntoView({ block: "nearest" });
    message("");
  } catch (err) {
    if (rid === requestId) message(err.message, true);
  }
}
function setURL() {
  const params = new URLSearchParams({ scene: scene.id });
  if (task) params.set("task", task.id);
  if (scene.ingredients) params.set("items", scene.ingredients.join(","));
  if (!trial?.id && task?.kind === "kitchen" && !scene.diagnostics)
    params.set("seed", scene.nextSeed ?? task.seed);
  if (trial?.id) {
    params.set("trial", trial.id);
    params.set("mode", mode);
    const tick = Math.round(times[frame] * trial.hz);
    if (tick > 0) params.set("tick", tick);
  }
  history.replaceState(null, "", "/?" + params + location.hash);
}
function updateRecording() {
  const record = !action || $("record").checked;
  $("record-option").hidden = !action;
  $("recording-title").hidden = !!action;
  $("camera-info").hidden = !record || task?.kind !== "kitchen";
  $("demo-option").hidden = !record;
  $("run-text").textContent = record ? "Run trial & record" : "Run task";
}
$("record").onchange = updateRecording;

function taskHeading() {
  const title = action ? action.label + " · " + targetObject.label : pretty(scene.id);
  $("scene-title").textContent = title;
  document.title = title + " · RoboScenario";
  $("summary").textContent = action
    ? pretty(task.subject) + " · " + pretty(scene.id)
    : scene.instances.length + " objects · " + scene.tasks.length + " tasks";
}

function showTaskOptions(saved) {
  // Custom ingredient lists keep the full editor so the preview and run always match.
  const actions = catalog[0].actions;
  action = actions.find(entry => entry.targets.some(t => t.command === task.id &&
    String(t.ingredients || "") === String(scene.ingredients || "")));
  targetObject = action?.targets.find(t => t.command === task.id);
  $("simple-task").hidden = !action;
  tasksTab.querySelector("span").hidden = !!action;
  const options = $("scene-options");
  options.open = !action;
  options.querySelector("summary").hidden = !action;
  if (action) {
    $("actions").replaceChildren(...actions.map(actionButton));
    $("targets").replaceChildren(...action.targets.map(t => {
      const el = button(t.label, () => openTarget(t));
      el.setAttribute("aria-pressed", t === targetObject);
      el.dataset.object = t.key;
      return el;
    }));
    $("instruction").textContent = task.instruction;
    if (saved) $("record").checked = true;
  }
  for (const el of $("scenes").querySelectorAll("[data-action]"))
    el.setAttribute("aria-pressed", el.dataset.action === action?.action);
  if ($("commands") && !$("search").value.trim()) $("commands").open = !action;
  taskHeading();
  updateRecording();
}

function taskDetails(t) {
  const kind = t.kind;
  const detail = $("details");
  detail.replaceChildren();
  function row(a, b) {
    detail.append(node("dt", a), node("dd", b));
  }
  $("method").textContent = { mobile: "Kinematic", arm: "Contact", fixture: "Joint probe" }[kind];
  if (kind === "kitchen") {
    $("method").textContent = "Contact";
    const paired = !["lift", "place"].includes(t.id);
    const lift = t.id.startsWith("lift");
    if (t.trips || t.meal) row("Loaded trips", String((t.trips || t.meal).length));
    $("criteria").textContent = action ? action.criteria : t.bowls
      ? t.instruction + " Make four separate deliveries. Keep both bowls on the table and release the handle after closing the door."
      : t.meal
      ? t.instruction + " Make three separate deliveries. Keep the bowl on the table and leave the other groceries undisturbed. Release the handle after the door closes."
      : t.trips
      ? t.instruction + " Hold each item through the turn and let it settle upright within 20 mm of its destination. Use the robot’s left and right at each stop."
      : t.refrigerated
      ? t.instruction + " Pull the handle with both fingers. Leave the other groceries in place. Hold the item through the turn. " +
        (t.landmark === "bowl" ? "Let it settle inside the bowl without moving the bowl." : "Release it upright within 20 mm of the target.")
      : t.storage === "open_drawer"
      ? t.instruction + " Grip the handle with both fingers and pull at least 37 cm. Keep the other item in place inside the drawer. Release upright within 20 mm."
      : t.storage
      ? t.instruction + " The compartment starts open. Keep the other item still, hold through the turn and release upright within 20 mm. Use the robot’s left and right at the destination."
      : t.stacked
      ? t.instruction + " Use the robot’s left and right. Let each item settle before moving the next." +
        (t.skill === "spread" ? " Use one finger for the slide." : " Leave both items upright.")
      : t.shuttle
      ? t.instruction + " Keep the load at least 80 mm above the worktop while driving. Stop before release and land within 15 mm of the target."
      : t.delivery
      ? t.instruction + " Hold the food through the half-turn. Stop before release and land within 20 mm of the target." +
        (t.ingredients.length === 2 ? " Leave the other ingredient in place." : "")
      : t.skill
      ? t.instruction + " " + {
        slide: "Keep the item supported and use one finger.",
        carry: "Lift at least 80 mm and release upright.",
        show: "Pause for at least half a second, 150 mm or more above the counter.",
        swap: "Use the center as a temporary spot. Set each item down before the next grasp.",
        stack: "Leave the lower item in place. Release the upper item upright and supported.",
      }[t.skill] + (t.ingredients.length === 2 && !["swap", "stack"].includes(t.skill)
        ? " Leave the other item in place." : "")
      : t.moves
      ? t.instruction + " Use the robot’s left and right. Lift at least 80 mm and release within 20 mm of each target." +
        (t.moves.length === 2 ? " Let the first item settle before grasping the second." :
          t.ingredients.length === 2 ? " Leave the other ingredient in place." : "")
      : t.ingredients
      ? (lift ? t.instruction + " Raise it at least 80 mm with both fingers." :
        t.instruction + " Lift it at least 80 mm, release it and let it settle inside the bowl.") +
        (t.ingredients.length === 2 ? " Leave the other ingredient in place." : "")
      : (lift
        ? "Grasp the " +
          pretty(t.target).toLowerCase() +
          " with both fingers and keep it raised at least 80 mm."
        : t.instruction + " Lift at least 80 mm and release upright within 25 mm of the target.") +
      (paired ? " Leave the other cup in place." : "");
    row("Base", t.storage || t.shuttle || t.delivery || t.refrigerated ? "Differential drive" : "Parked");
    row("Control", "Joint efforts · 250 Hz");
  } else if (kind === "inspection") {
    $("method").textContent = "Joint positions";
    $("criteria").textContent =
      "Aim the mounted camera within 2° of the selected object center. Check visibility in the recorded image.";
    row("Duration", "1.00 s");
    row("Robot", "Pan & tilt");
  } else if (control === "follow") {
    $("method").textContent = "Camera tracking";
    $("criteria").textContent =
      "Aim within 5° of the moving link at the end. The robot controls the camera. A separate fixture test applies direct effort.";
    row("Fixture effort", t.unit === "m" ? "20 N" : "20 N·m");
    row("Duration", "0.30 s");
  } else if (task.operator && typeof control === "string") {
    $("method").textContent = "Contact";
    $("criteria").textContent =
      "Drive the hinge-mounted arm until its roller contacts the door and the door reaches 80% travel. Only the operator and fixture are simulated.";
    row("Required travel", angle(t.threshold));
    row("Duration", "1.00 s");
  } else if (kind === "mobile") {
    $("criteria").textContent = {
      dock: "Align both charging pads with the dock within " + mm(t.tolerance_m) + ".",
      wait: "Stop 10 cm from the contacts without overshooting the target.",
      hold: "Keep the robot within " + mm(t.tolerance_m) + " of its start throughout the trial.",
    }[t.goal];
    row("Travel", +t.distance_m.toFixed(3) + " m");
    row("Tolerance", mm(t.tolerance_m));
    if (t.payload.length) row("Payload", t.payload.length + " fixed items");
  } else if (kind === "fixture") {
    $("criteria").textContent =
      "Reach 80% of joint travel under direct effort. The zero-effort run must stay below the target.";
    row("Required travel", t.unit === "m" ? mm(t.threshold) : angle(t.threshold));
    row("Duration", "0.30 s");
  } else {
    $("criteria").textContent =
      t.goal === "hold"
        ? "Keep both relays and the arm still without squeezing the objects."
        : "Lift the requested relay at least 80 mm with both jaws, then release it within 15 mm of the target. Leave the other relay in place.";
    row("Controller", "Scripted joint feedback");
    row("Duration", "5.30 s");
  }
}
function chooseTask(next) {
  if (busy) return;
  const item = trials.find(
    (t) =>
      matchesScene(t) &&
      t.task === next.id &&
      (next.kind !== "kitchen" || t.seed === $("seed").valueAsNumber),
  );
  if (item) return reopen(item.id);
  ++requestId;
  selectTask(next);
}
function selectTask(next, saved = null, sceneChanging = false) {
  if (busy) return;
  clearTrial();
  task = next;
  showTaskOptions(saved);
  for (const el of $("scenes").querySelectorAll("[data-goal]"))
    el.setAttribute("aria-current", el.dataset.goal === task.id);

  setURL();
  $("subject").value = task.subject;
  $("subject-icon").replaceChildren(
    icon({ kitchen: "arm", mobile: "robot", arm: "arm", fixture: "fixture" }[task.kind]),
  );
  $("tasks").replaceChildren();
  const options = scene.tasks.filter(t => t.subject === task.subject);
  const columns = scene.bare && scene.ingredients.length === 2;
  $("tasks").classList.toggle("counter-pair", !!columns);
  if (columns) {
    // Align the two item choices for each skill in the same row.
    const skills = [...new Set(options.map(t => t.skill))];
    const order = t => 2 * skills.indexOf(t.skill) + scene.ingredients.indexOf(t.id.split("_")[1]);
    options.sort((a,b) => order(a) - order(b));
  }
  for (const t of options) {
    const el = button(
      taskName(t),
      () => chooseTask(t),
      columns ? null : t.kind === "fixture"
        ? "fixture"
        : ["arm", "kitchen"].includes(t.kind) && t.goal !== "hold"
          ? "transfer"
          : t.goal,
    );
    el.setAttribute("aria-pressed", t === task);
    el.dataset.task = t.id;
    if (scene.bare) el.setAttribute("aria-label", t.instruction);
    if (t.instruction) el.title = t.instruction;
    $("tasks").append(el);
  }
  control =
    saved?.control ??
    (task.kind === "fixture" ? (task.operator ? "push" : "follow") : task.controls[0]);
  configure(saved);
  if (task.kind === "kitchen" && !sceneChanging) selectBatchTask?.(task.id, $("seed").valueAsNumber);
  $("run").disabled = false;
  if (saved) showTrial(saved, saved.mode);
}
function choice(title, options, value, change) {
  const label = node("label", title, "choice"),
    select = node("select");
  for (const [key, text] of options) select.add(new Option(text, key));
  select.value = value;
  select.onchange = () => change(select.value);
  label.append(select);
  $("controls").append(label);
  return select;
}
let placement, target;
function configure(saved) {
  const controls = $("controls");
  controls.replaceChildren();
  taskDetails(task);
  const fixture = task.kind === "fixture",
    probe = fixture && typeof control === "number";
  const update = (value) => {
    clearTrial();
    control = value;
    configure();
  };
  if (task.operator) {
    choice(
      "Actuation",
      [
        ["push", "Door operator · powered"],
        ["off", "Door operator · motor off"],
        ["probe", "Direct effort · diagnostic"],
      ],
      probe ? "probe" : control,
      (v) => update(v === "probe" ? 20 : v),
    );
  }
  if (task.tracking) {
    choice(
      "Controller",
      [
        ["follow", "Track link · pan & tilt"],
        ["probe", "Direct effort · diagnostic"],
      ],
      probe ? "probe" : "follow",
      (v) => update(v === "probe" ? 20 : v),
    );
    if (!probe) {
      placement = saved?.mount || "front";
      choice(
        "Mount",
        [
          ["front", "Front"],
          ["side", "Side"],
          ["above", "Above"],
        ],
        placement,
        (v) => {
          clearTrial();
          placement = v;
          preview();
        },
      );
    }
  }
  if (probe) {
    const label = node("label", "Direct effort", "effort"),
      slider = node("input"),
      out = node("output");
    slider.type = "range";
    slider.min = 1;
    slider.max = 100;
    slider.value = control;
    slider.setAttribute("aria-label", "Direct effort");
    const print = () => (out.textContent = control + (task.unit === "m" ? " N" : " N·m"));
    slider.oninput = () => {
      clearTrial();
      control = Number(slider.value);
      print();
    };
    print();
    label.append(slider, out);
    controls.append(
      label,
      node(
        "p",
        "Fixture diagnostic only. Select the inspection robot for a camera task with robot actions.",
      ),
    );
  } else if (task.kind === "inspection") {
    placement = saved?.mount || "left";
    target = saved?.target || task.target;
    choice(
      "Mount",
      [
        ["left", "Front left"],
        ["right", "Front right"],
        ["rear", "Rear"],
      ],
      placement,
      (v) => {
        clearTrial();
        placement = v;
        preview();
      },
    );
    choice(
      "Look at",
      scene.instances.map((p) => [p.name, pretty(p.name)]),
      target,
      (v) => {
        clearTrial();
        target = v;
        preview();
      },
    );
    choice(
      "Controller",
      [
        ["track", "Aim at target"],
        ["hold", "Hold start"],
      ],
      control,
      (v) => {
        clearTrial();
        control = v;
      },
    );
  } else if (!fixture && task.controls.length > 1) {
    const options = node("div", null, "options");
    for (const key of task.controls) {
      const label = {
        reference: task.kind === "arm" ? "3 N grip" : "Reference",
        short: "5 cm short",
        dock: "Dock instead",
        weak: "0.05 N grip",
      }[key];
      const el = button(label, () => update(key));
      el.dataset.control = key;
      el.setAttribute("aria-pressed", control === key);
      options.append(el);
    }
    controls.append(node("h3", task.kind === "arm" ? "Closing force per jaw" : "Controller"), options);
  }
  $("mounts").replaceChildren();
  const kitchen = task.kind === "kitchen";
  document.querySelector("#instruments .settings").hidden = kitchen;
  $("kitchen-settings").hidden = !kitchen;
  $("hd").checked = saved?.settings.demo || false;
  if (kitchen) {
    $("seed").value = saved?.seed ?? scene.nextSeed ?? task.seed;
    if (scene.refrigerated) {
      const fridge = $("refrigerator");
      fridge.selectedIndex = $("seed").valueAsNumber % fridge.options.length;
    }
    preview(saved);
    recent();
    return;
  }
  const installed = probe ? [] : task.sensors;
  for (const name of [...installed, "room"]) {
    const input = node("input"),
      label = node("label");
    input.type = "checkbox";
    input.value = name;
    const selected = saved?.settings;
    input.checked =
      name === "room"
        ? (selected?.room ?? (task.kind !== "inspection" && control !== "follow"))
        : !selected || selected.sensors.includes(name);
    input.disabled = name === "room" && !installed.length;
    input.onchange = () => {
      if (!$("mounts").querySelector(":checked")) input.checked = true;
    };
    label.append(input, document.createTextNode(name === "room" ? "Room RGB-D" : pretty(name)));
    $("mounts").append(label);
  }
  $("width").value = saved?.settings.width || 160;
  $("rate").value = saved?.settings.rate || (control === "follow" ? 20 : 10);
  preview(saved);
  recent();
}
$("seed").onchange = async () => {
  if (busy || task?.kind !== "kitchen" || !$("seed").checkValidity()) return;
  const seed = $("seed").valueAsNumber;
  const selected = scene;
  const token = ++requestId;
  clearTrial();
  selected.nextSeed = seed;
  selectBatchTask?.(task.id, seed);
  try {
    const start = await api(selected.path + "/start/" + seed);
    if (scene !== selected || token !== requestId) return;
    if (selected.refrigerated) {
      const fridge = $("refrigerator");
      fridge.selectedIndex = seed % fridge.options.length;
    }
    // Keep task button references while refreshing shelf heights and pickup order.
    if (scene.storage || task.meal) {
      for (const current of scene.tasks) {
        Object.assign(current, start.tasks.find(next => next.id === current.id));
      }
    }
    scene.instances = start.instances;
    scene.start_motion = start.start_motion;
    setURL();
    inspectObjects();
    preview();
    message("");
  } catch (err) {
    if (token === requestId) message("Unable to preview this start.", true);
  }
};
function preview(saved) {
  const shelf = task.stock && stage.mode === "shelf" && !saved;
  const refocus = task.kind === "kitchen" && stage.mode === "focus" && !stage.isolated;
  let extra;
  if (task.kind === "inspection") extra = scene.mounts[placement];
  if (task.operator && typeof control === "string") extra = task.operator;
  if (control === "follow") extra = task.tracking[placement];
  stage.load(saved?.instances || (extra ? [...scene.instances, extra] : scene.instances));
  if (!saved && scene.start_motion) stage.pose(scene.start_motion, 0);
  stage.select(
    task.kind === "inspection"
      ? { ...task, station: target }
      : extra
        ? { ...task, station: extra.name }
        : task,
  );
  if (shelf) stage.reset("shelf");
  else if (refocus || action) stage.reset("focus");
}
function matchesScene(t, current = scene) {
  return (
    t.scene === current?.id &&
    String(t.ingredients || "") === String(current.ingredients || "") &&
    current.tasks.some(
      (option) => option.id === t.task && (current.diagnostics || option.controls.includes(t.control)),
    )
  );
}
function recent() {
  const box = $("recent");
  box.replaceChildren();
  const matches = trials.filter((t) => matchesScene(t));
  if (matches.length) {
    const same = matches.filter((t) => t.task === task.id);
    const list = same.length ? same : matches;
    box.append(node("h3", same.length ? "Saved trials" : "In this scene"));
    for (const t of list.slice(0, 3)) {
      const b = button(
        t.id.slice(0, 6) +
          " · " +
          (t.passed ? "Pass" : "Fail") +
          " · " +
          pretty(t.robot || "diagnostic") +
          " · " +
          String(t.control),
        () => reopen(t.id),
      );
      b.title = t.instruction;
      box.append(b);
    }
  }
}
$("subject").onchange = () => chooseTask(scene.tasks.find((t) => t.subject === $("subject").value));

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
function describeResult(data) {
  const o = data.outcome;
  if (o.travel_m !== undefined && o.turn_deg !== undefined)
    return (o.failure ? pretty(o.failure) + " · " : "") +
      (o.door_deg === undefined ? "" : "Door " + Math.round(o.door_deg) + "° · ") +
      o.travel_m.toFixed(2) + " m driven · " + Math.round(o.turn_deg) + "° turn · Peak lift " + mm(o.peak_rise_m);
  if (o.peak_rise_m !== undefined)
    return (
      (o.failure ? pretty(o.failure) + " · " : "") +
      "Peak lift " +
      mm(o.peak_rise_m) +
      (o.other_shift_m === undefined ? "" : (data.ingredients ? " · Other objects moved up to " : " · Other cup moved ") + mm(o.other_shift_m)) +
      " · Seed " +
      data.seed
    );
  if (o.method === "fixture_tracking")
    return (
      "Camera error " +
      o.angle_error_deg.toFixed(2) +
      "° · Fixture " +
      (o.fixture.passed ? "reached target" : "short of target")
    );
  if (o.angle_error_deg !== undefined) return "Aim error " + o.angle_error_deg.toFixed(2) + "°";
  if (o.method === "roller_contact")
    return angle(o.driven_q) + " · " + o.contact_ticks + " contact ticks";
  if (o.error_m !== undefined) return "Error " + mm(o.error_m) + " · Travel " + mm(o.peak_travel_m);
  if (o.driven_q !== undefined) {
    const unit = o.task.unit === "m" ? mm : angle;
    return "Reached " + unit(o.driven_q) + " · Required " + unit(o.task.goal);
  }
  if (o.max_shift_m !== undefined) return "Maximum shift " + mm(o.max_shift_m);
  return (
    (o.failure ? pretty(o.failure) + " · " : "") +
    "Lift " +
    mm(o.lift_m) +
    " · Error " +
    mm(o.target_error_m)
  );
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
  $("summary").textContent = "Simulation · " + pretty(task.subject) + " · Unsaved";
  $("seek").max = times.length - 1;
  for (const id of ["play", "seek", "rewind", "speed"]) $(id).disabled = false;
  message("");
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
    pretty(data.robot || "Fixture diagnostic") + " · Saved trial " + data.id.slice(0, 8);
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
  if (scene && task) {
    taskHeading();
    setURL();
  }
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
function setBusy(value) {
  busy = value;
  for (const el of document.querySelectorAll(
    "#setup,#subject,#run,#history,#search,#scenes,.tabs,#render-hd",
  ))
    el.inert = value;
  $("run").disabled = value;
  $("run").setAttribute("aria-busy", value);
  if (value) $("run-text").textContent = action && !$("record").checked ? "Running…" : "Recording…";
  else updateRecording();
}
async function submit(hdOnly) {
  if (!task || busy) return;
  const record = { demo: $("hd").checked };
  if (task.kind === "kitchen") {
    if (!hdOnly && !$("seed").reportValidity()) return;
    record.seed = $("seed").valueAsNumber;
    if (scene.ingredients) record.ingredients = scene.ingredients;
  } else {
    Object.assign(record, { width: +$("width").value, rate: +$("rate").value });
    if (task.kind === "inspection") Object.assign(record, { mount: placement, target });
    if (control === "follow") record.mount = placement;
    const selected = Array.from($("mounts").querySelectorAll(":checked"), (e) => e.value);
    record.room = selected.includes("room");
    record.sensors = selected.filter((k) => k !== "room");
  }
  const old = hdOnly ? times[frame] : 0;
  ++requestId;
  if (hdOnly) pause();
  else clearTrial();
  setBusy(true);
  const simulate = !hdOnly && action && !$("record").checked;
  message(simulate ? "Simulating contact and motion…" : hdOnly ? "Rendering from saved motion…" : "Running simulation and recording sensors…");
  try {
    if (simulate) {
      const data = await api("/api/tasks/run", {
        action: action.action, object: targetObject.key, seed: record.seed,
      });
      showPreview(data);
      return;
    }
    const data = hdOnly
      ? await api("/api/trials/render", { id: trial.id })
      : await api("/api/trials", { scene: scene.id, task: task.id, control, record });
    if (hdOnly) {
      trial = data;
      $("render-hd").hidden = true;
      document
        .querySelectorAll("[data-view]")
        .forEach((b) => (b.disabled = b.dataset.view === "vla" && !data.vla));
      setMode("compare", old);
    } else showTrial(data, record.demo ? "compare" : "policy");
    await refreshTrials();
    recent();
  } catch (err) {
    message(err.message, true);
  } finally {
    setBusy(false);
  }
}
$("run").onclick = () => submit(false);
$("render-hd").onclick = () => submit(true);
async function refreshTrials() {
  trials = await api("/api/trials");
  updateCount();
}
function updateCount() {
  const count = trials.filter((t) => matchesScene(t)).length;
  $("count").textContent = count;
  $("count").hidden = !count;
}
async function reopen(id) {
  if (busy) return;
  pause();
  message("Loading saved trial…");
  const token = ++requestId;
  $("run").disabled = true;
  try {
    const params = new URLSearchParams(location.search);
    const data = await api("/api/trials/" + id);
    data.mode = params.get("mode");
    if (id === params.get("trial")) data.tick = Number(params.get("tick")) || 0;
    if (token === requestId) await openScene(data.scene, data.task, data);
  } catch (err) {
    if (token === requestId) {
      $("run").disabled = !task;
      message(err.message, true);
    }
  }
}
function historyList() {
  const entries = $("entries");
  entries.replaceChildren();
  const query = $("history-search").value.toLowerCase().replaceAll("_", " ");
  const scope = $("history-scope").value;
  if (scope === "sensors") {
    for (const recording of standalone) {
      const { name, trials } = recording;
      if (
        ![name, ...trials.flatMap((t) => [t.robot, t.instruction])]
          .join(" ")
          .toLowerCase()
          .replaceAll("_", " ")
          .includes(query)
      )
        continue;
      const row = node("div", null, "run-entry");
      const link = node("a", name);
      link.href = "/sensors#" + encodeURIComponent(name) + "/0";
      link.append(
        node(
          "small",
          pretty(trials[0].robot) +
            " · " +
            trials.length +
            (trials.length === 1 ? " trial" : " trials"),
        ),
      );
      row.append(link);
      entries.append(row);
    }
    if (!entries.children.length) entries.append(node("p", "No matching recordings."));
    return;
  }
  for (const data of trials) {
    if (scope === "scene" && !matchesScene(data)) continue;
    if (
      ![data.scene, data.task, data.robot, data.instruction]
        .join(" ")
        .toLowerCase()
        .replaceAll("_", " ")
        .includes(query)
    )
      continue;
    const row = node("div", null, "run-entry");
    const open = button("", () => {
      $("trials").close();
      reopen(data.id);
    });
    const text = node("span", pretty(data.scene) + " · " + data.instruction);
    text.append(
      node(
        "small",
        new Date(data.created).toLocaleString() +
          " · " +
          pretty(data.robot || "fixture probe") +
          " · " +
          data.control,
      ),
    );
    open.append(
      node("span", data.passed ? "Pass" : "Fail", data.passed ? "verdict" : "verdict fail"),
      text,
    );
    row.append(open);
    entries.append(row);
  }
  if (!entries.children.length) entries.append(node("p", "No matching trials."));
}
let standalone = [];
$("history-scope").onchange = async () => {
  if ($("history-scope").value === "sensors") {
    $("entries").replaceChildren(node("p", "Loading recordings…"));
    try {
      const items = await api("/api/sensors");
      standalone = items.filter((r) => !/^episodes\/[a-f0-9]{32}$/.test(r.name));
    } catch {
      if ($("history-scope").value === "sensors")
        $("entries").replaceChildren(node("p", "Could not load sensor recordings."));
      return;
    }
  }
  historyList();
};
$("history-search").oninput = historyList;
$("history").onclick = async () => {
  pause();
  await refreshTrials();
  $("history-scope").options[0].text = scene ? pretty(scene.id) : "Current scene";
  $("history-scope").value = "scene";
  $("history-search").value = "";
  historyList();
  $("trials").showModal();
};
$("close-history").onclick = () => $("trials").close();
async function start() {
  try {
    [catalog] = await Promise.all([api("/api/scenes"), refreshTrials()]);
    $("scene-count").textContent = catalog[0].tasks;
    renderLibrary();
    const params = new URLSearchParams(location.search),
      id = params.get("scene");
    if (id && !catalog.some((entry) => entry.id === id)) {
      history.replaceState(null, "", location.pathname);
      return openScene(catalog[0].id);
    }
    if (/^[0-9a-f]{32}$/.test(params.get("trial")) && trials.some(t => t.id === params.get("trial")))
      return reopen(params.get("trial"));
    if (!params.has("task") && !params.has("items") && !monitorLink()) {
      const seed = params.get("seed");
      if (/^[0-9]{1,10}$/.test(seed) && Number(seed) < 2 ** 32) $("seed").value = seed;
      return openTarget(catalog[0].actions[0].targets[0]);
    }
    let selected = catalog.find((r) => r.id === id);
    // Bookmarks from the standalone monitor may have only a batch ID.
    if (!id && monitorLink()) {
      const batches = await api("/api/batches").catch(() => []);
      const batch = batches.find((b) => b.id === location.hash.split("/")[1]) || batches[0];
      selected = catalog.find((r) => r.id === batch?.rooms[0]) || catalog.find((r) => r.collection);
    }
    const rawSeed = params.get("seed");
    const seed = selected?.kind === "kitchen" && selected.goals.includes(params.get("task")) &&
      /^[0-9]{1,10}$/.test(rawSeed) && Number(rawSeed) < 2 ** 32 ? Number(rawSeed) : null;
    await openScene(id || selected?.id || catalog[0].id, params.get("task"), null, params.get("items")?.split(","), seed);
  } catch (err) {
    $("status").className = "local lost";
    message(err.message, true);
  }
}

const page = $("scene-page"),
  panel = $("batch-panel"),
  monitor = panel.attachShadow({ mode: "open" }),
  jump = $("batch-jump");
let controller, selectedBatch;
const monitorLink = () => /^#monitor(\/|$)/.test(location.hash);

function returnToScene() {
  page.scrollTop = 0;
  if (monitorLink()) history.replaceState(null, "", location.search);
  updateJump();
}
function scrollToCameras() {
  pause();
  page.scrollTop = $("scene-controls").offsetHeight;
  updateJump();
}
$("scene-name").onclick = returnToScene;
jump.onclick = () => {
  if (jump.classList.contains("up")) returnToScene();
  else {
    history.replaceState(
      null,
      "",
      location.search + "#monitor" + (selectedBatch ? "/" + selectedBatch : ""),
    );
    scrollToCameras();
  }
};
$("recording-preview").onclick = () => jump.click();
function updateJump() {
  if (jump.hidden) return;
  const below = page.scrollTop > 0 && page.scrollTop >= $("scene-controls").offsetHeight - 40;
  jump.classList.toggle("up", below);
  $("batch-label").textContent = below ? "Scene controls" : "Batch cameras";
}
page.addEventListener("scroll", updateJump, { passive: true });

function collectionProgress(summary, recording, poster) {
  $("batch-summary").textContent = summary;
  const wasHidden = $("recording-preview").hidden;
  $("recording-preview").hidden = !recording;
  if (!recording) return;
  if (wasHidden && jump.classList.contains("up")) scrollToCameras();
  $("preview-title").textContent = "Batch recording · " + pretty(recording.task.replace("_board_", " → "));
  $("preview-info").textContent =
    pretty(recording.robot) +
    " · Seed " +
    recording.seed +
    " · " +
    (recording.pairs / 10).toFixed(1) +
    " s";
  const strip = $("camera-strip");
  if (strip.dataset.poster === poster) return;
  strip.dataset.poster = poster;
  strip.replaceChildren();
  // The four thumbnails share one still. Video streaming starts only when the player is visible.
  if (poster)
    for (const corner of ["left top", "right top", "left bottom", "right bottom"]) {
      const tile = node("i");
      tile.style.backgroundImage = 'url("' + poster + '")';
      tile.style.backgroundPosition = corner;
      strip.append(tile);
    }
}
async function attachCollection() {
  controller?.abort();
  selectBatchTask = null;
  monitor.replaceChildren();
  selectedBatch = monitorLink() ? location.hash.split("/")[1] : undefined;
  collectionProgress("");
  const room = scene.id;
  const collection = catalog.find((r) => r.id === room)?.collection;
  jump.hidden = panel.hidden = !collection;
  if (!collection || !monitorLink()) returnToScene();
  else scrollToCameras();
  if (!collection) return;
  controller = new AbortController();
  const { signal } = controller;
  monitor.textContent = "Loading camera recordings…";
  try {
    const [module, response] = await Promise.all([
      import("./monitor.js"),
      fetch("/monitor.html", { signal }),
    ]);
    if (!response.ok) throw Error();
    const template = await response.text();
    if (signal.aborted) return;
    monitor.innerHTML = template;
    monitor.getElementById("room").textContent = pretty(room);
    selectBatchTask = module.watch(
      monitor,
      signal,
      room,
      selectedBatch,
      attachCollection,
      collectionProgress,
      task?.id,
      $("seed").valueAsNumber,
      scene,
    );
  } catch {
    if (!signal.aborted) monitor.textContent = "Camera recordings unavailable. Reload to retry.";
  }
}
window.addEventListener("hashchange", () => {
  if (scene) attachCollection();
});
stage = new Stage();
start();
