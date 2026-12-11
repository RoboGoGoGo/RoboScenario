// Complete CC0 pillows: real room controls and native state, no saved episodes.
import assert from 'node:assert/strict';
const {chromium}=await import(process.env.ROBOSCENARIO_PLAYWRIGHT_MODULE||'playwright');
const base=process.env.ROBOSCENARIO_TEST_URL;assert(base);
const browser=await chromium.launch({headless:true,...(process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE?{executablePath:process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE}:{}),args:['--no-sandbox','--disable-dev-shm-usage']});
let session;
try {
 const page=await browser.newPage({viewport:{width:1440,height:1000}}),errors=[];
 page.on('pageerror',e=>errors.push(e.message));
 const before=await(await page.request.get(base+'/api/runs')).json();
 const spec=await(await page.request.get(base+'/api/living-room')).json();assert(spec.source_pillows);
 async function ready(){await page.waitForFunction(()=>document.querySelector('#studio').getAttribute('aria-busy')==='false',null,{timeout:125000});assert.notEqual(await page.locator('#message').getAttribute('data-error'),'true',await page.locator('#message').textContent());}
 async function action(label,command){
  const response=page.waitForResponse(r=>r.url().endsWith('/'+session)&&r.request().postDataJSON()?.action===command,{timeout:125000});
  await page.getByRole('button',{name:label,exact:true}).click();const r=await response;const data=await r.json();assert.equal(r.status(),200,JSON.stringify(data));await ready();return data;
 }
 await page.goto(base+'/living-room');await ready();
 await page.getByRole('tab',{name:'Assets',exact:true}).click();
 await page.locator('#zone-choices').selectOption('all');
 const results=[];
 for(const id of ['sofa-cushion-sage','sofa-cushion-clay']){
  await page.locator(`[data-asset="${id}"]`).click();await ready();
  if(!session){
   const start=page.waitForResponse(r=>r.url().endsWith('/api/living-room/interaction')&&r.status()===201,{timeout:125000});
   await page.getByRole('button',{name:'Start live view',exact:true}).click();session=(await(await start).json()).session;await ready();
  }
  const lifted=await action('Pick up','pick');const asset=d=>d.assets.find(a=>a.id===id);
  assert.equal(lifted.held,id);assert.equal(asset(lifted).supported,false);
  assert(Math.abs(asset(lifted).mass_kg-.3)<1e-9);
  if(id==='sofa-cushion-sage'){
   const detailed=await action('Detailed snapshot','detail');
   assert(detailed.rendering.denoised);assert.deepEqual(asset(detailed).position,asset(lifted).position);
   if(process.env.ROBOSCENARIO_PILLOW_SCREENSHOT)await page.screenshot({path:process.env.ROBOSCENARIO_PILLOW_SCREENSHOT,fullPage:true});
  }
  const placed=await action('Place','place');assert.equal(placed.held,null);assert(asset(placed).supported);
  await action('Pick up','pick');const dropped=await action('Drop','drop');assert.equal(dropped.held,null);assert(asset(dropped).supported);
  results.push({id,native_pick_place_drop:true});
 }
 await page.setViewportSize({width:390,height:844});assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
 await page.getByRole('tab',{name:'Room controls',exact:true}).click();
 await action('Reset room','reset');
 await page.getByRole('button',{name:'End live view',exact:true}).click();await ready();session=null;
 assert.deepEqual(await(await page.request.get(base+'/api/runs')).json(),before);assert.deepEqual(errors,[]);
 console.log(JSON.stringify({passed:true,results,current_native_snapshot:true,no_saved_runs:true}));
} finally {if(session)await fetch(`${base}/api/living-room/interaction/${session}/stop`,{method:'POST'});await browser.close();}
