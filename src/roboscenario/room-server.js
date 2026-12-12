"use strict";

// The server owns rendering and picking. This client sends bounded camera/control
// requests and displays the existing JPEG camera feeds; no scene loader or WebGL.
(() => {
  const image = byId("frame"), wrap = byId("frame-wrap"), tools = document.querySelector(".camera-tools");
  if (!image || !tools) return;
  let desired, home, mode, timer, inFlight, revision = 0, sent = 0, dragged = false;
  const pointers = new Map();
  const copy = value => JSON.parse(JSON.stringify(value));
  const active = () => robotView || frame;
  const enabled = () => Boolean(active()?.server_camera && !busy && !active()?.rendering && (!robotView || robotView.primary_camera === "scene"));
  const clamp = (value, low, high) => Math.max(low, Math.min(high, value));
  const device = document.createElement("small");
  device.hidden = true;
  document.querySelector("figcaption")?.append(device);
  const hint = document.createElement("small");
  hint.textContent = "Drag to orbit · Scroll to zoom · Right-drag to pan";
  const reset = document.createElement("button");
  reset.type = "button"; reset.className = "quiet-button"; reset.textContent = "Reset view";
  tools.append(reset, hint);
  image.draggable = false; image.style.touchAction = "none"; image.tabIndex = 0;
  image.setAttribute("aria-label", "Server-rendered room camera");
  // Avoid a second expensive path-traced request for the common Save action.
  const save = byId("detail-snapshot");
  save.textContent = "Save snapshot";
  save.title = "Save the current server-rendered view";
  save.addEventListener("click", event => {
    event.preventDefault(); event.stopImmediatePropagation();
    if (!image.src || image.hidden) return;
    const link = document.createElement("a");
    link.href = image.src; link.download = `${roomKind}-server-view.jpg`; link.click();
  }, true);

  function synchronize(next) {
    const nextMode = next ? `${Boolean(robotView)}:${next.session}:${next.primary_camera || next.view}` : null;
    if (nextMode !== mode) {
      mode = nextMode; desired = next?.server_camera && copy(next.server_camera);
      home = desired && copy(desired); revision = sent = 0; clearTimeout(timer); timer = undefined;
    } else if (next?.server_camera && revision === sent && !pointers.size && !inFlight) {
      desired = copy(next.server_camera);
    }
    const info = next?.server_rendering;
    device.hidden = !info;
    device.textContent = info?.hardware_accelerated === true
      ? "Server GPU · " + info.renderer
      : info?.backend === "osmesa" ? "Server CPU" : "Server renderer unverified";
    reset.disabled = !enabled(); hint.hidden = !next?.server_rendering;
    image.style.cursor = enabled() ? "grab" : "default";
  }
  const nativeRender = render;
  render = function renderServerRoom() {
    nativeRender(); synchronize(active());
    save.hidden=image.hidden || !image.src; save.disabled=busy;
  };

  async function flush() {
    clearTimeout(timer); timer = undefined;
    if (inFlight) await inFlight;
    if (!desired || revision === sent || !active()?.session) return;
    const current = active(), session = current.session, robot = Boolean(robotView), version = revision;
    const value = copy(desired);
    inFlight = request(robot ? `${robotViewEndpoint}/${session}` : `/api/${roomKind}/camera/${session}`,
      robot ? {camera_pose:value} : value).then(next => {
      if ((robot ? robotView : frame)?.session !== session) return;
      if (robot) robotView = next; else frame = next;
      sent = version;
      render();
    });
    try { await inFlight; }
    catch (error) { sent=revision; desired=active()?.server_camera && copy(active().server_camera); throw error; }
    finally { inFlight = null; }
    synchronize(active());
    if (revision !== sent) queue();
    else if (movingDoor()) scheduleManualFrame();
  }
  function queue() {
    if (timer !== undefined || inFlight) return;
    timer = setTimeout(() => {
      timer = undefined;
      if (!busy && !inFlight && !manualPoll) flush().catch(error => message(error.message, true));
      else if (revision !== sent) queue();
    }, 16);
  }
  function changed() { revision++; queue(); }
  function pan(dx, dy) {
    const angle = (desired.azimuth - 180) * Math.PI / 180;
    const scale = desired.distance / Math.max(180, image.clientHeight);
    desired.target[0] = clamp(desired.target[0] - Math.sin(angle) * dx * scale, -11, 11);
    desired.target[1] = clamp(desired.target[1] + Math.cos(angle) * dx * scale, -11, 11);
    desired.target[2] = clamp(desired.target[2] + dy * scale, .05, 2.6);
  }
  function pointerState() {
    const values = [...pointers.values()];
    return {x:values.reduce((sum,p) => sum+p.x,0)/values.length,
      y:values.reduce((sum,p) => sum+p.y,0)/values.length,
      span:values.length===2 ? Math.hypot(values[0].x-values[1].x,values[0].y-values[1].y) : 0};
  }
  // Replace the older discrete robot drag handlers to avoid sending both paths.
  image.onpointerdown = image.onpointermove = null;
  image.addEventListener("pointerdown", event => {
    if (!enabled()) return;
    event.stopImmediatePropagation();
    if (!pointers.size) dragged = false;
    pointers.set(event.pointerId, {x:event.clientX,y:event.clientY,button:event.button});
    image.setPointerCapture(event.pointerId);
    if (event.pointerType === "touch" || event.button !== 0) event.preventDefault();
  }, true);
  image.addEventListener("pointermove", event => {
    if (!enabled() || !pointers.has(event.pointerId)) return;
    event.stopImmediatePropagation();
    const previous = pointerState(), pointer = pointers.get(event.pointerId);
    pointers.set(event.pointerId, {...pointer,x:event.clientX,y:event.clientY});
    const current = pointerState(), dx=current.x-previous.x, dy=current.y-previous.y;
    if (Math.abs(dx)+Math.abs(dy)<.5) return;
    dragged = true;
    if (pointers.size>1 || pointer.button===2 || event.shiftKey) pan(dx,dy);
    else {
      desired.azimuth = clamp(desired.azimuth+dx*.3,-35900,35900);
      desired.elevation = clamp(desired.elevation+dy*.2,-85,-2);
    }
    if (pointers.size===2 && current.span>5 && previous.span>5) desired.distance=clamp(desired.distance*previous.span/current.span,.3,12);
    changed();
  }, true);
  for (const name of ["pointerup","pointercancel","lostpointercapture"]) image.addEventListener(name,event => pointers.delete(event.pointerId));
  image.addEventListener("wheel", event => {
    if (!enabled()) return;
    event.preventDefault(); event.stopImmediatePropagation();
    desired.distance=clamp(desired.distance*Math.exp(clamp(event.deltaY,-200,200)*.002),.3,12); changed();
  }, {passive:false,capture:true});
  image.addEventListener("click", event => {
    if (dragged || inFlight || revision!==sent) {event.preventDefault();event.stopImmediatePropagation();dragged=false;}
  },true);
  image.addEventListener("contextmenu", event => {
    event.preventDefault();
    // Physical object actions continue through the server-backed Assets controls.
    if (!dragged) byId("assets-tab").click();
  });
  reset.onclick = () => { if (enabled() && home) {desired=copy(home);changed();} };
  tools.addEventListener("click",event => {
    const button=event.target.closest("[data-camera]");
    if (!button || !enabled()) return;
    event.preventDefault();event.stopImmediatePropagation();
    const action=button.dataset.camera;
    if (action==="left") desired.azimuth-=12;
    if (action==="right") desired.azimuth+=12;
    if (action==="up") desired.elevation=clamp(desired.elevation-8,-85,-2);
    if (action==="down") desired.elevation=clamp(desired.elevation+8,-85,-2);
    if (action==="near") desired.distance=clamp(desired.distance*.85,.3,12);
    if (action==="far") desired.distance=clamp(desired.distance*1.15,.3,12);
    changed();
  },true);
  image.addEventListener("keydown",event => {
    if (!enabled()) return;
    const action={ArrowLeft:"left",ArrowRight:"right",ArrowUp:"up",ArrowDown:"down","+":"near","=":"near","-":"far"}[event.key];
    if (action) {event.preventDefault();document.querySelector(`[data-camera="${action}"]`)?.click();}
    if (event.key==="Home") {event.preventDefault();reset.click();}
  });
  // The native worker advances the door on each frame request. Allow only
  // one pending poll and request the next sample without an extra idle delay.
  const nativeSchedule = scheduleManualFrame;
  function movingDoor() {
    return roomKind === "laundry" && frame?.simulation_running &&
      (frame.fixture_motions?.some(name => name === "washer" || name === "dryer") ||
       frame.pending_appliance_doors?.length);
  }
  scheduleManualFrame = function scheduleServerFrame() {
    if (!movingDoor()) return nativeSchedule();
    clearTimeout(manualTimer);
    if (busy || manualPoll || robotView || inFlight) return;
    const session = frame.session;
    manualTimer = setTimeout(async () => {
      if (busy || manualPoll || robotView || inFlight || frame?.session !== session || !movingDoor()) return;
      manualPoll = request(`${endpoint}/${session}`, {action:"frame"});
      try {
        const next = await manualPoll;
        if (frame?.session !== session) return;
        const previous = frame.message;
        frame = next;
        if (!busy && next.message && next.message !== previous) message(next.message);
      } catch (error) {
        if (frame?.session === session) {
          frame = null;
          message(error.message, true);
        }
      } finally {
        manualPoll = null;
        render();
      }
    }, 0);
  };
  const nativeSend=send;
  send=async function sendServerRoom(body) {await flush();return nativeSend(body);};
  const nativeRobotLoop=robotViewLoop;
  robotViewLoop=async function serverRobotLoop() {
    if (inFlight || revision!==sent && desired) {robotViewTimer=setTimeout(robotViewLoop,120);return;}
    return nativeRobotLoop();
  };
  window.serverRoomViewer={flush, get camera(){return desired && copy(desired);}, renderingLocation:"server"};
  render();
})();
