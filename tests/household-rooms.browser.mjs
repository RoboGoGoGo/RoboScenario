import assert from 'node:assert/strict';
import {mkdir,writeFile} from 'node:fs/promises';
const {chromium}=await import(process.env.ROBOSCENARIO_PLAYWRIGHT_MODULE || 'playwright');
const base=process.env.ROBOSCENARIO_TEST_URL;
const out=process.env.ROBOSCENARIO_TEST_OUTPUT || 'runs/household-rooms-browser';
assert(base,'Set ROBOSCENARIO_TEST_URL to a local disposable RoboScenario app.');
await mkdir(out,{recursive:true});
const browser=await chromium.launch({headless:true,
 ...(process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE ? {executablePath:process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE}:{}),
 args:['--no-sandbox','--disable-dev-shm-usage']});
const report=[];
try{
 for(const kind of ['living-room','bedroom']){
  const page=await browser.newPage({viewport:{width:1440,height:1000}});
  const errors=[];page.on('pageerror',e=>errors.push(e.message));
  let session;
  page.on('response',async response=>{
   if(response.status()===201&&response.url().endsWith('/api/'+kind+'/interaction'))session=(await response.json()).session;
  });
  async function ready(){
   await page.waitForFunction(()=>document.querySelector('#studio').getAttribute('aria-busy')==='false',null,{timeout:125000});
   assert.notEqual(await page.locator('#message').getAttribute('data-error'),'true',await page.locator('#message').textContent());
  }
  async function click(name){await page.getByRole('button',{name,exact:true}).click();await ready();}
  async function reset(){
   await page.getByRole('tab',{name:'Room controls',exact:true}).click();await click('Reset room');
   await page.getByRole('tab',{name:'Assets',exact:true}).click();
  }
  async function select(id){
   await page.locator('#asset-search').fill('');await page.locator('#zone-choices').selectOption('all');
   if(await page.locator(`#fixture-list [data-asset="${id}"]`).count())await page.locator('#fixture-group').evaluate(el=>el.open=true);
   await page.locator(`[data-asset="${id}"]`).click();await ready();
  }
  try{
   await page.goto(base+'/'+kind);await ready();
   const scene=await (await page.request.get(base+'/api/'+kind)).json();
   assert.equal(await page.locator('#room-name').textContent(),scene.name);
   assert.equal(await page.locator('#room-switch').inputValue(),kind);
   await page.waitForFunction(()=>document.querySelector('#frame').complete&&document.querySelector('#frame').naturalWidth>0);
   assert.equal(await page.locator('[data-asset]').count(),scene.assets.length+scene.fixtures.length);
   assert.equal(await page.locator('[data-view]').count(),6);
   assert(await page.evaluate(()=>document.documentElement.scrollHeight<=innerHeight+1));
   await page.screenshot({path:out+'/'+kind+'-overview.png'});
   await select(scene.assets[0].id);
   assert(await page.locator('#start').isVisible(),'Asset browsing must use saved views.');
   await page.reload();await ready();
   assert.equal(await page.locator('#asset-name').textContent(),scene.assets[0].name);
   const assets=[];
   for(const asset of scene.assets){
    if(assets.length)await reset();
    await select(asset.id);
    if(asset.gate){
     assert(await page.locator('#asset-pick').isHidden());
     await page.locator('#asset-open').click();await ready();
    }
    await click('Pick up');
    assert.match(await page.locator('#asset-status').textContent(),/Held/);
    assert(await page.locator('#asset-pin').isVisible(),asset.id+' pickup should be visible');
    if(['toy-car','teddy','pillow-cream'].includes(asset.id))await page.screenshot({path:out+'/'+kind+'-'+asset.id+'.png'});
    await click('Place');
    assert.match(await page.locator('#asset-status').textContent(),/Supported/);
    assets.push(asset.id);
    // A session may already have been started by opening storage.
    const first=await page.request.get(base+'/api/'+kind);
    assert(first.ok());
   }
   await reset();
   for(const f of scene.fixtures.filter(f=>f.joint)){
    await select(f.id);await click('Open');
    const text=await page.locator('#asset-status').textContent();
    assert.match(text,/(mm|°) open/);
    await click('Close');
   }
   for(const lamp of scene.assets.filter(x=>x.open_label==='Turn on')){
    await select(lamp.id);await click('Pick up');await click('Turn on');
    assert.match(await page.locator('#asset-status').textContent(),/Held.*Light on/);
    await click('Turn off');
    assert.match(await page.locator('#asset-status').textContent(),/Held.*Light off/);
    await click('Place');
   }
   const devices=[];
   for(const device of scene.fixtures.filter(f=>f.switch)){
    await select(device.id);
    assert.match(await page.locator('#asset-status').textContent(),/Power off/);
    const before=await page.locator('#frame').getAttribute('src');
    await click('Turn on');
    assert.match(await page.locator('#asset-status').textContent(),/Power on/);
    assert.notEqual(await page.locator('#frame').getAttribute('src'),before);
    await page.screenshot({path:out+'/'+kind+'-'+device.id+'-on.png'});
    await click('Turn off');
    assert.match(await page.locator('#asset-status').textContent(),/Power off/);
    await click('Turn on');await reset();await select(device.id);
    assert.match(await page.locator('#asset-status').textContent(),/Power off/);
    devices.push(device.id);
   }
   if(kind==='living-room'){
    await reset();
    for(const toy of scene.assets.filter(x=>x.put_away)){
     await select(toy.id);await click('Pick up');await click('Put in toy chest');
    }
    assert.match(await page.locator('#room-progress').textContent(),/6 \/ 6/);
    await page.screenshot({path:out+'/toys-put-away.png'});
   }
   await reset();await select(scene.assets[0].id);
   const image=await page.locator('#frame').boundingBox();
   const hit=page.waitForResponse(r=>r.url().includes('/api/'+kind+'/interaction/')&&r.request().postDataJSON()?.point);
   await page.locator('#frame').click({position:{x:image.width/2,y:image.height/2}});await ready();
   assert.equal((await (await hit).json()).selected,scene.assets[0].id);
   await page.setViewportSize({width:390,height:844});
   assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
   assert(await page.evaluate(()=>document.documentElement.scrollHeight<=innerHeight+1));
   assert(await page.locator('#asset-detail').isVisible());
   await page.screenshot({path:out+'/'+kind+'-mobile.png'});
   await click('End live view');
   assert.deepEqual(errors,[]);
   report.push({kind,assets,devices,fixtures:scene.fixtures.filter(x=>x.joint).length,lamps:scene.assets.filter(x=>x.open_label==='Turn on').length,passed:true});
   await writeFile(out+'/result.json',JSON.stringify(report,null,2));
   console.log(kind+' native assets, fixtures, cleanup and mobile layout passed.');
  }finally{
   if(session)await page.request.post(base+'/api/'+kind+'/interaction/'+session+'/stop').catch(()=>{});
   await page.getByRole('button',{name:'End live view',exact:true}).click({timeout:1000}).catch(()=>{});
   await page.close();
  }
 }
}finally{await browser.close();}
