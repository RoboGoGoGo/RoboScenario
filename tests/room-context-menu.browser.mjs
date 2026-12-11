import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';

const {chromium} = await import(process.env.ROBOSCENARIO_PLAYWRIGHT_MODULE || 'playwright');
const browser = await chromium.launch({headless: true,
  executablePath: process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE,
  args: ['--no-sandbox', '--disable-dev-shm-usage'],
});
try {
  const page = await browser.newPage({viewport: {width: 800, height: 600}, hasTouch: true});
  const errors = [];
  page.on('pageerror', error => errors.push(error.message));
  await page.route('http://room.test/**', async route => {
    if (new URL(route.request().url()).pathname === '/menu.js') {
      return route.fulfill({contentType: 'text/javascript',
        body: await readFile('src/roboscenario/room-context-menu.js', 'utf8')});
    }
    return route.fulfill({contentType: 'text/html', body: `
      <div id="frame-wrap" style="width:100%;height:95vh"><div id="surface" tabindex="0" style="width:100%;height:100%"></div></div>
      <button id="outside">Outside</button>
      <script>var robotView=null,busy=false;</script>
      <script type="module">
        import {attachRoomContextMenu} from '/menu.js';
        window.counts={reset:0,saved:0};
        window.camera={surface:document.querySelector('#surface'),enabled:true,
          viewer:{ready:true,download:()=>counts.saved++},controls:{enabled:true},
          stopMotion:()=>{},reset:()=>counts.reset++};
        window.menu=attachRoomContextMenu(camera);
      </script>`});
  });
  await page.goto('http://room.test/');
  await page.waitForFunction(() => window.menu);
  const menu = page.getByRole('menu', {name: 'Room actions'});
  await page.mouse.click(200, 150, {button: 'right'});
  await menu.waitFor();
  assert.equal(await page.evaluate(() => camera.controls.enabled), false);
  assert.equal(await page.getByRole('menuitem', {name: 'Reset view'}).evaluate(b => b === document.activeElement), true);
  await page.keyboard.press('ArrowDown');
  assert.equal(await page.getByRole('menuitem', {name: 'Save snapshot'}).evaluate(b => b === document.activeElement), true);
  await page.keyboard.press('Enter');
  assert.equal(await page.evaluate(() => counts.saved), 1);
  assert(await menu.isHidden());
  assert.equal(await page.evaluate(() => camera.controls.enabled), true);

  await page.mouse.move(200, 150); await page.mouse.down({button: 'right'});
  await page.mouse.move(280, 180, {steps: 5}); await page.mouse.up({button: 'right'});
  assert(await menu.isHidden(), 'Right-drag should remain available for panning');

  await page.locator('#surface').focus();
  await page.keyboard.press('Shift+F10'); await menu.waitFor();
  await page.keyboard.press('Escape');
  assert(await menu.isHidden());
  assert.equal(await page.evaluate(() => document.activeElement.id), 'surface');

  await page.mouse.click(785, 560, {button: 'right'}); await menu.waitFor();
  const r = await menu.boundingBox();
  assert(r.x >= 0 && r.y >= 0 && r.x + r.width <= 800 && r.y + r.height <= 600);
  await page.getByRole('button', {name: 'Outside'}).click();
  assert(await menu.isHidden());

  const touch = await page.context().newCDPSession(page);
  await touch.send('Input.dispatchTouchEvent', {type: 'touchStart', touchPoints: [{x: 160, y: 160, id: 1}]});
  await menu.waitFor();
  await touch.send('Input.dispatchTouchEvent', {type: 'touchEnd', touchPoints: []});
  assert(await menu.isVisible(), 'Releasing a long-press must not activate a menu item');
  assert.deepEqual(await page.evaluate(() => counts), {reset: 0, saved: 1});
  assert.deepEqual(errors, []);
  console.log(JSON.stringify({passed: true, right_click: true, right_drag_preserved: true,
    keyboard: true, long_press: true, viewport_clamping: true, outside_dismiss: true}));
} finally {await browser.close();}
