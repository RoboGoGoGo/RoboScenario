"use strict";

// Augment the shared room UI with laundry rover controls. Manual laundry
// inventory and fixture semantics stay in the qualified shared controller.
(() => {
  if (roomKind !== "laundry") return;
  const renderLaundry = render;
  render = function renderLaundryAndRover() {
    renderLaundry();
    if (!scene) return;
    byId("mobile-cleanup-controls").hidden = !scene.robot_view_available;
    byId("robot-view-start").hidden = !scene.robot_view_available || Boolean(robotView);
    byId("robot-view-start").disabled = busy || Boolean(frame) || !scene.runtime_ready;
    byId("robot-view-stop").hidden = !robotView;
    byId("robot-view-controls").hidden = !robotView;
    byId("laundry-metrics").hidden = Boolean(robotView);
    byId("room-scope").hidden = Boolean(robotView);
    byId("robot-assets-note").hidden = !robotView?.material_scope;
    byId("robot-assets-note").textContent = robotView?.material_scope || "";
    byId("robot-mode-base").setAttribute("aria-pressed", String(robotControlMode === "base"));
    byId("robot-mode-arm").setAttribute("aria-pressed", String(robotControlMode === "arm"));
    byId("robot-keyboard-help").textContent = robotControlMode === "base"
      ? "WASD: drive · Q/E: turn · Space: gripper"
      : "WASD: move arm · R/F: up/down · Q/E: rotate · Z/C: roll · T/G: tilt · Space: gripper";
    byId("robot-gripper").textContent = robotGrip > 0 ? "Open gripper" : "Close gripper";
    byId("robot-gripper").disabled = busy;
    byId("robot-grasp-controls").hidden = true;
    byId("robot-grasp").disabled = true;
    byId("robot-wrist-controls").hidden = robotControlMode !== "arm";
    for (const button of document.querySelectorAll("[data-robot-key]")) {
      button.disabled = busy || !robotView;
      if (["KeyR", "KeyF"].includes(button.dataset.robotKey)) button.hidden = robotControlMode !== "arm";
    }
    if (robotView) byId("robot-live-status").textContent = robotView.message;
  };
  byId("robot-view-start").onclick = () => perform(startRobotView, "Opening rover and wrist cameras…");
  byId("robot-view-stop").onclick = () => perform(endRobotView, "Closing robot view…");
  for (const name of ["front", "scene"]) {
    byId("robot-camera-" + name).onclick = () => perform(async () => {
      robotKeys.clear(); sceneOrbitCommand = null; sceneDrag = null;
      robotView = await request(`${robotViewEndpoint}/${robotView.session}`, {primary_camera:name});
    }, "Switching robot camera…");
  }
  for (const mode of ["base", "arm"]) {
    byId("robot-mode-" + mode).onclick = () => { robotControlMode = mode; robotKeys.clear(); render(); };
  }
  byId("robot-gripper").onclick = () => { robotGrip *= -1; render(); };
  byId("robot-reset").onclick = () => perform(async () => {
    robotKeys.clear(); robotGrip = -1;
    robotView = await request(`${robotViewEndpoint}/${robotView.session}`, {action:"reset"});
    robotViewLoop();
  }, "Resetting robot and room…");
  for (const button of document.querySelectorAll("[data-robot-key]")) {
    button.onpointerdown = event => {
      if (!robotView) return;
      event.preventDefault(); button.setPointerCapture(event.pointerId); robotKeys.add(button.dataset.robotKey);
    };
    for (const event of ["pointerup", "pointercancel", "lostpointercapture"]) {
      button.addEventListener(event, () => robotKeys.delete(button.dataset.robotKey));
    }
  }
  if (scene) render();
})();
