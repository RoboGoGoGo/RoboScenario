import * as THREE from 'three';

export function attachRoomContextMenu(camera) {
  const menu = document.createElement('div');
  menu.className = 'room-context-menu';
  menu.setAttribute('role', 'menu');
  menu.setAttribute('aria-label', 'Room actions');
  menu.hidden = true;
  Object.assign(menu.style, {
    position: 'fixed', zIndex: '100', minWidth: '190px', maxWidth: 'min(280px, calc(100vw - 16px))',
    maxHeight: 'calc(100dvh - 16px)', overflowY: 'auto', padding: '5px',
    border: '1px solid var(--rs-border)', borderRadius: '8px',
    background: 'var(--rs-paper, #fff)', boxShadow: '0 8px 28px #18252c33',
  });
  const style = document.createElement('style');
  style.textContent = `
    .room-context-menu button { display:block; width:100%; text-align:left; border:0;
      border-radius:4px; padding:8px 10px; background:transparent; color:inherit; font:inherit; }
    .room-context-menu button:hover, .room-context-menu button:focus-visible {
      background:var(--rs-sagelt, #e6eee4); outline:2px solid var(--rs-sage, #486750); outline-offset:-2px; }
    .room-context-menu button:disabled { opacity:.45; cursor:default; }
    .room-context-menu [role=separator] { border-top:1px solid var(--rs-border); margin:4px 0; }
    .room-context-menu .menu-title { padding:6px 10px; font-weight:600; font-size:12px; color:var(--rs-muted); }
  `;
  document.head.append(style);
  document.body.append(menu);
  const wrap = document.querySelector('#frame-wrap');
  let origin, right, touch, timer, lastPointerMenu = -Infinity, ignoreClick = false;
  const scrollPositions = new Map();

  function close(restoreFocus = true) {
    if (menu.hidden) return;
    menu.hidden = true;
    camera.controls.enabled = camera.enabled;
    if (restoreFocus) origin?.focus({preventScroll: true});
  }

  function items() { return [...menu.querySelectorAll('button:not(:disabled)')]; }

  function hitAt(x, y) {
    if (!camera.viewer.root || !camera.view) return {};
    const image = document.querySelector('#frame') || camera.surface;
    const r = image.getBoundingClientRect(), aspect = camera.view.nativeAspect || camera.view.aspect;
    let left = r.left, top = r.top, width = r.width, height = r.height;
    if (width / height > aspect) { width = height * aspect; left += (r.width - width) / 2; }
    else { height = width / aspect; top += (r.height - height) / 2; }
    if (x < left || x > left + width || y < top || y > top + height) return {};
    camera.view.updateMatrixWorld();
    camera.viewer.root.updateMatrixWorld(true);
    const ray = new THREE.Raycaster();
    ray.setFromCamera(new THREE.Vector2((x - left) / width * 2 - 1, 1 - (y - top) / height * 2), camera.view);
    const byName = new Map(entries().map(item => [item.id, item]));
    for (const hit of ray.intersectObject(camera.viewer.root, true)) {
      let visible = true;
      for (let node = hit.object; node; node = node.parent) if (!node.visible) visible = false;
      if (!visible) continue;
      for (let node = hit.object; node; node = node.parent) {
        const item = byName.get(node.name);
        if (item) return {item, node, point: hit.point};
      }
      return {point: hit.point};
    }
    return {};
  }

  function choose(item) {
    if (!item || busy || frame?.held && frame.held !== item.id) return false;
    selected = item;
    saveSelection();
    render();
    return true;
  }

  function focus(context) {
    if (!camera.enabled) return;
    const box = context.node && new THREE.Box3().setFromObject(context.node);
    const point = box ? box.getCenter(new THREE.Vector3()) : context.point;
    if (!point) {
      camera.resetNext = true;
      document.querySelector('#asset-focus')?.click();
      return;
    }
    camera.stopMotion();
    const offset = camera.view.position.clone().sub(camera.controls.target).normalize();
    let distance = camera.view.position.distanceTo(point);
    if (box) {
      const size = box.getSize(new THREE.Vector3());
      const fov = THREE.MathUtils.degToRad(camera.view.fov);
      distance = Math.max(.6, Math.max(size.y, size.x / camera.view.aspect, size.z) / (2 * Math.tan(fov / 2)) * 1.4);
    }
    camera.controls.target.copy(point);
    camera.view.position.copy(point).addScaledVector(offset, distance);
    camera.controls.update(); camera.constrain();
    camera.dirty = true; camera.revision++;
    camera.viewer.schedule(); camera.queueSync();
  }

  function open(x, y, source = camera.surface, item = null) {
    if (!camera.viewer.ready) return;
    camera.stopMotion();
    clearTimeout(camera.syncTimer);
    origin = source;
    menu.replaceChildren();
    const title = document.createElement('div');
    title.className = 'menu-title';
    const context = item ? {item, node: camera.viewer.root?.getObjectByName(item.id)} : hitAt(x, y);
    const chosen = choose(context.item);
    if (item) origin = [...document.querySelectorAll('[data-asset]')].find(row => row.dataset.asset === item.id) || source;
    title.textContent = context.item?.name || 'Scene view';
    menu.append(title);
    function action(label, run, disabled = false) {
      const button = document.createElement('button');
      button.type = 'button'; button.setAttribute('role', 'menuitem'); button.textContent = label;
      button.disabled = disabled; button.tabIndex = -1;
      button.onclick = () => { close(); run(); };
      menu.append(button);
    }
    function separator() {
      const line = document.createElement('div'); line.setAttribute('role', 'separator'); menu.append(line);
    }
    let physicalActions = 0;
    if (chosen || frame?.held && selected?.id === frame.held) {
      const intended = selected.id;
      for (const id of ['asset-pick', 'asset-place', 'asset-drop', 'asset-open', 'asset-close', 'asset-put-away']) {
        if (!chosen && !['asset-place', 'asset-drop'].includes(id)) continue;
        const control = document.querySelector('#' + id);
        if (!control || control.hidden) continue;
        const label = chosen ? control.textContent.trim() : id === 'asset-place' ? 'Place held item' : 'Drop held item';
        action(label, () => {
          if (!busy && !robotActive() && selected?.id === intended && !control.hidden && !control.disabled) control.click();
        }, busy || control.disabled || robotActive());
        physicalActions++;
      }
    }
    if (physicalActions) separator();
    if (context.node || context.point || context.item) action(context.item ? 'Focus' : 'Focus here', () => focus(context), !camera.enabled);
    if (context.item) action('Inspect', () => {
      if (!choose(context.item)) return;
      tab('assets-tab');
      const detail = document.querySelector('#asset-detail');
      detail.tabIndex = -1; detail.scrollIntoView({block: 'nearest'}); detail.focus({preventScroll: true});
    }, !chosen);
    if (context.item || context.point) separator();
    action('Reset view', () => camera.reset(), !camera.enabled);
    action('Save snapshot', () => camera.viewer.download());
    if (!camera.enabled && robotView?.primary_camera === 'front') {
      action('External scene', () => document.querySelector('#robot-camera-scene').click(), busy);
    }
    menu.hidden = false;
    const r = menu.getBoundingClientRect();
    menu.style.left = Math.max(8, Math.min(x, innerWidth - r.width - 8)) + 'px';
    menu.style.top = Math.max(8, Math.min(y, innerHeight - r.height - 8)) + 'px';
    camera.controls.enabled = false;
    scrollPositions.clear();
    for (let node = origin; node; node = node.parentElement) scrollPositions.set(node, [node.scrollLeft, node.scrollTop]);
    const page = document.scrollingElement;
    if (page) scrollPositions.set(page, [page.scrollLeft, page.scrollTop]);
    const first = items()[0];
    if (first) { first.tabIndex = 0; first.focus({preventScroll: true}); }
  }

  menu.addEventListener('keydown', event => {
    event.stopPropagation();
    if (event.key === 'Escape' || event.key === 'Tab') {
      if (event.key === 'Escape') event.preventDefault();
      close(); return;
    }
    const options = items();
    let index = options.indexOf(document.activeElement);
    if (event.key === 'ArrowDown') index = (index + 1) % options.length;
    else if (event.key === 'ArrowUp') index = (index - 1 + options.length) % options.length;
    else if (event.key === 'Home') index = 0;
    else if (event.key === 'End') index = options.length - 1;
    else return;
    event.preventDefault();
    for (const item of options) item.tabIndex = -1;
    if (options[index]) { options[index].tabIndex = 0; options[index].focus(); }
  });
  document.addEventListener('pointerdown', event => {
    ignoreClick = false;
    if (!menu.hidden && !menu.contains(event.target)) close(false);
  }, true);
  document.addEventListener('click', event => {
    if (ignoreClick) { event.preventDefault(); event.stopImmediatePropagation(); ignoreClick = false; }
  }, true);
  for (const type of ['resize', 'blur']) window.addEventListener(type, () => close(false));
  document.addEventListener('scroll', event => {
    if (menu.contains(event.target)) return;
    const target = event.target === document ? document.scrollingElement : event.target;
    const previous = scrollPositions.get(target);
    if (!previous || target.scrollLeft !== previous[0] || target.scrollTop !== previous[1]) close(false);
  }, true);

  wrap.addEventListener('pointerdown', event => {
    if (event.button === 2 || event.button === 0 && event.ctrlKey) {
      right = {id: event.pointerId, x: event.clientX, y: event.clientY, moved: false};
    }
    clearTimeout(timer);
    if (event.pointerType !== 'touch' || !event.isPrimary) return;
    touch = {id: event.pointerId, x: event.clientX, y: event.clientY};
    timer = setTimeout(() => {
      camera.surface.dispatchEvent(new PointerEvent('pointercancel', {
        pointerId: touch.id, pointerType: 'touch', bubbles: true,
      }));
      camera.dragged = true;
      ignoreClick = true;
      lastPointerMenu = performance.now();
      open(touch.x, touch.y);
    }, 550);
  }, true);
  wrap.addEventListener('pointermove', event => {
    if (right?.id === event.pointerId && Math.hypot(event.clientX - right.x, event.clientY - right.y) > 5) right.moved = true;
    if (touch?.id === event.pointerId && Math.hypot(event.clientX - touch.x, event.clientY - touch.y) > 7) clearTimeout(timer);
  }, true);
  wrap.addEventListener('pointerup', event => {
    clearTimeout(timer);
    if (right?.id !== event.pointerId) return;
    const click = right;
    right = null;
    lastPointerMenu = performance.now();
    if (!click.moved) queueMicrotask(() => open(click.x, click.y));
  }, true);
  wrap.addEventListener('pointercancel', () => { clearTimeout(timer); right = null; }, true);
  wrap.addEventListener('wheel', () => close(false), true);
  wrap.addEventListener('click', event => {
    if (event.ctrlKey) { event.preventDefault(); event.stopImmediatePropagation(); }
  }, true);
  wrap.addEventListener('contextmenu', event => {
    event.preventDefault(); event.stopPropagation();
    if (right || performance.now() - lastPointerMenu < 250) return;
    open(event.clientX, event.clientY);
  }, true);
  wrap.addEventListener('keydown', event => {
    if (event.key !== 'ContextMenu' && !(event.shiftKey && event.key === 'F10')) return;
    event.preventDefault(); event.stopPropagation();
    const r = camera.surface.getBoundingClientRect();
    open(r.x + r.width / 2, r.y + r.height / 2);
  }, true);
  for (const id of ['asset-list', 'fixture-list']) {
    const list = document.querySelector('#' + id);
    if (!list) continue;
    function openRow(event) {
      const row = event.target.closest('[data-asset]');
      if (!row) return;
      const item = entries().find(item => item.id === row.dataset.asset);
      if (!item) return;
      event.preventDefault(); event.stopPropagation();
      const r = row.getBoundingClientRect();
      open(event.clientX || r.left + r.width / 2, event.clientY || r.top + r.height / 2, row, item);
    }
    list.addEventListener('contextmenu', openRow);
    list.addEventListener('keydown', event => {
      if (event.key === 'ContextMenu' || event.shiftKey && event.key === 'F10') openRow(event);
    });
  }
  return {element: menu, open, close};
}
