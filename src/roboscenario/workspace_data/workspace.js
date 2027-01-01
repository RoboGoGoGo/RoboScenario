import { bindReplay, displayFrame } from "./sensors.js";
import { Stage } from "./stage.js";

const $ = (id) => document.getElementById(id);
const svgPaths = {
  back: "M20 12H4m7-7-7 7 7 7",
  search: "M17 10a7 7 0 1 1-14 0 7 7 0 0 1 14 0zm-2 5 6 6",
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
// Older viewer processes serve the same JS with the original trial summaries.
function taskLabel(row) {
  return row.task_label || ({
    open: "Open a drawer",
    close: "Close a drawer",
    lift: "Lift and hold an object",
    put: "Pick up and place an object",
    uncover_pot: "Lift the lid off the pot",
    place_lid: "Lift the lid and set it on a trivet",
    place_lid_on_counter: "Lift the lid and set it on an empty counter spot",
    close_oven_wide: "Close a wide-open oven door",
    close_dishwasher_wide: "Close a wide-open dishwasher door",
  })[row.task] || pretty(row.task);
}
const degrees = n => (n * 180 / Math.PI).toFixed(1) + "°";
const mm = n => (Math.round(n * 10000) / 10).toFixed(1) + " mm";
const actionMode = row => row.action_mode ?? (row.base_travel_m ? "arm_and_base" : "arm_only");
const actionLabel = row => actionMode(row) === "arm_and_base" ? "Arm + base" : "Arm only";
const actionDetail = row => actionLabel(row) + (row.torso_locked ? " · Torso fixed" : "");
let stage, trial, recordings = [];
let times = [], cursor = 0, frame = 0, mode = "policy", speed = 1;
let generation = 0, playback = 0, animation = 0, playing = false;

async function api(url) {
  const response = await fetch(url);
  if (!response.ok) throw Error("Recording unavailable. Choose another saved recording.");
  return response.json();
}
function message(text, error = false) {
  $("message").className = error ? "error" : "";
  $("message").textContent = text;
  $("message").hidden = !text;
}
function replayURL(row, view, tick) {
  const params = new URLSearchParams({seed: row.seed, trial: row.id, mode: view, tick});
  for (const [key, value] of filters) params.set(key, value);
  if (activeRoutine) params.set("routine", activeRoutine);
  return "/?" + params;
}
function setURL() {
  if (trial) history.replaceState(null, "", replayURL(trial, mode, Math.round(times[frame] * trial.hz)));
}

function describeResult(data) {
  const o = data.outcome;
  if (o.route) {
    if (o.failure) return pretty(o.failure);
    const result = data.task === "prepare_breakfast" ?
      "Bottle retrieved, cup filled and breakfast served" :
      "Mugs cleared and the same plate rinsed, washed and dried";
    return result + " · " + data.task_steps.length + " steps in one recording";
  }
  if (o.controls) {
    if (o.failure) return pretty(o.failure);
    if (o.loaded_payload) {
      const result = o.appliance === "microwave" ? "Breakfast served" :
        o.effects?.cycle_s ? "Wash, rinse and dry complete" : "Quick wash started";
      return result + " · Placement error " + mm(o.placement_error_m);
    }
    if (o.served_cup) return "Espresso served · Placement error " + mm(o.placement_error_m);
    return taskLabel(data) + " · " + (data.vla ? "Ready for VLA export" : "Check camera coverage");
  }
  const placement = {
    position_espresso_cup: "Cup beneath espresso outlets",
    retrieve_espresso: "Espresso on counter",
    organize_refrigerator: "Bottle aligned on refrigerator shelf",
  }[data.task];
  if (placement) {
    const error = Number.isFinite(o.placement_error_m) ? " · Placement error " + mm(o.placement_error_m) : "";
    return (o.failure ? pretty(o.failure) : placement) + error;
  }
  if (o.workpieces) {
    if (o.failure) return pretty(o.failure);
    const result = {
      unstack_plates: "Top plate on counter", separate_bowls: "Ramekin out of bowl",
      rest_spoon: "Spoon on rest · Cup undisturbed", sort_produce: "Tomato on blue · Lime on white",
      serve_coffee: "Both cups on coasters",
      stack_plates: "Plates stacked", nest_bowls: "Small bowl nested",
      select_apple: "Apple held up · Other fruit undisturbed",
      select_tomato: "Tomato held up · Both other tomatoes undisturbed",
      basket_tomatoes: "Three tomatoes in bowl", set_place: "Place set at counter",
    }[data.task] || o.result_label;
    return result + (o.errors_m.length ? " · Placement error " + o.errors_m.map(mm).join(", ") : "");
  }
  if (data.task === "clear_two_mugs") {
    return o.failure ? pretty(o.failure) : "Both mugs in sink · Placement errors " +
      o.placement_errors_m.map(value => mm(value)).join(" and ");
  }
  if (data.task === "place_lid_on_counter") {
    if (o.failure) return pretty(o.failure) + " · Not eligible for VLA export";
    return "Lid placed on the " + data.placement_side + " counter · Lift " + mm(o.peak_rise_m) +
      " · Planned clearance " + mm(o.counter_clearance_m);
  }
  if (["place_lid", "uncover_to_trivet"].includes(data.task)) {
    if (o.failure) return pretty(o.failure) + " · Not eligible for VLA export";
    return "Lid placed on the " + data.placement_side + " · Lift " + mm(o.peak_rise_m) +
      " · " + mm(o.placement_error_m) + " from trivet center";
  }
  if (Number.isFinite(o.lid_clearance_m)) {
    return (o.failure ? pretty(o.failure) : "Lid held clear") +
      " · Lift " + mm(o.final_delta_m[2]) +
      " · Rim clearance " + mm(o.lid_clearance_m) +
      (!data.vla ? " · Not eligible for VLA export" : "");
  }
  if (typeof o.goal_met === "boolean") {
    return (o.failure ? pretty(o.failure) : taskLabel(data) + " · Goal reached") +
      " · Travel " + mm(Math.hypot(...o.final_delta_m)) +
      (!data.vla ? " · Not eligible for VLA export" : "");
  }
  if (["load_dishwasher", "unload_dishwasher"].includes(data.task)) {
    const result = data.task === "load_dishwasher" ? "Plate loaded" : "Plate on drying stand";
    return (o.failure ? pretty(o.failure) : result + " · Dishwasher closed") +
      " · Peak opening " + degrees(o.peak_angle_rad) + " · Rack travel " + mm(o.rack_opening_m) +
      " · Placement error " + mm(o.placement_error_m);
  }
  if (["remove_oven_pan", "load_oven"].includes(data.task)) {
    const location = data.task === "load_oven" ? "Pan on oven rack" : "Pan on counter";
    return (o.failure ? pretty(o.failure) : location + " · Oven closed") +
      " · Peak opening " + degrees(o.peak_angle_rad) + " · Placement error " + mm(o.placement_error_m);
  }
  if (["unload_microwave", "retrieve_cup"].includes(data.task)) {
    const result = data.task === "retrieve_cup" ? "Cup on counter · Cabinet closed" : "Ramekin on counter · Microwave closed";
    return (o.failure ? pretty(o.failure) : result) +
      " · Peak opening " + degrees(o.peak_angle_rad) + " · Placement error " + mm(o.placement_error_m);
  }
  if (data.task === "load_microwave") {
    return (o.failure ? pretty(o.failure) : "Ramekin placed · Microwave closed") +
      " · Peak opening " + degrees(o.peak_angle_rad) + " · Placement error " + mm(o.placement_error_m);
  }
  if (data.task === "store_cup") {
    return (o.failure ? pretty(o.failure) : "Cup stored · Cabinet closed") +
      " · Peak opening " + degrees(o.peak_angle_rad) + " · Placement error " + mm(o.placement_error_m);
  }
  if (data.task === "retrieve_peeler") {
    return (o.failure ? pretty(o.failure) : "Peeler placed on counter") +
      " · Drawer opening " + mm(o.opening_m) + " · Placement error " + mm(o.placement_error_m);
  }
  if (["stock_freezer", "retrieve_frozen_food"].includes(data.task)) {
    const result = data.task === "stock_freezer" ? "Container on freezer shelf" : "Sorbet on counter";
    return (o.failure ? pretty(o.failure) : result + " · Freezer closed") +
      " · Peak opening " + degrees(o.peak_angle_rad) + " · Placement error " + mm(o.placement_error_m);
  }
  if (data.task === "stock_refrigerator" || data.task === "retrieve_bottle") {
    const verb = data.task === "retrieve_bottle" ? "retrieved" : "stored";
    return (o.failure ? pretty(o.failure) : "Bottle " + verb + " · Door closed") +
      " · Peak opening " + degrees(o.peak_angle_rad) + " · Placement error " + mm(o.placement_error_m) +
      (!data.vla ? " · Not eligible for VLA export" : "");
  }
  if (Number.isFinite(o.door_angle_rad)) {
    const [verb, fixture] = data.task.split("_");
    const result = pretty(fixture) + (verb === "open" ? " opened" : " closed");
    return (o.failure ? pretty(o.failure) : result) +
      " · Final angle " + degrees(o.door_angle_rad) +
      (o.events.release != null ? (o.events.push != null ? " · Edge released" : " · Handle released") : "") +
      (!data.vla ? " · Not eligible for VLA export" : "");
  }
  if (Number.isFinite(o.drawer_travel_m)) {
    const rack = data.task.startsWith("extend_") || data.task.startsWith("retract_");
    const fixture = rack
      ? pretty(data.task.slice(data.task.indexOf("_") + 1)) : "Drawer";
    return (o.failure ? pretty(o.failure) + " · " : "") +
      (data.task === "close" || data.task.startsWith("retract_")
        ? (o.passed ? fixture + (rack ? " retracted · " : " closed · ") : "") + "Final gap " + mm(o.drawer_travel_m)
        : fixture + (rack ? " extended " : " opened ") + mm(o.drawer_travel_m)) +
      (o.events.release != null ? (rack ? " · Edge released" : " · Handle released") : "") +
      (!data.vla ? " · Not eligible for VLA export" : "");
  }
  return (o.failure ? pretty(o.failure) + " · " : "") + "Peak lift " + mm(o.peak_rise_m) +
    (Number.isFinite(o.placement_error_m) ? " · Placement error " + mm(o.placement_error_m) :
      " · Final height gain " + mm(o.final_delta_m[2])) +
    (!data.vla ? " · Not eligible for VLA export" : "");
}
function download(data) {
  // The player samples poses at image times. A trace download always
  // includes every native pose and action from the recording.
  const fullTrace = data.route || data.effects;
  const href = fullTrace ? "/api/trials/" + data.id :
    URL.createObjectURL(new Blob([JSON.stringify(data)], { type: "application/json" }));
  const a = node("a");
  a.href = href;
  a.download = data.scene + "-" + data.task + "-" + data.control + ".json";
  a.click();
  if (!fullTrace) setTimeout(() => URL.revokeObjectURL(href), 2000);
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

function policyCameras(row) {
  return row.channels.filter(key => key.endsWith("_rgb")).map(key => key.slice(0, -4)).join(" + ");
}

function showVersions(data) {
  $("robot-action").textContent = "Robot action · " + actionDetail(data) +
    (data.route ? " · " + data.base_travel_m.toFixed(2) + " m driven" :
      data.base_excursion_m ? " · Base range " + mm(data.base_excursion_m) :
      data.base_travel_m ? " · Base travel " + mm(data.base_travel_m) : "");
  $("policy-pair").textContent = "Policy cameras · " + pretty(policyCameras(data));
  const versions = $("versions");
  versions.hidden = !data.runtime;
  const eligible = data.vla && data.robot === "mobile_panda" && data.method === "joint_effort" && /^[0-9a-f]{32}$/.test(data.id);
  function setCommand(id, label, text) {
    const command = $(id);
    command.hidden = !eligible;
    const code = command.querySelector("code");
    code.textContent = eligible ? text : "";
    const copy = command.querySelector("button");
    copy.textContent = label;
    copy.onclick = async () => {
      try {
        await navigator.clipboard.writeText(code.textContent);
        copy.textContent = "Command copied";
      } catch {
        getSelection().selectAllChildren(code);
        copy.textContent = "Select and copy the command below";
      }
    };
  }
  setCommand("replay-command", "Copy replay command", "make roboscenario/replay ARGS=" + data.id);
  setCommand("repeat-command", "Copy command for a new recording", 'make roboscenario/vla ARGS="--repeat-trial ' + data.id + '"');
  const list = versions.querySelector("dl");
  list.replaceChildren();
  for (const name of ["RoboScenario", "RoboPhysics", "RoboGraphics", "RoboAssets"]) {
    const entry = data.runtime?.[name.toLowerCase()];
    if (!entry) continue;
    const hash = entry.commit ? " · " + entry.commit.slice(0, 8) : "";
    const value = node("dd", entry.version + hash + (entry.dirty ? " (edited)" : ""));
    value.title = entry.commit || "";
    list.append(node("dt", name), value);
  }
}

function refrigeratorName(row) {
  if (!["stock_refrigerator", "retrieve_bottle"].includes(row.task)) return "";
  return {
    "refrigerator_retro.door": "Retro refrigerator",
    "refrigerator_top_freezer.door": "Top-freezer refrigerator",
    "refrigerator_bottom_freezer.door": "Bottom-freezer refrigerator",
  }[row.item] || "";
}

function fruitDetails(row) {
  const ingredients = row.design?.ingredients;
  if (!ingredients) return "";
  if (row.task === "sort_produce" || row.task === "basket_tomatoes") {
    return Object.values(ingredients).map(f => f.label + " " + f.grip_width_mm + " mm").join(" · ");
  }
  const selected = ingredients[row.item];
  if (!selected) return "";
  const [width, , height] = selected.size_mm;
  return selected.label + " · Ø " + width + " × " + height + " mm · " + selected.mass_g + " g (est.)";
}

function creditLabel(model) {
  return model ? ["Extended", model.collection, model.creator, model.license].join(" · ") : "";
}

function showModelCredit(model) {
  const panel = $("model-credit");
  panel.replaceChildren();
  panel.hidden = !model;
  if (!model) return;
  const studio = new URL("/", location.origin);
  studio.port = "3019";
  studio.search = new URLSearchParams({source: "robocasa", id: model.id});
  const links = node("nav");
  for (const [label, url] of [["Open in RoboAssets", studio.href], ["Source", model.source], ["License", model.license_url]]) {
    if (typeof url !== "string" || (url !== studio.href && !url.startsWith("https://"))) continue;
    const link = node("a", label + " ↗");
    link.href = url;
    link.target = "_blank";
    link.rel = "noreferrer";
    links.append(link);
  }
  panel.append(node("summary", creditLabel(model)), node("p", "Extended model · " + model.title),
    node("code", model.id), node("p", model.contact_model), node("p", model.note), links);
}

function stockDetails(row) {
  const stock = Object.entries(row.design?.recipe?.swaps || {});
  if (!stock.length) return "";
  const labels = stock.slice(0, 3).map(([slot, model]) =>
    row.placed_produce?.[slot]?.label || row.placed_swaps?.[slot]?.scan?.name || pretty(model.replace(/^pbr_/, ""))
  );
  if (stock.length > 3) labels.push("+" + (stock.length - 3));
  return "Kitchen stock · " + labels.join(", ");
}

function counterDetails(row, showModel = true) {
  const finishes = pretty(row.design.fronts) + " cabinets · " + pretty(row.design.counter) + " counter";
  const fridge = refrigeratorName(row);
  if (!fridge || !row.pickup_position_m || !row.destination_position_m) return finishes;
  const [x, y] = row.pickup_position_m;
  const [u, v] = row.destination_position_m;
  const distance = Math.round(100 * Math.hypot(x - u, y - v)) + (row.task === "retrieve_bottle" ? " cm from shelf to counter" : " cm from pickup to shelf");
  return showModel ? fridge + " · " + distance : distance + " · " + pretty(row.design.fronts) + " cabinets";
}

function kitchenURL(recipe) {
  const url = new URL("/kitchens/", location.origin);
  url.port = "3019";
  for (const key of ["seed", "template", "size", "stock", "placement", "household", "density", "robot"]) {
    if (recipe[key] != null) url.searchParams.set(key, recipe[key]);
  }
  for (const [prefix, values] of [["", recipe.finishes], ["swap.", recipe.swaps], ["pick.", recipe.produce]]) {
    for (const [key, value] of Object.entries(values || {})) url.searchParams.set(prefix + key, value);
  }
  return url;
}

function showRecipe(data, section) {
  const recipe = data.design?.recipe;
  section.querySelector("nav").hidden = !recipe;
  const summary = section.querySelector("summary");
  summary.textContent = "Saved kitchen";
  if (!recipe) return;
  const saved = data.runtime?.roboassets?.commit;
  const {status, assets_revision: current, recipe_fields = [], design_fields = []} = data.kitchen_status || {};
  const labels = {
    current: "Current setup", different_assets: "Different assets", unversioned: "Version unknown",
    changed_setup: "Different setup", unavailable: "Comparison unavailable"
  };
  if (labels[status]) summary.textContent += " · " + labels[status];
  const description = [saved ? "Recorded with RoboAssets " + saved.slice(0, 8) + "." : "No asset revision was recorded."];
  const next = current || latestAssets;
  if (next && next !== saved) description.push("New tasks use " + next.slice(0, 8) + ".");
  if (next && status === "unavailable") description.push("Run make roboscenario/run again to refresh the comparison.");
  if (status === "changed_setup") {
    const changes = [...new Set([...recipe_fields, ...design_fields.filter(k => k !== "recipe")])];
    const fields = changes.map(k => k === "ingredients" ? "task ingredients" : k.replaceAll("_", " "));
    description.push(fields.length ? "The settings differ for " + new Intl.ListFormat("en").format(fields) + "." :
      "The same task and seed now select a different kitchen.");
  }
  if (status === "different_assets") description.push("The recipe still matches.");
  $("kitchen-status").textContent = description.join(" ");
  $("kitchen-json").download = "kitchen-" + recipe.seed + ".json";
  $("kitchen-json").href = "data:application/json;charset=utf-8," + encodeURIComponent(JSON.stringify(recipe, null, 2) + "\n");
  $("kitchen-url").href = kitchenURL(recipe);
}

function showObjects(data) {
  const section = $("objects");
  const stock = data.placed_swaps || {};
  const produce = data.placed_produce || {};
  // A stock swap may itself have a pinned specimen. Show the actual object once.
  const slots = Object.keys({ ...stock, ...produce });
  section.open = false;
  section.hidden = !slots.length && !data.design?.recipe;
  if (section.hidden) return;
  showRecipe(data, section);
  $("kitchen-items").hidden = !slots.length;
  $("kitchen-items").textContent = "Produce and swaps (" + slots.length + ")";
  const list = section.querySelector("dl");
  list.replaceChildren();
  const task = slot => produce[slot]?.role === "task";
  for (const slot of slots.sort((a, b) => task(b) - task(a))) {
    const fruit = produce[slot];
    const object = fruit || stock[slot];
    const label = fruit ? fruit.label + (fruit.label.toLowerCase().includes(fruit.food) ? "" : " " + fruit.food)
      : object.scan?.name || pretty(object.model.replace(/^pbr_/, ""));
    const entry = node("dt", label);
    entry.append(node("span", task(slot) ? "Task" : "Kitchen"));
    const info = node("dd");
    const size = object.size_mm.join(" × ") + " mm";
    const location = stock[slot]?.support?.map(pretty).join(" · ");
    const form = fruit ? [pretty(fruit.color), pretty(fruit.shape)] : object.materials.map(pretty);
    info.append(node("div", [size, object.mass_g + " g (est.)"].join(" · ")),
      node("div", form.join(" · ")), node("code", slot + " → " + (fruit?.key || object.model)));
    if (location) info.append(node("div", location));
    const recipe = data.design?.recipe;
    if (recipe && !task(slot) && (recipe.swaps?.[slot] || recipe.produce?.[slot])) {
      const url = kitchenURL(recipe);
      url.searchParams.set("focus", slot);
      const link = node("a", "Find in Studio ↗");
      link.href = url.href;
      link.target = "_blank";
      link.rel = "noreferrer";
      info.append(link);
    }
    if (object.scan) {
      const scan = object.scan;
      const source = node("div", "3D scan · © 2020 " + scan.credit);
      for (const [title, url] of [["Source", scan.source], [scan.license, scan.license_url]]) {
        if (typeof url !== "string" || !url.startsWith("https://")) continue;
        const link = node("a", title);
        link.href = url;
        link.target = "_blank";
        link.rel = "noreferrer";
        source.append(" · ", link);
      }
      info.append(source, node("div", "Reoriented mesh · compressed textures · box contact"));
    }
    list.append(entry, info);
  }
}

function showTrial(data, requested, tick) {
  showObjects(data);
  showVersions(data);
  trial = data;
  trial.stride ??= 1;
  $("scene-title").textContent = pretty(data.scene);
  const size = data.design.recipe?.size;
  if (size) $("scene-title").textContent += " · " + pretty(size);
  $("summary").textContent = pretty(data.robot) + " · Seed " + data.seed;
  const caption = data.activity_caption;
  $("instruction").textContent = caption?.instruction || data.instruction;
  $("task-steps").classList.toggle("route", Boolean(data.route));
  $("task-steps").scrollTop = 0;
  $("task-steps").replaceChildren(...(caption?.steps || data.task_steps || []).map((step, index) => {
    const previous = index ? data.step_ticks?.[index - 1] : -1;
    if (!data.step_ticks || previous == null || data.task_steps.length < 2) return node("li", step);
    const line = node("li");
    const jump = node("button", step);
    jump.type = "button";
    jump.title = "Go to step " + (index + 1);
    jump.onclick = () => {
      const start = times.findIndex(time => Math.round(time * data.hz) > previous);
      if (start < 0) return;
      pause();
      seek(start);
    };
    line.append(jump);
    return line;
  }));
  $("recipe").textContent = [fruitDetails(data), counterDetails(data), stockDetails(data)].filter(Boolean).join(" · ");
  showModelCredit(data.design.extended_model);
  const effects = $("effects");
  effects.hidden = !data.effects;
  if (data.effects) {
    const e = data.effects;
    const measurements = [
      e.dispensed_ml != null && e.dispensed_ml.toFixed(1) + " mL dispensed",
      e.final_flow_ml_s != null && (e.final_flow_ml_s < .001 ? "Flow off" : e.final_flow_ml_s.toFixed(1) + " mL/s final flow"),
      e.spout_angle_rad != null && degrees(e.spout_angle_rad) + " faucet swivel",
      e.espresso_ml != null && e.espresso_ml.toFixed(1) + " mL espresso",
      e.setpoint_c != null && e.setpoint_c.toFixed(1) + " °C target",
      e.timer_s != null && e.timer_s.toFixed(1) + " s timer",
      e.heating_s != null && e.heating_s + " s heating completed",
      e.temperature_c != null && e.temperature_c.toFixed(2) + " °C inside",
      e.program && e.program + " cycle",
      e.spray_angle_rad != null && degrees(e.spray_angle_rad) + " spray rotation",
      e.cycle_s != null && e.cycle_s + " s accelerated program",
      e.washed != null && Math.round(100 * e.washed) + "% wash exposure",
      e.rinsed != null && Math.round(100 * e.rinsed) + "% rinse exposure",
      e.wet != null && Math.round(100 * e.wet) + "% residual wetness",
      e.final_current_a != null && e.final_current_a.toFixed(2) + " A at finish",
      e.current_a != null && e.current_a.toFixed(2) + " A at startup"
    ];
    effects.textContent = "Recorded result · " + measurements.filter(Boolean).join(" · ");
  }
  if (data.handle_position_m) {
    const [x, y, z] = data.handle_position_m;
    const target = data.controls && !data.outcome.loaded_payload ? pretty(data.controls[0].split(".").pop()) : data.task === "retrieve_peeler" ? "Drawer pull" : data.payload ? "Door handle" : pretty(data.object);
    $("recipe").textContent += " · " + target + " at (" + x.toFixed(2) + ", " + y.toFixed(2) +
      ", " + z.toFixed(2) + ") m";
    if (Number.isFinite(data.initial_angle_rad)) $("recipe").textContent += " · Initial angle " + degrees(data.initial_angle_rad);
    if (data.initial_opening_m) $("recipe").textContent += " · Initial gap " + mm(data.initial_opening_m);
  }
  if (data.pickup_position_m) {
    const [x, y] = data.pickup_position_m;
    const surface = data.task === "retrieve_peeler" ? "top drawer" : /^cabinet(?:_\d+)?$/.test(data.station) ? "counter" : pretty(data.station);
    const pickup = ({
      unload_dishwasher: "Plate in ", load_dishwasher: "Plate on ", load_microwave: "Ramekin on ",
      stock_freezer: "Food container on ", retrieve_frozen_food: "Sorbet in ",
      retrieve_cup: "Cup in ", unload_microwave: "Ramekin in ",
      unstack_plates: "Top plate on ", separate_bowls: "Ramekin in ", rest_spoon: "Spoon on ",
      sort_produce: "Tomato in ", serve_coffee: "First cup on ",
      store_cup: "Cup on ", retrieve_peeler: "Peeler in ", remove_oven_pan: "Pan in "
    })[data.task] || (data.payload ? pretty(data.payload) : "Pickup") + " on ";
    const station = caption && data.station === "oven" ? "Pickup by the cooktop"
      : caption && data.station === "sink" ? "Pickup by the sink"
      : pickup + (["store_cup", "load_microwave"].includes(data.task) ? "counter" : surface);
    $("recipe").textContent += " · " + station + " at (" + x.toFixed(2) + ", " + y.toFixed(2) + ") m";
  }
  $("inspector").hidden = $("timeline").hidden = false;
  showOutcome(data);
  $("capture").href = "/api/trials/" + data.id + "/capture.zip";
  $("vla").href = "/api/trials/" + data.id + "/vla.zip";
  $("vla").hidden = !data.vla;
  $("deck").hidden = false;
  setExpanded(false);
  $("stream").replaceChildren();
  $("stream").hidden = true;
  const demo = data.sensors.trials[0].demos?.[0];
  const hd = !!demo;
  const saved = recordings.find(row => row.id === data.id);
  const alternates = $("alternates");
  alternates.replaceChildren();
  const variant = saved?.produce_variant;
  const linked = new Set();
  function addMatches(label, matches) {
    const group = node("div", "", "routine-group");
    group.append(node("span", label));
    for (const [revision, id] of matches) {
      if (linked.has(id)) continue;
      const a = node("a", revision ? "Assets " + revision.slice(0, 8) : "Saved trial");
      if (matches.length > 1 && matches.some(([v, other]) => v === revision && other !== id)) {
        a.textContent += " · " + id.slice(0, 6);
      }
      a.title = [revision, id].filter(Boolean).join(" · ");
      const params = new URLSearchParams({trial: id, seed: saved.seed, mode: "policy"});
      if (revision) params.set("assets", revision);
      a.href = "/?" + params;
      group.append(a);
      linked.add(id);
    }
    if (group.childElementCount > 1) alternates.append(group);
  }
  function entry(id) {
    const row = recordings.find(r => r.id === id);
    return [row?.runtime?.roboassets?.commit, id];
  }
  if (saved?.original_trial) addMatches("Repeated from", [entry(saved.original_trial)]);
  if (saved?.repeated_trials) addMatches("New recordings", saved.repeated_trials.map(entry));
  if (saved?.other_revisions) addMatches("Same setup on other revisions", Object.entries(saved.other_revisions));
  if (variant) {
    const label = variant.sampled ? "Same seed with sampled produce" : "Same seed before produce sampling";
    addMatches(label, [[variant.assets, variant.id]]);
  }
  alternates.hidden = !alternates.childElementCount;
  const notice = $("demo-notice");
  notice.hidden = true;
  if (!hd && (saved?.has_demo || saved?.has_preview)) {
    notice.textContent = "HD demo unavailable. Showing policy inputs. Run make roboscenario/run and refresh to reload the viewer.";
    notice.hidden = false;
  } else if (hd && !data.videos) {
    notice.textContent = "Run make roboscenario/run and refresh to enable MP4 downloads.";
    notice.hidden = false;
  }
  document.querySelector('[data-view="demo"]').textContent = demo?.height >= 1080 ? "Demo · 1080p" : "Demo";
  const views = document.querySelectorAll("[data-view]");
  for (const button of views) {
    const view = button.dataset.view;
    button.hidden = view === "vla" ? !data.vla : view !== "policy" && !hd;
  }
  for (const id of ["play", "seek", "rewind", "speed"]) $(id).disabled = false;
  const preferred = requested || "demo";
  const view = Array.from(views).find(b => !b.hidden && b.dataset.view === preferred);
  setMode(view?.dataset.view || "policy", (Number(tick) || 0) / data.hz, true);
}
function objectLabel(data, key) {
  if (data.design?.extended_model?.id === key) return data.design.extended_model.title;
  const name = data.activity_caption?.objects[key];
  return name ? name.replace(/(^|\s)\S/g, part => part.toUpperCase()) : pretty(key);
}

const routeLabels = {
  "sink.cold": "Cold faucet lever",
  "sink.spout": "Faucet spout",
  "dishwasher.press_key_0": "Dishwasher Quick",
  "dishwasher.press_key_3": "Dishwasher Start",
  "microwave.press_key_12": "Microwave +30",
  "microwave.press_key_11": "Microwave GO",
};
const phaseLabels = {heat: "Heating", wash: "Washing", rinse: "Rinsing", dry: "Drying"};

function trackedObject(data, tick) {
  if (data.route && data.step_targets?.length) {
    const current = data.step_ticks.findIndex(end => tick <= end);
    const id = data.step_targets.at(current);
    return {id, label: routeLabels[id] ?? objectLabel(data, id.replace(/^staged_/, "").replaceAll(".", " "))};
  }
  if (!data.workpiece_ends) return {id: data.item, label: objectLabel(data, data.object)};
  const visit = data.workpiece_ends.findIndex(end => tick <= end);
  // After the last release, continue displaying the final object.
  const id = data.outcome.workpieces.at(visit);
  return {id, label: objectLabel(data, id.replace(/^next_\d+_/, ""))};
}

function setMode(next, time, opening = false) {
  pause();
  mode = next;
  // A single-camera selection from another mode must not hide the HD grid.
  $("stream").value = "";
  $("pair").hidden = mode !== "vla";
  times = bindReplay(trial, mode);
  $("streams").scrollTop = 0;
  $("seek").max = times.length - 1;
  document
    .querySelectorAll("[data-view]")
    .forEach((b) => b.setAttribute("aria-pressed", b.dataset.view === next));
  frame = times.reduce((best, t, i) => Math.abs(time - t) < Math.abs(time - times[best]) ? i : best, 0);
  if (opening) {
    const tick = Math.round(times[frame] * trial.hz);
    stage.load(trial, Math.round(tick / trial.stride), trackedObject(trial, tick));
  }
  setURL();
  seek(frame);
}
function renderPair(index, tick) {
  const panel = $("pair");
  const end = trial.frames[index + 1];
  panel.replaceChildren(node("h3", trial.activity_caption ? "Recorded instruction" : "Instruction"), node("p", trial.instruction));
  for (const [camera, targets] of Object.entries(trial.visibility[index])) {
    const counts = Object.entries(targets).map(([target, count]) => {
      const name = target === "destination" && ["place_lid", "uncover_to_trivet"].includes(trial.task) ? "Cork trivet" : pretty(target);
      return name + " · " + count + " px";
    });
    panel.append(node("small", pretty(camera) + " · " + counts.join(" / ")));
  }
  if (end === undefined) {
    panel.append(node("p", "Terminal observation · No next action"));
    return;
  }
  const names = trial.joints.length ? trial.joints : ["left", "right"];
  const panda = trial.robot === "mobile_panda" && trial.action === "joint_effort";
  const inactive = new Set(actionMode(trial) === "arm_only" ? ["left_wheel", "right_wheel"] : []);
  if (trial.torso_locked) inactive.add("torso");
  const active = names.map((name, i) => ({name, i})).filter(({name}) => !panda || !inactive.has(name));
  const label = panda ? actionLabel(trial) + " · " + active.length + " active joints" : pretty(trial.action);
  panel.append(node("h3", label + " · " + trial.hz + " Hz"));
  const table = node("table"),
    head = node("tr");
  head.append(node("th", "Tick"));
  for (const {name} of active) {
    const linear = name === "torso" || name.startsWith("finger_joint");
    head.append(node("th", pretty(name) + (panda ? (linear ? " (N)" : " (N·m)") : "")));
  }
  table.append(head);
  for (let i = tick; i < end; i++) {
    const row = node("tr");
    row.append(node("td", String(i)), ...active.map(col => node("td", trial.commands[i][col.i].toFixed(4))));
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
    const target = trackedObject(trial, tick);
    const poseIndex = Math.round(tick / trial.stride);
    stage.pose(trial.motion, poseIndex, target);
    for (const a of $("alternates").querySelectorAll("a")) {
      const url = new URL(a.href);
      url.searchParams.set("tick", tick);
      a.href = url;
    }
    if (mode === "vla") renderPair(index, tick);
    let focus = target.id;
    if (trial.step_ticks) {
      // A sample exactly on a completion tick still shows that goal.
      // The next step starts at the first later sample, as in the jump list.
      const current = trial.step_ticks.findIndex(end => end == null || tick <= end);
      if (trial.controls) {
        focus = trial.controls[current < 0 ? trial.controls.length - 1 : Math.min(current, trial.controls.length - 1)];
      }
      const objects = trial.outcome.workpieces;
      if (!trial.workpiece_ends && objects?.length > 1) {
        const perObject = trial.step_ticks.length / objects.length;
        focus = objects[current < 0 ? objects.length - 1 : Math.floor(current / perObject)];
      }
      if (trial.task === "clear_two_mugs" && tick > trial.step_ticks[1]) focus = "cortado_mug";
      if (trial.outcome.step_targets) {
        focus = trial.outcome.step_targets.at(current);
      } else if (trial.outcome.served_cup) {
        focus = current === 3 || current === 4 ? trial.controls[0] : trial.payload;
      } else if (trial.payload && current >= 1 && current <= 3) focus = trial.payload;
      const steps = $("task-steps");
      [...steps.children].forEach((li, i) => {
        if (i !== current) {
          li.removeAttribute("aria-current");
        } else if (!li.hasAttribute("aria-current")) {
          li.setAttribute("aria-current", "step");
          if (trial.route) {
            // Keep the current goal visible without scrolling the whole inspector.
            const box = steps.getBoundingClientRect(), row = li.getBoundingClientRect();
            if (row.top < box.top || row.bottom > box.bottom) {
              steps.scrollTop += row.top - box.top - box.height / 3;
            }
          }
        }
      });
    }
    const visible = mode === "demo" ? [] :
      Object.values(trial.visibility[index]).map(camera => camera[focus] || 0);
    const warning = visible.length && Math.max(...visible) < 8 ? " · Target occluded or too small" : "";
    const trackingBody = trial.bodies?.includes(focus) || (trial.payload && focus === trial.payload);
    const cycle = trial.outcome.loaded_payload;
    let motionKey = trial.handle_position_m ? target.id : target.id + ".body";
    if (trial.controls) motionKey = trackingBody ? focus + ".body" : focus;
    const poses = trial.motion[motionKey];
    const start = poses[0], now = poses[poseIndex];
    let change;
    if (trial.controls && trackingBody) {
      const label = trial.route ? "" : (cycle ? pretty(trial.payload) : "Cup") + " ";
      change = label + "height change " + mm(now[11] - start[11]);
    } else if (trial.route && !focus.endsWith(".rack") && !focus.includes(".press_key_")) {
      const trace = [0, 1, 2, 4, 5, 6, 8, 9, 10].reduce((sum, i) => sum + start[i] * now[i], 0);
      change = "Angle " + degrees(Math.acos(Math.max(-1, Math.min(1, (trace - 1) / 2))));
    } else if (trial.route || (cycle && focus !== trial.item)) {
      const label = focus.endsWith(".rack") ? "Rack" : trial.route ? "Button" : pretty(focus.split(".").pop());
      change = label + " travel " + mm(Math.hypot(now[3] - start[3], now[7] - start[7], now[11] - start[11]));
    } else if (trial.controls && Number.isFinite(trial.initial_angle_rad)) {
      const trace = [0, 1, 2, 4, 5, 6, 8, 9, 10].reduce((sum, i) => sum + start[i] * now[i], 0);
      const angle = Math.acos(Math.max(-1, Math.min(1, (trace - 1) / 2)));
      const label = trial.appliance === "sink" ? "Valve" : pretty(focus.split(".").pop());
      change = label + " angle " + degrees(Math.abs(trial.initial_angle_rad - angle));
    } else if (Number.isFinite(trial.initial_angle_rad)) {
      // The local Y axis rotates with both vertical and horizontal hinges.
      const cosine = start[1] * now[1] + start[5] * now[5] + start[9] * now[9];
      const travel = Math.acos(Math.max(-1, Math.min(1, cosine)));
      change = "Door angle " + degrees(Math.abs(trial.initial_angle_rad - travel));
    } else if (trial.handle_position_m) {
      change = "Travel " + mm(Math.hypot(now[3] - start[3], now[7] - start[7], now[11] - start[11]));
    } else {
      change = "Height change " + mm(now[11] - start[11]);
    }
    const base = trial.motion[trial.robot + ".base"];
    if (base && actionMode(trial) === "arm_and_base") {
      const travel = Math.hypot(base[poseIndex][3] - base[0][3], base[poseIndex][7] - base[0][7]);
      change += trial.route ? " · " + travel.toFixed(2) + " m from start" : " · Base travel " + mm(travel);
    }
    const leg = trial.route?.find(part => part.start <= tick && tick < part.end);
    let label = trial.route ? target.label : trial.appliance ? pretty(trial.appliance) : target.label;
    const phase = trial.appliance_phases?.find(part => part.start <= tick && tick < part.end);
    if (phase && phaseLabels[phase.phase]) {
      label = phase.phase === "heat" ? "Microwave" : "Dishwasher";
      const remaining = Math.ceil((phase.end - tick) * 10 / trial.hz) / 10;
      change = phaseLabels[phase.phase] + " · " + remaining.toFixed(1) + " s left in phase";
    } else if (phase) {
      const flow = phase.phase === "water" ? "Water flowing" : "Pouring espresso";
      change = trackingBody ? flow : flow + " · " + change;
    }
    if (leg?.action === "drive") {
      const destination = trial.route[trial.route.indexOf(leg) + 1].action;
      const stop = {fill_cup: "sink", heat_breakfast: "microwave", stage_plate: "drying stand",
        clear_two_mugs: "sink ledge", wash_dinner_plate: "dishwasher"}[destination];
      label = "Driving to " + (stop || target.label);
      change = leg.distance_m.toFixed(2) + " m drive · " + degrees(leg.turn_rad) + " total turn";
    }
    $("readout").textContent = label + " · " + change + " · Tick " + tick + warning;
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
function setExpanded(expanded) {
  $("workspace-panel").classList.toggle("expanded", expanded);
  $("expand").textContent = expanded ? "Show setup" : "Expand";
  $("expand").title = expanded ? "Show kitchen and setup" : "Hide kitchen and setup";
  $("expand").setAttribute("aria-expanded", !expanded);
}
$("expand").onclick = () => setExpanded(!$("workspace-panel").classList.contains("expanded"));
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

const params = new URLSearchParams(location.search);
// Preserve recorded action IDs and accept old bookmarks. Shared links name the task.
const taskAliases = new Map([
  ["open", "open_drawer"],
  ["close", "close_drawer"],
  ["lift", "lift_and_hold"],
  ["put", "pick_and_place"],
]);
const taskFilter = action => taskAliases.get(action) ?? action;
if (params.has("task")) params.set("task", taskFilter(params.get("task")));
const stepLabel = count => count === 1 ? "1 step" : count + " steps";
let filters;
let latestAssets = "";
const assetRevision = value => value === "latest" ? latestAssets : value;
const matchesAssets = (row, value) => !value || fields.assets(row) === assetRevision(value);
const fields = {
  task: row => taskFilter(row.task),
  steps: row => row.step_count ? String(row.step_count) : "",
  action_mode: actionMode,
  cameras: policyCameras,
  assets: row => row.runtime?.roboassets?.commit || "unknown",
  status: row => row.vla ? "ready" : row.passed ? "review" : "failed",
};
// Keep collection and legacy bookmarks visible until the user clears them.
const bookmarkFields = {
  collection: row => row.collection || "",
  kitchen: row => row.scene,
  destination: row => row.destination || "",
  object: row => row.object,
  fronts: row => row.design.fronts,
  counter: row => row.design.counter,
};
const controls = ["q", ...Object.keys(fields), "sort"];

const searchText = text => text.toLowerCase().normalize("NFD").replace(/\p{M}/gu, "");

function selection() {
  filters = new URLSearchParams();
  for (const key of controls) {
    const value = $(key).value.trim();
    if (value) filters.set(key, value);
  }
  for (const key of Object.keys(bookmarkFields)) {
    if (params.get(key)) filters.set(key, params.get(key));
  }
  const terms = searchText(filters.get("q") || "").trim()
    .replace(/\barm\s*(?:\+|and|&)\s*base\b/g, "arm_and_base")
    .replace(/\barm\s+only\b/g, "arm_only")
    .split(/\s+/).filter(Boolean);
  const rows = recordings.filter(row => {
    for (const [key, field] of Object.entries(fields)) {
      if (key === "assets") {
        if (!matchesAssets(row, filters.get(key))) return false;
      } else if (filters.has(key) && filters.get(key) !== field(row)) return false;
    }
    for (const [key, field] of Object.entries(bookmarkFields)) {
      if (filters.has(key) && filters.get(key) !== field(row)) return false;
    }
    if (!terms.length) return true;
    const text = searchText([row.instruction, row.episode_instruction, refrigeratorName(row), ...(row.task_steps || []), row.task, fields.task(row), taskLabel(row), row.robot, row.item, row.object, row.scene,
      actionMode(row), actionDetail(row), row.placement_side, fields.assets(row), fruitDetails(row),
      Object.keys(row.design?.ingredients || {}).length > 0 && "fresh produce",
      creditLabel(row.design?.extended_model), row.design?.extended_model?.title, row.design?.extended_model?.scope,
      stockDetails(row), ...Object.values(row.design?.recipe?.swaps || {}),
      ...Object.values(row.placed_swaps || {}).flatMap(m => m.scan ? ["3D scan", m.scan.name, m.scan.credit] : []),
      ...Object.values(row.placed_produce || {}).flatMap(f => [f.key, f.label]),
      ...Object.values(row.design?.ingredients || {}).flatMap(f => [f.food, f.key, f.shape, f.color, f.label]),
      row.design.fronts, row.design.counter, row.design.recipe?.size, row.station, row.destination, policyCameras(row), "seed", row.seed].join(" "));
    const searchable = text + " " + text.replaceAll("_", " ");
    return terms.every(term => searchable.includes(term) || row.id.startsWith(term));
  });
  if ($("sort").value === "oldest") rows.reverse();
  if ($("sort").value === "steps") rows.sort((a, b) => (a.step_count ?? Infinity) - (b.step_count ?? Infinity));
  if ($("sort").value === "seed") rows.sort((a, b) => a.seed - b.seed);
  return rows;
}

let previews = !window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
function card(row) {
  const link = node("a", null, "record-card");
  link.href = replayURL(row, "demo", 0);
  const preview = node("div", null, "thumbnail");
  const image = node("img");
  image.alt = "";
  image.loading = "lazy";
  const base = "/api/trials/" + row.id + "/";
  image.onerror = () => {
    if (image.src.endsWith("preview.webp")) image.src = base + "kitchen.jpg";
    else image.replaceWith(node("span", "Kitchen preview unavailable"));
  };
  image.src = base + (previews && row.has_preview !== false ? "preview.webp" : "kitchen.jpg");
  const demo = row.has_demo ?? row.has_preview;
  const duration = node("span", (demo ? "HD · 4 views · " : "") + (row.steps / row.hz).toFixed(1) + " s", "duration");
  duration.prepend(icon("play"));
  preview.append(image, duration);
  const info = node("div", null, "details");
  const status = fields.status(row);
  const badge = node("span", {ready: "VLA ready", review: "Review only", failed: "Failed"}[status], "badge " + status);
  preview.append(badge);
  const fridge = refrigeratorName(row);
  const title = fridge
    ? "Store the bottle in the " + fridge.toLowerCase() + " and close the door"
    : row.episode_instruction || row.instruction;
  const heading = node("h2", title, "card-title");
  const count = row.step_count ? stepLabel(row.step_count) + " · " : "";
  info.append(heading, node("p", count + pretty(row.scene) + " · Seed " + row.seed),
    node("p", actionDetail(row)),
    node("p", creditLabel(row.design?.extended_model) || fruitDetails(row) || counterDetails(row, false)),
    ...(demo ? [node("p", "Demo · Room, Onboard, Front, Wrist")] : []),
    node("p", "Policy · " + pretty(policyCameras(row))));
  link.append(preview, info);
  return link;
}

function galleryURL() {
  return filters.size ? "/?" + filters : "/";
}
function showCards() {
  const rows = selection();
  const title = filters.has("task") ? $("task").selectedOptions[0].text : "VLA recordings";
  document.title = "RoboScenario · " + title;
  const library = new URLSearchParams({view: "tasks"});
  for (const key of ["collection", "steps", "assets"]) if (filters.has(key)) library.set(key, filters.get(key));
  $("library").href = "/?" + library;
  const matching = filters.size > Number(filters.has("sort"));
  $("clear").hidden = !matching;
  const bookmarks = Object.keys(bookmarkFields).filter(key => filters.has(key));
  $("bookmark-filters").hidden = !bookmarks.length;
  $("bookmark-filters").textContent = bookmarks.map(key => pretty(filters.get(key))).join(" · ");
  $("count").textContent = (matching ? rows.length + " of " : "") + recordings.length +
    (recordings.length === 1 ? " recording" : " recordings");
  $("previews").hidden = !rows.some(row => row.has_preview !== false);
  $("previews").textContent = previews ? "Pause previews" : "Play previews";
  $("previews").prepend(icon(previews ? "pause" : "play"));
  $("cards").replaceChildren(...rows.map(card));
  if (!rows.length) {
    let message = recordings.length ? "No recordings match these filters." : "No saved recordings yet.";
    if (filters.get("assets") === "latest" && !recordings.some(row => matchesAssets(row, "latest"))) {
      message = latestAssets ? "No recordings yet for RoboAssets " + latestAssets.slice(0, 8) + "." :
        "The latest RoboAssets revision is unavailable.";
      if (recordings.length) message += " Select All asset versions to see saved trials.";
    }
    $("cards").append(node("p", message, "empty"));
  }
  history.replaceState(null, "", galleryURL());
}

async function reopen(id, view, tick) {
  pause();
  $("shuffle").disabled = true;
  message("Loading recording…");
  try {
    const row = recordings.find(entry => entry.id === id);
    const player = row?.route || row?.effects;
    const data = await api("/api/trials/" + id + (player ? "/player" : ""));
    stage ??= new Stage();
    showTrial(data, view, tick);
    document.title = objectLabel(data, data.object) + " · Seed " + data.seed + " · RoboScenario";
  } catch (error) {
    message(error.message, true);
  } finally {
    $("shuffle").disabled = false;
  }
}

let galleryTag;
async function loadRecordings() {
  const headers = galleryTag ? {"If-None-Match": galleryTag} : {};
  const response = await fetch("/api/trials", {headers});
  if (!response.ok && response.status !== 304) throw Error("Could not load recordings.");
  const resolved = response.headers.get("X-RoboAssets-Revision");
  const latest = /^[0-9a-f]{40}$/.test(resolved) ? resolved : "";
  const changed = latest !== latestAssets;
  latestAssets = latest;
  if (response.status === 304) {
    if (changed) updateFilterOptions();
    return changed;
  }
  const rows = await response.json();
  // Older viewers serve the same page without conditional requests.
  const tag = response.headers.get("ETag");
  if (!changed && !tag && galleryTag === null && JSON.stringify(rows) === JSON.stringify(recordings)) return false;
  galleryTag = tag;
  recordings = rows;
  updateFilterOptions();
  return true;
}

function updateFilterOptions() {
  const library = $("filters").classList.contains("task-library");
  const collection = params.get("collection");
  const available = collection ? recordings.filter(row => row.collection === collection) : recordings;
  for (const [key, field] of Object.entries(fields)) {
    if (key === "status" || (library && key !== "assets")) continue;
    const select = $(key);
    const current = select.value;
    const values = new Map();
    for (const row of available) {
      const value = field(row);
      if (value) values.set(value, key === "task" ? taskLabel(row) :
        key === "assets" ? (value === "unknown" ? "Version unknown" : "Assets " + value.slice(0, 8)) :
        key === "object" && row.design?.extended_model ? row.design.extended_model.title + " · RoboCasa" :
        key === "steps" ? stepLabel(row.step_count) :
        key === "action_mode" ? actionLabel(row) : pretty(value));
    }
    // A bookmarked revision can predate the first recording on this machine.
    if (key === "assets") {
      const revision = current || params.get(key);
      if (/^[a-f0-9]{40}$/.test(revision) && !values.has(revision))
        values.set(revision, "Assets " + revision.slice(0, 8));
    }
    // An exact step count with no recordings should produce an empty result.
    if (key === "steps") {
      const count = current || params.get("steps");
      if (/^[1-9]\d{0,3}$/.test(count) && !values.has(count)) {
        values.set(count, stepLabel(Number(count)));
      }
    }
    select.options.length = 1;
    if (key === "assets" && (latestAssets || current === "latest" || params.get(key) === "latest")) {
      const label = latestAssets ? "Latest · " + latestAssets.slice(0, 8) : "Latest unavailable";
      select.add(new Option(label, "latest"));
    }
    for (const [value, label] of [...values].sort((a, b) => a[1].localeCompare(b[1], undefined, {numeric: true}))) {
      select.add(new Option(label, value));
    }
    if ([...select.options].some(option => option.value === current)) select.value = current;
  }
  if (library) return;
  $("filters").hidden = $("sort").hidden = $("action_mode").hidden = !recordings.length;
  $("q").disabled = !recordings.length;
}

function watchGallery(render) {
  let updating = false;
  async function refresh() {
    if (updating || document.hidden) return;
    updating = true;
    try {
      if (await loadRecordings()) render();
    } catch {
      // Keep the last working gallery through a viewer restart.
    } finally {
      updating = false;
    }
  }
  document.addEventListener("visibilitychange", refresh);
  window.addEventListener("pageshow", event => { if (event.persisted) refresh(); });
  window.setInterval(refresh, 5000);
}

async function openTaskLibrary() {
  document.title = "RoboScenario · Tasks";
  $("page-title").textContent = "Tasks";
  $("library").textContent = "View recordings";
  $("library").href = "/";
  $("q").placeholder = "Search tasks or steps";
  $("q").setAttribute("aria-label", "Search tasks or steps");
  $("filters").hidden = false;
  $("filters").classList.add("task-library");
  $("sort").hidden = true;
  $("q").disabled = false;
  const catalog = await api("/api/task-plans");
  const collection = params.get("collection");
  $("assets").value = params.get("assets") || "";
  if ($("assets").selectedIndex === -1) $("assets").selectedIndex = 0;
  const plans = [...catalog.actions, ...catalog.planned].filter(plan => !collection || plan.collection === collection);
  if (collection) $("page-title").textContent = pretty(collection);
  const sizes = [...new Set(plans.map(plan => plan.step_count))].sort((a, b) => a - b);
  $("steps").options.length = 1;
  for (const size of sizes) $("steps").add(new Option(stepLabel(size), String(size)));
  $("steps").value = params.get("steps") || "";
  if ($("steps").selectedIndex === -1) $("steps").selectedIndex = 0;
  $("q").value = params.get("q") || "";
  function renderPlans() {
    const assets = $("assets").value;
    const subset = recordings.filter(row => matchesAssets(row, assets));
    const query = new URLSearchParams({view: "tasks"});
    const search = $("q").value.trim().toLowerCase();
    const count = $("steps").value;
    const gallery = new URLSearchParams();
    if (collection) {
      gallery.set("collection", collection);
      query.set("collection", collection);
    }
    if (assets) {
      gallery.set("assets", assets);
      query.set("assets", assets);
    }
    if (count) gallery.set("steps", count);
    $("library").href = gallery.size ? "/?" + gallery : "/";
    if (search) query.set("q", search);
    if (count) query.set("steps", count);
    history.replaceState(null, "", "/?" + query);
    const list = $("cards");
    list.replaceChildren();
    let shown = 0;
    for (const size of sizes) {
      if (count && size !== Number(count)) continue;
      const group = plans.filter(plan => plan.step_count === size &&
        [plan.label, ...plan.task_steps, plan.action].join(" ").toLowerCase().includes(search));
      if (!group.length) continue;
      shown += group.length;
      list.append(node("h2", stepLabel(size) + " · " + group.length + (group.length === 1 ? " task" : " tasks"), "plan-group"));
      for (const plan of group) {
        const n = subset.filter(row => row.task === plan.action && row.step_count === size).length;
        const tile = node(n ? "a" : "article", null, "record-card details plan");
        if (n) {
          const link = new URLSearchParams({task: taskFilter(plan.action), steps: size});
          if (collection) link.set("collection", collection);
          if (assets) link.set("assets", assets);
          tile.href = "/?" + link;
        }
        const sequence = node("ol");
        sequence.append(...plan.task_steps.map(text => node("li", text)));
        const status = catalog.planned.includes(plan) ? "Planned" : n + (n === 1 ? " recording" : " recordings");
        tile.append(node("h3", plan.label), size > 1 ? sequence : node("p", plan.criteria),
          node("strong", status));
        if (plan.preview) {
          const link = node("a", "Watch physics preview · 4 views", "plan-preview");
          link.href = plan.preview;
          link.prepend(icon("play"));
          tile.append(link);
        }
        list.append(tile);
      }
    }
    $("count").textContent = shown + " of " + plans.length + " tasks";
    if (!shown) list.append(node("p", "No tasks match these filters.", "empty"));
  }
  $("steps").oninput = $("q").oninput = $("assets").oninput = renderPlans;
  renderPlans();
  watchGallery(renderPlans);
}

let activeRoutine = "";
let routineRequest = 0;
async function showRoutines(id) {
  const request = ++routineRequest;
  const nav = $(id ? "sequence" : "routines");
  nav.hidden = true;
  nav.replaceChildren();
  if (!id && params.has("collection")) return;
  // Follow the saved trial when opening a bookmarked routine after an upgrade.
  const saved = id && recordings.find(row => row.id === id);
  const selected = saved ? fields.assets(saved) : $("assets").value;
  const revision = assetRevision(selected);
  if (selected === "latest" && !revision) return;
  if (revision && !/^[a-f0-9]{40}$/.test(revision)) return;
  const bookmark = saved ? "/" + saved.id : "";
  const groups = revision
    ? [{revision, routines: await api("/api/routines/" + revision + bookmark).catch(() => ({}))}]
    : await api("/api/routines/gallery").catch(() => []);
  if (request !== routineRequest) return;
  function link(title, key, row, version = revision) {
    const a = node("a", title);
    const target = new URLSearchParams({routine: key, trial: row.id, seed: row.seed});
    if (version) target.set("assets", version);
    a.href = "/?" + target;
    if (row.id === id) a.setAttribute("aria-current", "step");
    return a;
  }
  if (!id) {
    for (const group of groups) {
      if (!Object.keys(group.routines).length) continue;
      const line = node("div", null, "routine-group");
      const earlier = !revision && !group.current;
      const heading = earlier ? "Earlier routines" : "Routines";
      const version = group.current ? "" : group.revision;
      line.append(node("strong", version ? heading + " · Assets " + version.slice(0, 8) : heading));
      for (const [key, rows] of Object.entries(group.routines)) {
        const title = rows.length === 1 ? pretty(rows[0].task) + " · Continuous" : pretty(key);
        line.append(link(title, key, rows[0], version));
      }
      nav.append(line);
    }
    if (!nav.childElementCount) return;
  } else {
    const name = params.get("routine");
    const sets = groups[0]?.routines || {};
    const stages = Object.hasOwn(sets, name) ? sets[name] : [];
    const index = stages.findIndex(row => row.id === id || row.kitchens?.some(k => k.id === id));
    if (index < 0) return;
    activeRoutine = name;
    if (stages.length === 1) {
      nav.append(node("strong", pretty(stages[0].task) + " · Continuous recording"));
      const kitchens = stages[0].kitchens || [];
      if (kitchens.length > 1) {
        const select = node("select");
        select.id = "routine-kitchen";
        select.setAttribute("aria-label", "Kitchen for this routine");
        for (const row of kitchens) {
          select.add(new Option(pretty(row.scene) + " · Seed " + row.seed, row.id, false, row.id === id));
        }
        select.onchange = () => {
          const row = kitchens.find(k => k.id === select.value);
          if (row) location.assign(replayURL(row, mode, 0));
        };
        nav.append(select);
      }
    } else {
      nav.append(node("strong", pretty(name) + " · Separate recordings"));
      stages.forEach((row, i) => nav.append(link((i + 1) + ". " + pretty(row.task), name, row)));
    }
    nav.append(node("span", "Starting setup · " + stages[index].setup));
  }
  nav.hidden = false;
}

async function openWorkspace() {
  const replay = params.has("trial") || params.has("seed");
  $("gallery").hidden = replay;
  $("workspace-panel").hidden = $("replay-tools").hidden = !replay;
  await loadRecordings();
  if (!replay && params.get("view") === "tasks") return openTaskLibrary();
  for (const key of controls) {
    $(key).value = params.get(key) || "";
    if ($(key).selectedIndex === -1) $(key).selectedIndex = 0;
  }
  if (!replay) {
    showRoutines();
    watchGallery(() => {
      showCards();
      showRoutines();
    });
    for (const key of controls) $(key).oninput = showCards;
    $("assets").addEventListener("input", () => showRoutines());
    $("previews").onclick = () => {
      previews = !previews;
      showCards();
    };
    $("clear").onclick = () => {
      for (const key of Object.keys(bookmarkFields)) params.delete(key);
      for (const key of controls) if (key !== "sort") $(key).value = "";
      updateFilterOptions();
      showCards();
      showRoutines();
    };
    showCards();
    return;
  }

  const matches = selection();
  $("back").href = galleryURL();
  const id = params.get("trial");
  const sameSeed = row => String(row.seed) === params.get("seed");
  // A seed can have several tasks. Only redirect an old trial when its
  // replacement explicitly identifies the original recording.
  const exact = recordings.find(row => id === null ? sameSeed(row) : row.id === id);
  const saved = exact ?? recordings.find(row => sameSeed(row) && row.supersedes?.includes(id));
  if (!saved) {
    $("summary").textContent = "";
    message("Recording unavailable. Return to Recordings to choose another.");
    return;
  }
  if (params.has("routine")) await showRoutines(saved.id);
  $("shuffle").hidden = Boolean(activeRoutine) || matches.length < 2;
  $("shuffle").onclick = () => {
    const others = matches.filter(row => row.id !== trial?.id);
    const different = others.filter(row => row.scene !== trial?.scene && row.object !== trial?.object);
    const choices = different.length ? different : others;
    reopen(choices[Math.floor(Math.random() * choices.length)].id);
  };
  await reopen(saved.id, params.get("mode"), params.get("tick"));
  if (!exact && trial?.id === saved.id) $("summary").textContent += " · Regenerated recording";
}

openWorkspace().catch(() => {
  const error = "Could not load recordings. Refresh to try again.";
  if ($("gallery").hidden) message(error, true);
  else $("count").textContent = error;
});
