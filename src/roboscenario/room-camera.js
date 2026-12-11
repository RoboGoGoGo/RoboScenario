import * as THREE from 'three';
import {OrbitControls} from 'three/addons/controls/OrbitControls.js';
import {attachRoomContextMenu} from './room-context-menu.js';

const image = document.querySelector('#frame');
const wrap = document.querySelector('#frame-wrap');
const tools = document.querySelector('.camera-tools');
let camera;

class RoomCamera {
  constructor(viewer) {
    this.viewer = viewer;
    this.view = viewer.cameras.primary;
    this.dirty = false;
    this.revision = 0;
    this.pointerStart = new Map();
    this.dragged = false;
    this.surface = document.createElement('div');
    this.surface.className = 'room-camera-surface';
    this.surface.tabIndex = 0;
    this.surface.setAttribute('role', 'region');
    this.surface.setAttribute('aria-label', 'Room camera');
    this.surface.title = 'Drag to orbit. Scroll or pinch to zoom. Right-drag to pan.';
    Object.assign(this.surface.style, {
      position: 'absolute', inset: '0', zIndex: '2', cursor: 'grab', touchAction: 'none',
    });
    wrap.style.position = 'relative';
    wrap.append(this.surface);
    image.draggable = false;

    this.surface.addEventListener('pointerdown', event => {
      const wrist = document.querySelector('#wrist-panel');
      const r = wrist?.getBoundingClientRect();
      if (!this.enabled || r && !wrist.hidden && event.clientX >= r.left && event.clientX <= r.right
          && event.clientY >= r.top && event.clientY <= r.bottom) {
        event.stopImmediatePropagation();
        return;
      }
      if (!this.pointerStart.size) this.dragged = false;
      this.pointerStart.set(event.pointerId, [event.clientX, event.clientY]);
      if (this.pointerStart.size > 1) this.dragged = true;
      this.surface.style.cursor = 'grabbing';
    }, true);
    this.surface.addEventListener('pointermove', event => {
      const start = this.pointerStart.get(event.pointerId);
      if (start && Math.hypot(event.clientX - start[0], event.clientY - start[1]) > 5) {
        this.dragged = true;
      }
    }, true);
    for (const type of ['pointerup', 'pointercancel', 'lostpointercapture']) {
      this.surface.addEventListener(type, event => {
        this.pointerStart.delete(event.pointerId);
        if (!this.pointerStart.size) this.surface.style.cursor = 'grab';
      });
    }

    this.controls = new OrbitControls(this.view, this.surface);
    Object.assign(this.controls, {
      enableDamping: true, dampingFactor: .16, rotateSpeed: .55, zoomSpeed: .75,
      panSpeed: .7, minDistance: .3, maxDistance: 12,
      minPolarAngle: THREE.MathUtils.degToRad(5),
      maxPolarAngle: THREE.MathUtils.degToRad(88),
    });
    this.controls.addEventListener('change', () => {
      if (this.initializing) return;
      this.dirty = true;
      this.revision++;
      viewer.schedule();
      this.queueSync();
    });
    this.surface.addEventListener('click', event => {
      if (!this.enabled || this.dragged || event.button !== 0) return;
      this.pickPose = this.pose();
      image.onclick?.call(image, event);
    });
    this.surface.addEventListener('keydown', event => {
      const key = {ArrowLeft: 'left', ArrowRight: 'right', ArrowUp: 'up', ArrowDown: 'down',
        '+': 'near', '=': 'near', '-': 'far'}[event.key];
      if (key) {
        event.preventDefault();
        event.stopPropagation();
        this.nudge(key);
      } else if (event.key === 'Home') {
        event.preventDefault();
        this.reset();
      }
    });

    this.hint = document.createElement('small');
    this.gestureHint = matchMedia('(pointer: coarse)').matches
      ? 'Drag to orbit · Pinch to zoom' : 'Drag to orbit · Scroll to zoom';
    this.hint.textContent = this.gestureHint;
    this.resetButton = document.createElement('button');
    this.resetButton.type = 'button';
    this.resetButton.className = 'quiet-button';
    this.resetButton.textContent = 'Reset view';
    this.resetButton.onclick = () => this.reset();
    tools.append(this.resetButton, this.hint);

    const update = viewer.update.bind(viewer);
    viewer.update = frame => {
      const retained = this.dirty && !this.resetNext ? this.capture() : null;
      update(frame);
      this.configure(frame, retained);
    };
    const draw = viewer.draw.bind(viewer);
    viewer.draw = () => {
      if (this.enabled) {
        this.controls.update();
        this.constrain();
      }
      draw();
    };
    const hide = viewer.hide.bind(viewer);
    viewer.hide = () => { this.contextMenu?.close(false); this.setEnabled(false); hide(); };
    this.contextMenu = attachRoomContextMenu(this);
    if (viewer.frame) this.configure(viewer.frame, null);
  }

