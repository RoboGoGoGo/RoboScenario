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
    if (new URL(route.request().url()).pathname === '/three.js') {
      return route.fulfill({contentType: 'text/javascript', body: await readFile('runs/room-renderer/node_modules/three/build/three.module.js', 'utf8')});
    }
    if (new URL(route.request().url()).pathname === '/three.core.js') {
      return route.fulfill({contentType: 'text/javascript', body: await readFile('runs/room-renderer/node_modules/three/build/three.core.js', 'utf8')});
    }
    return route.fulfill({contentType: 'text/html', body: `
      <div id="frame-wrap" style="width:100%;height:95vh"><div id="surface" tabindex="0" style="width:100%;height:100%"></div></div>
      <button id="outside">Outside</button>
      <div id="asset-detail"></div><ul id="asset-list"></ul><ul id="fixture-list"></ul>
      <div hidden><button id="asset-pick">Pick up</button><button id="asset-open">Open</button>
      <button id="asset-close">Close</button><button id="asset-place">Place</button><button id="asset-drop">Drop</button></div>
      <script type="importmap">{"imports":{"three":"/three.js"}}</script>
      <script>
        var robotView=null,busy=false,frame=null,selected=null,catalogEntries=[];
        function entries(){return catalogEntries;}
        function saveSelection(){}
        function tab(id){counts.tab=id;}
        function robotActive(){return false;}
        function render(){
          for(const id of ['asset-pick','asset-open','asset-close','asset-place','asset-drop']){
            const b=document.getElementById(id);
            b.hidden=id==='asset-pick'?(!selected||selected.fixed||Boolean(frame?.held)):
              ['asset-place','asset-drop'].includes(id)?!frame?.held:!selected?.joint;
          }
        }
      </script>
      <script type="module">
        import {attachRoomContextMenu} from '/menu.js';
        window.counts={reset:0,saved:0};
        window.camera={surface:document.querySelector('#surface'),enabled:true,
          viewer:{ready:true,download:()=>counts.saved++},controls:{enabled:true},
          stopMotion:()=>{},reset:()=>counts.reset++,constrain:()=>{},queueSync:()=>{}};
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

  await page.evaluate(()=>document.querySelector('#surface').onclick=()=>counts.sourceClicks=(counts.sourceClicks||0)+1);
  await page.locator('#surface').click({position:{x:200,y:150},modifiers:['Control']});
  await menu.waitFor();
  assert.equal(await page.evaluate(()=>counts.sourceClicks||0),0,'Control-click must not trigger the normal scene action');
  await page.keyboard.press('Escape');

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

  await page.keyboard.press('Escape');
  await page.evaluate(async () => {
    const THREE=await import('three');
    camera.viewer.root=new THREE.Group();
    camera.viewer.schedule=()=>{};
    for(const [id,x] of [['mug',0],['cabinet',1.2]]){
      const node=new THREE.Mesh(new THREE.BoxGeometry(.4,.4,.4),new THREE.MeshBasicMaterial());
      node.name=id;node.position.x=x;camera.viewer.root.add(node);
    }
    camera.view=new THREE.PerspectiveCamera(60,784/570,.01,100);
    camera.view.position.set(0,0,4);camera.view.lookAt(0,0,0);camera.view.updateProjectionMatrix();
    camera.controls.target=new THREE.Vector3();
    camera.controls.update=()=>{camera.view.lookAt(camera.controls.target);camera.view.updateMatrixWorld();};
    catalogEntries=[{id:'mug',name:'Tea mug',fixed:false},{id:'cabinet',name:'Cabinet',fixed:true,joint:'door'}];
    document.querySelector('#asset-pick').onclick=()=>{counts.picked=(counts.picked||0)+1;};
    document.querySelector('#asset-open').onclick=()=>{counts.opened=(counts.opened||0)+1;};
    document.querySelector('#fixture-list').innerHTML='<li><button data-asset="cabinet">Cabinet</button></li>';
  });
  const surface=await page.locator('#surface').boundingBox();
  await page.mouse.click(surface.x+surface.width/2,surface.y+surface.height/2,{button:'right'});
  await menu.waitFor();
  assert.equal(await page.evaluate(()=>selected.id),'mug');
  assert.equal(await page.evaluate(()=>counts.picked||0),0,'Opening the menu must not pick up an object');
  assert.equal(await page.getByRole('menuitem',{name:'Open',exact:true}).count(),0);
  await page.getByRole('menuitem',{name:'Pick up',exact:true}).click();
  assert.equal(await page.evaluate(()=>counts.picked),1);

  await page.mouse.click(surface.x+surface.width/2,surface.y+surface.height/2,{button:'right'});
  await menu.waitFor();
  await page.evaluate(()=>document.querySelector('#asset-pick').disabled=true);
  await page.getByRole('menuitem',{name:'Pick up',exact:true}).click();
  assert.equal(await page.evaluate(()=>counts.picked),1,'Stale menu actions must recheck the underlying control');

  await page.locator('[data-asset="cabinet"]').click({button:'right'});
  await menu.waitFor();
  assert.equal(await page.getByRole('menuitem',{name:'Pick up',exact:true}).count(),0);
  await page.getByRole('menuitem',{name:'Open',exact:true}).click();
  assert.equal(await page.evaluate(()=>counts.opened),1);

  await page.locator('[data-asset="cabinet"]').focus();
  await page.keyboard.press('Shift+F10');await menu.waitFor();
  await page.getByRole('menuitem',{name:'Focus',exact:true}).click();
  assert.deepEqual(await page.evaluate(()=>camera.controls.target.toArray()),[1.2,0,0]);
  await page.keyboard.press('Shift+F10');await menu.waitFor();
  await page.getByRole('menuitem',{name:'Inspect',exact:true}).click();
  assert.equal(await page.evaluate(()=>counts.tab),'assets-tab');
  assert.equal(await page.evaluate(()=>document.activeElement.id),'asset-detail');

  await page.locator('[data-asset="cabinet"]').click({button:'right'});await menu.waitFor();
  await page.evaluate(()=>scrollTo(0,0));
  await menu.waitFor({state:'hidden'});

  await page.evaluate(()=>{frame={held:'mug'};selected=catalogEntries[0];render();});
  await page.locator('[data-asset="cabinet"]').click({button:'right'});await menu.waitFor();
  assert(await page.getByRole('menuitem',{name:'Inspect',exact:true}).isDisabled());
  assert.equal(await page.getByRole('menuitem',{name:'Open',exact:true}).count(),0);
  assert(await page.getByRole('menuitem',{name:'Place held item',exact:true}).isVisible());
  assert.equal(await page.evaluate(()=>selected.id),'mug');
  assert.deepEqual(errors, []);
  console.log(JSON.stringify({passed: true, right_click: true, right_drag_preserved: true,
    keyboard: true, control_click: true, long_press: true, viewport_clamping: true, outside_dismiss: true,
    raycast_selection:true,object_actions:true,focus:true,inspect:true,scroll_dismiss:true,
    stale_action_guard:true,held_item_guard:true}));
} finally {await browser.close();}
