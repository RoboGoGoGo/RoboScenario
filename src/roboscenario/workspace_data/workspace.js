import {Stage} from "./stage.js";

const $ = (id) => document.getElementById(id);
const svgPaths = {
  menu:"M3 6h18M3 12h18M3 18h18", x:"m6 6 12 12M6 18 18 6",
  history:"M3 12a9 9 0 1 0 2-6M3 3v5h5m4-1v5l3 2",
  search:"M16 10a6.5 6.5 0 1 1-13 0 6.5 6.5 0 0 1 13 0Zm-1.5 4.5L21 21",
  cube:"m12 2 9 5v10l-9 5-9-5V7zm0 10 9-5m-9 5L3 7m9 5v10",
  top:"M3 3h18v18H3zM3 13h10V3m0 10h3m-3 0v3",
  focus:"M3 8V3h5m8 0h5v5M3 16v5h5m8 0h5v-5M8 12a4 4 0 1 0 8 0 4 4 0 1 0-8 0",
  reset:"M3 11a9 9 0 1 1 2 7M3 4v7h7", mouse:"M5 10a7 7 0 0 1 14 0v4a7 7 0 1 1-14 0zm7-4v4",
  plus:"M4 12h16M12 4v16", minus:"M4 12h16", rewind:"M5 5v14m14 0L9 12l10-7z",
  play:"M6 4.5v15L19 12Z", pause:"M6 5h4v14H6zm8 0h4v14h-4Z",
  robot:"M4 7h16v12H4zM12 7V3m-2 0h4M1 11v4m22-4v4M8 11v2m8-2v2m-6 3h4",
  chevron:"m6 9 6 6 6-6", cafe:"M3 8h14v5a6 6 0 0 1-6 6H9a6 6 0 0 1-6-6zm14 1h2a3 3 0 0 1 0 6h-2M6 2v2m4-2v2m4-2v2",
  arm:"M3 21h13M6 21v-4h7v4M8 17 5 9m6 8-2-7M5 9a3 3 0 1 1 4-4l7 1 1 4-9 1M18 7l3 3-2 3 2 2m-4-4-2 2 2 3",
  home:"m2 11 10-9 10 9-2-2v12h-6v-7h-4v7H4V9",
  hotel:"M4 21V4h12v17M2 21h20m-6-12h4v12M8 8h1m3 0h1m-5 4h1m3 0h1m-5 4h1m3 0h1",
  fixture:"M4 4h16v16H4zm0 8h16M10 8h4m-4 8h4",
  machine:"M3 7h8m4 0h6M3 17h3m4 0h11m-10-10a2 2 0 1 1 4 0 2 2 0 1 1-4 0m-5 10a2 2 0 1 1 4 0 2 2 0 1 1-4 0",
  dock:"M5 20H3V4h18v16h-2m-7 0V9m-4 4 4-4 4 4",
  wait:"M3 5h18M12 20V9m-5 5 5-5 5 5", hold:"M3 12a9 9 0 1 0 18 0 9 9 0 1 0-18 0m7-3v6m4-6v6",
  transfer:"M3 8h15l-4-4m7 12H6l4 4", download:"M12 3v12m-5-5 5 5 5-5M4 16v4h16v-4",
};
function icon(name) {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  const path = document.createElementNS(svg.namespaceURI, "path");
  for (const [k,v] of Object.entries({viewBox:"0 0 24 24", stroke:"currentColor","stroke-width":1.7,
    "stroke-linecap":"round","stroke-linejoin":"round", fill:["play","pause"].includes(name)?"currentColor":"none","aria-hidden":true})) svg.setAttribute(k,v);
  path.setAttribute("d", svgPaths[name] || svgPaths.cube);
  svg.append(path);
  return svg;
}
document.querySelectorAll("[data-icon]").forEach(el=>el.replaceChildren(icon(el.dataset.icon)));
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
const names = {robot_cafe:"Robot café",scara_relays:"SCARA relay bench",scara_pick_robot:"SCARA pick robot",
  cnc_mill:"CNC mill",service_robot_dock:"Charging station", television_remote:"TV remote"};
const pretty = key => names[key] || key.replaceAll("_"," ").replace(/^./,c=>c.toUpperCase());
const taskName = t => ({dock:"Dock at station",wait:"Stop 10 cm short",hold:"Hold position"}[t.goal] ||
  (t.kind === "arm" ? pretty(t.goal.replace("-", " relay → ")) : "Move " + pretty(t.goal).toLowerCase()));
const displayIcons = {robot_cafe:"cafe",scara_relays:"arm",hotel_robot_lobby:"hotel",hybrid_meeting_room:"top",
  vacuum_apartment:"home",studio_apartment:"home",machine_shop:"machine",positioning_bench:"machine",apartment_entry:"home"};