  setEnabled(enabled) {
    this.enabled = enabled;
    this.controls.enabled = enabled;
    this.surface.hidden = !enabled;
    this.hint.textContent = this.mode === 'robot:front' ? 'Choose External scene to orbit.' : this.gestureHint;
    this.hint.hidden = !enabled && this.mode !== 'robot:front';
    this.resetButton.hidden = !enabled;
    if (!enabled) clearTimeout(this.syncTimer);
    if (enabled || this.mode === 'robot:front') {
      for (const button of document.querySelectorAll('[data-camera]')) button.disabled = !enabled;
    }
  }

  configure(frame, retained) {
    const mode = robotView ? `robot:${robotView.primary_camera}` : 'room';
    const enabled = mode !== 'robot:front' && !frame.rendering;
    const changed = this.mode !== mode || this.resetNext;
    this.mode = mode;
    this.setEnabled(enabled);
    if (!enabled) { this.dirty = false; return; }
    const key = frame.pbr_primary_key || (frame.primary_camera === 'front' ? 'front' : 'scene');
    const pose = frame.pbr_projections[key];
    this.view.fov = THREE.MathUtils.radToDeg(2 * Math.atan(
      (pose.frustum_m.top - pose.frustum_m.bottom) / (2 * pose.near_clip_m)));
    this.view.aspect = pose.aspect;
    this.initializing = true;
    if (retained && !changed) this.restore(retained);
    else {
      this.dirty = false;
      this.controls.target.copy(this.target(frame));
      this.controls.update();
      this.constrain();
      this.home = this.capture();
    }
    this.initializing = false;
    this.resetNext = false;
  }

  target(frame) {
    const selected = !frame.pbr_preview && (frame.selected || frame.selected_fixture);
    const object = selected && this.viewer.root.getObjectByName(selected);
    if (object) return new THREE.Box3().setFromObject(object).getCenter(new THREE.Vector3());
    const forward = this.view.getWorldDirection(new THREE.Vector3());
    const distance = forward.y < -.15 ? (.8 - this.view.position.y) / forward.y : 2;
    return this.view.position.clone().addScaledVector(forward, Math.max(.5, distance));
  }

  bounds() {
    const floor = this.viewer.root.getObjectByName('floor') || this.viewer.root.getObjectByName('room_floor');
    const ceiling = this.viewer.root.getObjectByName('interior_ceiling') || this.viewer.root.getObjectByName('laundry_ceiling');
    if (!floor || !ceiling) return null;
    const low = new THREE.Box3().setFromObject(floor), high = new THREE.Box3().setFromObject(ceiling);
    return new THREE.Box3(new THREE.Vector3(low.min.x + .1, low.max.y + .15, low.min.z + .1),
      new THREE.Vector3(low.max.x - .1,
        Math.min(high.min.y - .07, roomKind === 'laundry' ? 2.56 : 2.78), low.max.z - .1));
  }

  constrain() {
    const box = this.bounds();
    if (!box) return;
    const targetBox = box.clone();
    targetBox.min.x += .35; targetBox.min.z += .35;
    targetBox.max.x -= .35; targetBox.max.z -= .35;
    targetBox.min.y -= .12; targetBox.max.y -= .35;
    targetBox.clampPoint(this.controls.target, this.controls.target);
    const offset = this.view.position.clone().sub(this.controls.target);
    let fraction = 1;
    for (const axis of ['x', 'y', 'z']) {
      if (Math.abs(offset[axis]) < 1e-9) continue;
      const edge = offset[axis] > 0 ? box.max[axis] : box.min[axis];
      fraction = Math.min(fraction, (edge - this.controls.target[axis]) / offset[axis]);
    }
    this.view.position.copy(this.controls.target).addScaledVector(offset, Math.max(0, fraction));
    box.clampPoint(this.view.position, this.view.position);
    offset.copy(this.view.position).sub(this.controls.target);
    if (offset.length() < .3) this.view.position.copy(this.controls.target).add(offset.setLength(.3));
    this.view.lookAt(this.controls.target);
    this.view.updateMatrixWorld();
  }

