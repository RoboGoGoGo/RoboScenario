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

  function close(restoreFocus = true) {
    if (menu.hidden) return;
    menu.hidden = true;
    camera.controls.enabled = camera.enabled;
    if (restoreFocus) origin?.focus({preventScroll: true});
  }

  function items() { return [...menu.querySelectorAll('button:not(:disabled)')]; }

  function open(x, y, source = camera.surface) {
    if (!camera.viewer.ready) return;
    camera.stopMotion();
    clearTimeout(camera.syncTimer);
    origin = source;
    menu.replaceChildren();
    const title = document.createElement('div');
    title.className = 'menu-title';
    title.textContent = 'Scene view';
    menu.append(title);
    function action(label, run, disabled = false) {
      const button = document.createElement('button');
      button.type = 'button'; button.setAttribute('role', 'menuitem'); button.textContent = label;
      button.disabled = disabled; button.tabIndex = -1;
      button.onclick = () => { close(); run(); };
      menu.append(button);
    }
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
    if (!menu.contains(event.target)) close(false);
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
  return {element: menu, open, close};
}
