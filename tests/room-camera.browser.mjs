import assert from 'node:assert/strict';
import {mkdir, writeFile} from 'node:fs/promises';

const {chromium} = await import(process.env.ROBOSCENARIO_PLAYWRIGHT_MODULE || 'playwright');
const base = process.env.ROBOSCENARIO_TEST_URL;
const output = process.env.ROBOSCENARIO_TEST_OUTPUT || 'runs/room-camera-browser';
assert(base);
await mkdir(output, {recursive: true});
const browser = await chromium.launch({headless: true,
  executablePath: process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE,
  args: ['--no-sandbox', '--disable-dev-shm-usage', '--enable-unsafe-swiftshader', '--use-angle=swiftshader'],
});
const results = [];
let page, session;
try {
  page = await browser.newPage({viewport: {width: 1440, height: 1000}, hasTouch: true});
  page.setDefaultTimeout(180000);
  const errors = [], posts = [];
  page.on('pageerror', error => {errors.push(error.message); console.error('Browser:', error.message);});
  page.on('request', request => {if (request.method() === 'POST') posts.push(request.url());});
  const ready = () => page.waitForFunction(() => window.roomCamera?.enabled && workspacePBR.ready);
  const state = () => page.evaluate(() => ({
    position: roomCamera.view.position.toArray(), target: roomCamera.controls.target.toArray(),
    distance: roomCamera.view.position.distanceTo(roomCamera.controls.target),
    rendered: workspacePBR.rendered, inside: roomCamera.bounds().containsPoint(roomCamera.view.position),
  }));
  const delta = (a, b) => Math.hypot(...a.map((v, i) => v - b[i]));
  const drag = async (dx, dy, button = 'left') => {
    const r = await page.locator('.room-camera-surface').boundingBox();
    const x = r.x + r.width * .45, y = r.y + r.height * .45;
    await page.mouse.move(x, y);
    await page.mouse.down({button});
    await page.mouse.move(x + dx, y + dy, {steps: 12});
    await page.mouse.up({button});
    await page.waitForTimeout(500);
  };
  const beforeRuns = await (await page.request.get(base + '/api/runs')).json();
  for (const room of (process.env.ROBOSCENARIO_CAMERA_ROOMS || 'living-room,bedroom,laundry').split(',')) {
    console.log(JSON.stringify({stage: 'opening', room}));
    await page.goto(base + '/' + room);
    await ready();
    console.log(JSON.stringify({stage: 'camera-ready', room}));
    const before = await state(), postCount = posts.length;
    await drag(110, 35);
    const rotated = await state();
    assert(delta(before.position, rotated.position) > .1, room + ': orbit did not move');
    assert(rotated.rendered > before.rendered && rotated.inside);
    const r = await page.locator('.room-camera-surface').boundingBox();
    await page.mouse.move(r.x + r.width / 2, r.y + r.height / 2);
    await page.mouse.wheel(0, -240);
    await page.waitForTimeout(600);
    const closer = await state();
    assert(closer.distance < rotated.distance * .98, room + ': wheel zoom-in failed');
    await page.mouse.wheel(0, 240);
    await page.waitForTimeout(600);
    const farther = await state();
    assert(farther.distance > closer.distance * 1.02, room + ': wheel zoom-out failed');
    await drag(35, 15, 'right');
    const panned = await state();
    assert(delta(farther.target, panned.target) > .01, room + ': pan did not move');
    await page.getByRole('button', {name: 'Reset view', exact: true}).click();
    await page.waitForTimeout(300);
    const reset = await state();
    assert(delta(before.position, reset.position) < 1e-5, room + ': reset did not restore view');
    assert.equal(posts.length, postCount, 'Preview gestures must not start a native worker');
    await page.screenshot({path: output + '/' + room + '-desktop.png'});
    results.push({room, orbit: true, wheel_zoom: true, pan: true, reset: true, preview_posts: 0});
  }

  if (new URL(page.url()).pathname !== '/living-room') await page.goto(base + '/living-room');
  await ready();
  if (process.env.ROBOSCENARIO_CAMERA_LIVE === '1') {
    console.log(JSON.stringify({stage: 'opening-manual-session'}));
    const opened = page.waitForResponse(r => r.status() === 201 && r.url().endsWith('/interaction'));
    await page.locator('#start').click();
    const first = await (await opened).json();
    session = first.session;
    assert(first.continuous_scene_camera);
    console.log(JSON.stringify({stage: 'manual-session-ready'}));
    await ready();
    await drag(65, 15);
    await page.evaluate(() => roomCamera.sync());
    const parity = await page.evaluate(() => {
      const native = frame.pbr_projections.main, p = native.position_m, actual = roomCamera.view.position;
      roomCamera.view.updateMatrixWorld();
      const m = roomCamera.view.matrixWorld.elements;
      const rotation = [[m[0], m[4], m[8]], [-m[2], -m[6], -m[10]], [m[1], m[5], m[9]]];
      const rotationError = Math.max(...rotation.flatMap((r, i) => r.map((v, j) => Math.abs(v - native.rotation_matrix[i][j]))));
      return {error: Math.hypot(actual.x - p[0], actual.y - p[2], actual.z + p[1]),
        rotationError, time: frame.pbr_pose.time_s, source: frame.room_camera};
    });
    assert(parity.error < 1e-4, 'Displayed and picking cameras differ: ' + JSON.stringify(parity));
    assert(parity.rotationError < 1e-5, 'Displayed and picking camera rotations differ: ' + JSON.stringify(parity));
    assert.equal(parity.time, first.pbr_pose.time_s, 'Camera navigation advanced physics');
    const target = await page.evaluate(async () => {
      const THREE = await import('three');
      const r = document.querySelector('#frame').getBoundingClientRect();
      for (const asset of ['living-mug', 'story-book', 'toy-car', 'toy-train', 'play-ball']) {
        const node = workspacePBR.root.getObjectByName(asset);
        if (!node) continue;
        const center = new THREE.Box3().setFromObject(node).getCenter(new THREE.Vector3());
        const ndc = center.project(roomCamera.view);
        if (Math.abs(ndc.x) > .9 || Math.abs(ndc.y) > .9 || ndc.z > 1) continue;
        return {asset, x: r.x + (ndc.x + 1) * r.width / 2, y: r.y + (1 - ndc.y) * r.height / 2};
      }
    });
    assert(target, 'No visible object available for picking check');
    const pickedResponse = page.waitForResponse(r => r.ok() && r.url().endsWith('/interaction/' + session)
      && Boolean(r.request().postDataJSON()?.point));
    await page.mouse.click(target.x, target.y);
    const picked = await (await pickedResponse).json();
    assert.equal(picked.selected, target.asset, 'Click after orbit picked a different object');
    await page.waitForFunction(() => !busy);
    await page.locator('#stop').click();
    session = null;
    results.push({manual_native_camera_error_m: parity.error, camera_rotation_error: parity.rotationError,
      clicked_asset: picked.selected, navigation_advances_physics: false});
    await ready();
  }

  await page.setViewportSize({width: 390, height: 844});
  await page.waitForTimeout(300);
  const surface = await page.locator('.room-camera-surface').boundingBox();
  const cx = surface.x + surface.width / 2, cy = surface.y + surface.height / 2;
  const mobile = await state();
  const cdp = await page.context().newCDPSession(page);
  await cdp.send('Input.dispatchTouchEvent', {type: 'touchStart', touchPoints: [
    {x: cx - 25, y: cy, id: 1}, {x: cx + 25, y: cy, id: 2},
  ]});
  for (let d = 30; d <= 65; d += 5) {
    await cdp.send('Input.dispatchTouchEvent', {type: 'touchMove', touchPoints: [
      {x: cx - d, y: cy, id: 1}, {x: cx + d, y: cy, id: 2},
    ]});
  }
  await cdp.send('Input.dispatchTouchEvent', {type: 'touchEnd', touchPoints: []});
  await page.waitForTimeout(500);
  const pinched = await state();
  assert(pinched.distance < mobile.distance * .9, 'Two-finger pinch did not zoom');
  assert(pinched.inside);
  assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
  await page.screenshot({path: output + '/touch-pinch.png', fullPage: true});
  assert.deepEqual(await (await page.request.get(base + '/api/runs')).json(), beforeRuns);
  assert.deepEqual(errors, []);
  const result = {passed: true, checks: results, touch_pinch: true, browser_errors: errors, new_jobs: 0};
  await writeFile(output + '/result.json', JSON.stringify(result, null, 2) + '\n');
  console.log(JSON.stringify(result));
} catch (error) {
  console.error(String(error));
  if (page) await page.screenshot({path: output + '/failure.png', fullPage: true}).catch(() => {});
  throw error;
} finally {
  if (session) await fetch(base + '/api/living-room/interaction/' + session + '/stop', {method: 'POST'}).catch(() => {});
  await browser.close();
}