const mm = n => +(n*1000).toFixed(2) + " mm";
const angle = n => +(n*180/Math.PI).toFixed(1) + "°";
const tasksTab = $("tasks-tab"), objectsTab = $("objects-tab");
const stage = new Stage();
const trials = [];
let catalog = [], scene, task, control, trial, busy = false, frame = 0, speed = 1, playing = false;
let requestId = 0, animation = 0;
async function api(url, data) {
  const response = await fetch(url, data ? {method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(data)} : {});
  const result = await response.json();
  if (!response.ok) throw Error(result.error || "Could not complete the request.");
  return result;
}
function message(text, error=false) {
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
document.addEventListener("keydown",e=>{ if (e.key==="Escape") showLibrary(false); });
function renderLibrary() {
  const list = $("scenes");
  list.replaceChildren();
  const query = $("search").value.trim().toLowerCase();
  for (const [heading,kinds] of [["Robot scenes",["mobile","arm"]],["Joint tests",["fixture"]],["Layouts",["layout"]]]) {
    const rows = catalog.filter(r=>kinds.includes(r.kind) && (pretty(r.id).toLowerCase().includes(query)||r.id.includes(query)));
    if (!rows.length) continue;
    list.append(node("h3",heading));
    for (const r of rows) {
      const el = button(pretty(r.id),()=>openScene(r.id),displayIcons[r.id] || (r.kind==="fixture"?"fixture":"cube"));
      el.dataset.scene = r.id;
      el.setAttribute("aria-current",r.id===scene?.id);
      el.title = pretty(r.id) + " · " + (r.tasks ? r.tasks+" tasks" : "Inspect layout");
      if (r.tasks) el.append(node("small",String(r.tasks)));
      list.append(el);
    }
  }
  if (!list.children.length) list.append(node("p","No matching scenes."));
}
$("search").oninput = renderLibrary;
function pane(objects) {
  tasksTab.setAttribute("aria-pressed",!objects);
  objectsTab.setAttribute("aria-pressed",objects);
  $("objects-pane").hidden = !objects;
  $("task-pane").hidden = objects;
  if (!objects && task) stage.select(task);
}
tasksTab.onclick = ()=>pane(false);
objectsTab.onclick = ()=>pane(true);
function inspectObjects() {
  $("objects").replaceChildren();
  $("inspect-note").textContent = (scene.tasks.length?"":"This layout has no runnable tasks yet. ")+"Choose an object to inspect it in isolation.";
  for (const obj of scene.instances) {
    const el = button(pretty(obj.name),()=>{
      $("objects").querySelectorAll("button").forEach(b=>b.setAttribute("aria-pressed",b===el));
      stage.inspect(obj);
    },"cube");
    el.append(node("small",Object.values(obj.links).flat().length+" parts"));
    $("objects").append(el);
  }
}
async function openScene(id, taskId=null, saved=null) {
  if (busy) return;
  const rid = ++requestId;
  showLibrary(false);
  clearTrial();
  message("Loading "+pretty(id)+"…");
  $("run").disabled = true;
  try {
    const data = await api("/api/scenes/"+encodeURIComponent(id));
    if (rid !== requestId) return;
    scene = data;
    task = null;
    stage.load(scene.instances);
    $("scene-title").textContent = pretty(id);
    document.title = pretty(id)+" · RoboScenario";
    $("summary").textContent = scene.instances.length+" objects · "+
       (scene.tasks.length ? scene.tasks.length + (scene.tasks.length===1?" task":" tasks") : "Layout preview");
    tasksTab.querySelector("span").textContent = scene.tasks.length;
    objectsTab.querySelector("span").textContent = scene.instances.length;
    tasksTab.disabled = !scene.tasks.length;
    for (const el of $("scenes").querySelectorAll("button")) el.setAttribute("aria-current",el.dataset.scene===id);
    $("subject").replaceChildren();
    for (const subject of new Set(scene.tasks.map(t=>t.subject))) {
      $("subject").add(new Option(pretty(subject),subject));
    }
    inspectObjects();
    pane(!scene.tasks.length);
    if (scene.tasks.length) selectTask(scene.tasks.find(t=>t.id===taskId)||scene.tasks[0],saved);
    else setURL();
    $("setup").scrollTop = 0;
    message("");
  } catch(err) {
    if (rid===requestId) message(err.message,true);
  }
}
function setURL() {
  const params = new URLSearchParams({scene:scene.id});
  if (task) params.set("task",task.id);
  history.replaceState(null,"","/?"+params);
}
function taskDetails(t) {
  const kind = t.kind;
  const detail = $("details");
  detail.replaceChildren();
  function row(a,b) { detail.append(node("dt",a),node("dd",b)); }
  $("method").textContent = {mobile:"Kinematic",arm:"Contact",fixture:"Joint probe"}[kind];
  if (kind==="mobile") {
    $("criteria").textContent = {
      dock:"Align both charging pads with the dock within "+mm(t.tolerance_m)+".",
      wait:"Stop 10 cm from the contacts without overshooting the target.",
      hold:"Keep the robot within "+mm(t.tolerance_m)+" of its start throughout the trial.",
    }[t.goal];
    row("Travel", +t.distance_m.toFixed(3)+" m");
    row("Tolerance", mm(t.tolerance_m));
    if (t.payload.length) row("Payload", t.payload.length+" fixed items");
  } else if (kind==="fixture") {
    $("criteria").textContent = "Reach 80% of joint travel under direct effort. The zero-effort run must stay below the target.";
    row("Required travel", t.unit==="m" ? mm(t.threshold) : angle(t.threshold));
    row("Duration","0.30 s");
  } else {
    $("criteria").textContent = t.goal==="hold"?"Keep both relays and the arm still without squeezing the objects.":
      "Lift the requested relay at least 80 mm with both jaws, then release it within 15 mm of the target. Leave the other relay in place.";
    row("Controller","Scripted joint feedback");
    row("Duration","5.30 s");
  }
}
function selectTask(next, saved=null) {
  if (busy) return;
  clearTrial();
  task = next;
  setURL();
  $("subject").value = task.subject;
  $("subject-icon").replaceChildren(icon({mobile:"robot",arm:"arm",fixture:"fixture"}[task.kind]));
  $("tasks").replaceChildren();
  for (const t of scene.tasks.filter(t=>t.subject===task.subject)) {
    const el = button(taskName(t),()=>selectTask(t),t.kind==="fixture"?"fixture":t.kind==="arm"&&t.goal!=="hold"?"transfer":t.goal);
    el.setAttribute("aria-pressed",t===task);
    el.dataset.task=t.id;
    $("tasks").append(el);
  }
  stage.select(task);
  taskDetails(task);
  control = saved?.control ?? (task.kind==="fixture" ? 20 : "reference");
  const controls = $("controls");
  controls.replaceChildren();
  if (task.kind==="fixture") {
    const label = node("label","Direct effort","effort");
    const slider = node("input"), output = node("output");
    slider.type="range"; slider.min=1; slider.max=100; slider.value=control;
    slider.setAttribute("aria-label","Direct effort");
    slider.oninput=()=>{
      clearTrial();
      control=Number(slider.value);
      output.textContent=control+(task.unit==="m"?" N":" N·m");
    };
    slider.oninput();
    label.append(slider,output);
    controls.append(label,node("p","Diagnostic motion of the selected joint. No robot is acting on the fixture."));
  } else if (task.controls.length>1) {
    const options = node("div",null,"options");
    for (const key of task.controls) {
      const label = {reference:task.kind==="arm"?"3 N grip":"Reference",short:"5 cm short",dock:"Dock instead",weak:"0.05 N grip"}[key];
      const el = button(label,()=>{
        clearTrial(); control=key;
        options.querySelectorAll("button").forEach(b=>b.setAttribute("aria-pressed",b===el));
      });
      el.dataset.control=key;
      el.setAttribute("aria-pressed",control===key);
      options.append(el);
    }
    controls.append(node("h3",task.kind==="arm"?"Closing force per jaw":"Controller"),options);
  }
  $("run").disabled = false;
  if (saved) showTrial(saved);
}
$("subject").onchange=()=>selectTask(scene.tasks.find(t=>t.subject===$("subject").value));

function download(data) {
  const href = URL.createObjectURL(new Blob([JSON.stringify(data)],{type:"application/json"}));
  const a=node("a"); a.href=href; a.download=data.scene+"-"+data.task+"-"+data.control+".json";
  a.click(); setTimeout(()=>URL.revokeObjectURL(href),2000);
}
function downloadButton(data) {
  const b=button("",()=>download(data),"download");
  b.className="icon"; b.title="Download trace"; b.setAttribute("aria-label",b.title);
  return b;
}
function describeResult(data) {
  const o=data.outcome;
  if (o.error_m!==undefined) return "Error "+mm(o.error_m)+" · Travel "+mm(o.peak_travel_m);
  if (o.driven_q!==undefined) {
    const unit=o.task.unit==="m"?mm:angle;
    return "Reached "+unit(o.driven_q)+" · Required "+unit(o.task.goal);
  }
  if (o.max_shift_m!==undefined) return "Maximum shift "+mm(o.max_shift_m);
  return (o.failure ? pretty(o.failure)+" · " : "")+"Lift "+mm(o.lift_m)+" · Error "+mm(o.target_error_m);
}
function showTrial(data) {
  trial=data;
  const out=$("outcome");
  out.hidden=false;
  out.className=data.outcome.passed?"":"bad";
  const heading=node("header",data.outcome.passed?"Passed":"Failed");
  heading.append(downloadButton(data));
  out.replaceChildren(heading,node("p",describeResult(data)));
  $("seek").max=Object.values(data.motion)[0].length-1;
  for (const id of ["play","seek","rewind","speed"]) $(id).disabled=false;
  seek(0);
  if (matchMedia("(prefers-reduced-motion: reduce)").matches) seek(+$("seek").max);
  else play();
}
function seek(value) {
  frame=value;
  $("seek").value=frame;
  const tick=frame*trial.stride;
  $("frame").textContent=trial.dt_s ? (tick*trial.dt_s).toFixed(2)+" s" : "Step "+tick+" / "+$("seek").max;
  stage.pose(trial.motion,frame);
}
function pause() {
  playing=false;
  cancelAnimationFrame(animation);
  $("play").replaceChildren(icon("play"));
  $("play").setAttribute("aria-label","Play trial");
}
function play() {
  if (!trial) return;
  if (frame>=+$("seek").max) seek(0);
  playing=true;
  $("play").replaceChildren(icon("pause"));
  $("play").setAttribute("aria-label","Pause playback");
  const start=performance.now(), first=frame;
  // Slow the short joint probe for inspection. Mobile trials have step indices only.
  const interval=Math.max(1000*(trial.dt_s||0)*trial.stride,3000/(+$("seek").max));
  function tick(now) {
    if (!playing) return;
    const next=Math.min(+$("seek").max,first+Math.floor(Math.max(0,now-start)*speed/interval));
    if (frame!==next) seek(next);
    if (frame<+$("seek").max) animation=requestAnimationFrame(tick);
    else pause();
  }
  animation=requestAnimationFrame(tick);
}
function clearTrial() {
  pause(); trial=null; frame=0;
  $("outcome").hidden=true;
  $("seek").value=0; $("frame").textContent="No trial yet";
  for (const id of ["play","seek","rewind","speed"]) $(id).disabled=true;
  stage.pose({},0);
}
$("play").onclick=()=>playing?pause():play();
$("seek").oninput=()=>{pause();seek(+$("seek").value)};
$("rewind").onclick=()=>{pause();seek(0)};
$("speed").onclick=()=>{
  speed=speed===2?0.5:speed*2;
  $("speed").textContent=speed+"×";
  if (playing) {pause();play()}
};
function setBusy(value) {
  busy=value;
  for (const el of document.querySelectorAll("#setup button,#setup input,#subject,#run,#history,#search,#scenes button,.tabs button")) el.disabled=value;
  $("run").setAttribute("aria-busy",value);
  $("run").firstElementChild.replaceChildren(icon(value?"reset":"play"));
  $("run-text").textContent=value?"Running trial…":"Run trial";
}
$("run").onclick=async()=>{
  if (!task||busy) return;
  clearTrial(); setBusy(true);
  message("");
  try {
    const data=await api("/api/trials",{scene:scene.id,task:task.id,control});
    trials.unshift({data,label:taskName(task)});
    $("count").textContent=trials.length;
    showTrial(data);
  } catch(err) {
    $("outcome").hidden=false;
    $("outcome").className="bad";
    $("outcome").replaceChildren(node("header","Trial error"),node("p",err.message));
  } finally {setBusy(false)}
};
$("history").onclick=()=>{
  pause();
  const entries=$("entries");
  entries.replaceChildren();
  if (!trials.length) entries.append(node("p","Run a trial to see its result here."));
  for (const {data,label} of trials) {
    const row=node("div",null,"run-entry");
    const open=button("",()=>{$("trials").close();openScene(data.scene,data.task,data)});
    const text=node("span",pretty(data.scene)+" · "+label);
    text.append(node("small",describeResult(data)));
    const ok=data.outcome.passed;
    open.append(node("span",ok?"Pass":"Fail",ok?"verdict":"verdict fail"),text);
    row.append(open,downloadButton(data));
    entries.append(row);
  }
  $("trials").showModal();
};
$("close-history").onclick=()=>$("trials").close();
async function start() {
  try {
    catalog=await api("/api/scenes");
    $("scene-count").textContent=catalog.length;
    renderLibrary();
    const params=new URLSearchParams(location.search);
    const value=params.get("scene");
    await openScene(catalog.some(r=>r.id===value)?value:catalog[0].id,params.get("task"));
  } catch(err) {
    $("status").className="local lost";
    $("summary").textContent="Workspace unavailable";
    message(err.message,true);
  }
}
start();