  capture() {
    return {position: this.view.position.clone(), target: this.controls.target.clone(),
      quaternion: this.view.quaternion.clone(), projection: this.view.projectionMatrix.clone()};
  }

  restore(saved) {
    this.view.position.copy(saved.position);
    this.view.quaternion.copy(saved.quaternion);
    this.view.projectionMatrix.copy(saved.projection);
    this.view.projectionMatrixInverse.copy(saved.projection).invert();
    this.controls.target.copy(saved.target);
    this.view.updateMatrixWorld();
  }

  reset() {
    if (!this.enabled || !this.home) return;
    this.initializing = true;
    this.controls.enableDamping = false;
    this.controls.update();
    this.restore(this.home);
    this.controls.update();
    this.controls.enableDamping = true;
    this.initializing = false;
    this.dirty = true;
    this.revision++;
    this.viewer.schedule();
    this.queueSync();
  }

  nudge(direction) {
    if (!this.enabled) return;
    const offset = this.view.position.clone().sub(this.controls.target);
    const sphere = new THREE.Spherical().setFromVector3(offset);
    if (direction === 'left') sphere.theta -= .12;
    if (direction === 'right') sphere.theta += .12;
    if (direction === 'up') sphere.phi -= .09;
    if (direction === 'down') sphere.phi += .09;
    if (direction === 'near') sphere.radius *= .88;
    if (direction === 'far') sphere.radius *= 1.14;
    this.view.position.copy(this.controls.target).add(offset.setFromSpherical(sphere));
    this.controls.update();
    this.constrain();
    this.dirty = true;
    this.revision++;
    this.viewer.schedule();
    this.queueSync();
  }

  pose() {
    this.constrain();
    const target = this.controls.target, offset = this.view.position.clone().sub(target);
    return {
      target: [target.x, -target.z, target.y], distance: offset.length(),
      azimuth: THREE.MathUtils.radToDeg(Math.atan2(-offset.z, offset.x)) + 180,
      elevation: THREE.MathUtils.clamp(
        -THREE.MathUtils.radToDeg(Math.atan2(offset.y, Math.hypot(offset.x, offset.z))), -85, -2),
      fovy: this.view.fov,
    };
  }

  queueSync() {
    clearTimeout(this.syncTimer);
    this.syncTimer = setTimeout(() => {
      if (this.enabled && !busy && frame?.continuous_scene_camera && !robotView) {
        this.sync().catch(error => message(error.message, true));
      }
    }, 180);
  }

  async sync(pose = null) {
    clearTimeout(this.syncTimer);
    if ((!this.dirty || this.syncedRevision === this.revision) && !pose
        || !frame?.continuous_scene_camera || robotView) return;
    if (this.syncing) await this.syncing;
    this.stopMotion();
    const session = frame.session, revision = this.revision;
    this.syncing = request(`/api/${roomKind}/camera/${session}`, pose || this.pose()).then(next => {
      if (frame?.session === session) frame = next;
      if (revision === this.revision) this.syncedRevision = revision;
    });
    try { await this.syncing; } finally { this.syncing = null; }
  }

  stopMotion() {
    const current = this.capture();
    this.initializing = true;
    this.controls.enableDamping = false;
    this.controls.update();
    this.restore(current);
    this.controls.update();
    this.controls.enableDamping = true;
    this.initializing = false;
    this.viewer.schedule();
  }
}

const nativeSend = send;
send = async function sendWithCamera(body) {
  if (!camera) return nativeSend(body);
  if ('focus' in body || 'view' in body || 'object' in body || body.action === 'reset') {
    camera.resetNext = true;
  } else {
    await start();
    await camera.sync('point' in body ? camera.pickPose : null);
  }
  camera.pickPose = null;
  return nativeSend(body);
};

for (const selector of ['#camera-choices', '#asset-list', '#fixture-list']) {
  document.querySelector(selector)?.addEventListener('click', () => {
    if (camera) camera.resetNext = true;
  }, true);
}
tools.addEventListener('click', event => {
  const button = event.target.closest('[data-camera]');
  if (!button || !camera?.enabled) return;
  event.preventDefault();
  event.stopImmediatePropagation();
  camera.nudge(button.dataset.camera);
}, true);

let viewer = window.workspacePBR;
Object.defineProperty(window, 'workspacePBR', {
  configurable: true,
  get: () => viewer,
  set(value) {
    viewer = value;
    if (value && camera?.viewer !== value) camera = new RoomCamera(value);
    window.roomCamera = camera;
  },
});
if (viewer) window.workspacePBR = viewer;
