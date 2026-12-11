// Native fixture hold/release through the frontend. No episodes or saved jobs.
import assert from 'node:assert/strict';
const {chromium}=await import(process.env.ROBOSCENARIO_PLAYWRIGHT_MODULE || 'playwright');
const base=process.env.ROBOSCENARIO_TEST_URL;assert(base,'Set ROBOSCENARIO_TEST_URL.');
const browser=await chromium.launch({headless:true,...(process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE?{executablePath:process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE}:{}),args:['--no-sandbox','--disable-dev-shm-usage']});
let session;
const selectedMode=process.env.ROBOSCENARIO_MATERIAL_TEST_MODE;
const panda=['panda-cloth','laundry-cloth'].includes(selectedMode);
const mode=panda?selectedMode:'cloth-grip';
try {
 const page=await browser.newPage({viewport:{width:1440,height:1000}}),errors=[];let latest;
 page.on('pageerror',e=>errors.push(e.message));
 page.on('response',async r=>{if(session&&r.url().endsWith('/'+session)&&r.status()===200){try{latest=await r.json();}catch{}}});
 const before=await(await page.request.get(base+'/api/runs')).json();
 await page.goto(base+'/materials?mode='+mode);
 if(panda)await page.waitForFunction(mode=>document.querySelector('#mode').value===mode,mode);
 const opened=page.waitForResponse(r=>r.url().endsWith('/api/materials/interaction')&&r.status()===201,{timeout:120000});
 await page.getByRole('button',{name:'Open material view',exact:true}).click();session=(await(await opened).json()).session;
 console.log(JSON.stringify({stage:'opened',mode,recording:false}));
 if(panda){
  assert(await page.locator('#wrist-view').isVisible());
  assert(await page.locator('#scene-label').isVisible());
  const sceneImage=await page.locator('#frame').getAttribute('src');
  assert.notEqual(await page.locator('#wrist-frame').getAttribute('src'),sceneImage);
  assert(await page.locator('#lift-setting').isHidden());
 }
 await page.getByRole('button',{name:'Pinch and lift',exact:true}).click();
 await page.waitForFunction(()=>document.querySelector('#grip-state').textContent.startsWith('Approaching'),{},{timeout:panda?600000:60000});
 await page.getByRole('button',{name:'Pause physics',exact:true}).click();
 await page.waitForFunction(()=>!document.querySelector('#step').disabled);
 const paused=latest.time_s;await page.waitForTimeout(300);assert.equal(latest.time_s,paused);
 console.log(JSON.stringify({stage:'paused',mode,recording:false}));
 await page.getByRole('button',{name:'Run physics',exact:true}).click();
 await page.waitForFunction(()=>document.querySelector('#grip-state').textContent.includes('Cloth held clear of the room'),{},{timeout:panda?1200000:180000});
 assert(latest.grip.held&&latest.grip.unsupported&&latest.grip.opposing_pad_contacts===2);
 assert(latest.grip.lift_m>.15&&latest.metrics.finite);assert.equal(latest.recording,false);
 if(panda){
  assert.equal(latest.grip.checked_hold_ticks,150);
  assert.equal(latest.grip.minimum_hold_pad_contacts,2);
  assert.equal(latest.grip.hold_clear,true);
  assert(latest.metrics.native_step_peak_edge_strain<.05);
  assert.equal(latest.wrist.camera,'robot0_eye_in_hand');
  assert.notEqual(latest.wrist.body,'world');
  assert(await page.getByRole('button',{name:'Run physics',exact:true}).isVisible());
 }
 const height=latest.grip.mean_height_m;
 console.log(JSON.stringify({stage:'unsupported-hold-passed',mode,recording:false}));
 if(panda){
  const beforeSnapshot=latest.time_s;
  const detailed=page.waitForResponse(r=>r.url().endsWith('/'+session)&&r.request().postDataJSON()?.action==='detail',{timeout:120000});
  await page.getByRole('button',{name:'Detailed snapshot',exact:true}).click();
  const response=await detailed,snapshot=await response.json();
  assert.equal(response.status(),200,JSON.stringify({detail:snapshot.detail}));
  assert.equal(snapshot.time_s,beforeSnapshot);
  assert(snapshot.rendering.denoised&&snapshot.rendering.samples===32);
  assert.equal(snapshot.wrist.camera,'robot0_eye_in_hand');
 }
 if(process.env.ROBOSCENARIO_MATERIAL_SCREENSHOT)await page.screenshot({path:process.env.ROBOSCENARIO_MATERIAL_SCREENSHOT,fullPage:true});
 await page.getByRole('button',{name:panda?'Lower and release':'Open jaws and release',exact:true}).click();
 await page.waitForFunction(panda?()=>document.querySelector('#grip-state').textContent.startsWith('Towel lowered and jaws opened'):()=>document.querySelector('#grip-state').textContent.startsWith('Jaws opened and withdrawn'),{},{timeout:panda?900000:90000});
 assert.equal(latest.grip.opposing_pad_contacts,0);assert.equal(latest.grip.held,false);
 console.log(JSON.stringify({stage:'released',mode,recording:false}));
 assert(height-latest.grip.mean_height_m>.1);
 if(panda)assert(latest.metrics.native_step_peak_edge_strain<.05);
 if(mode==='laundry-cloth'){
  assert(latest.metrics.floor_support.inside_floor&&latest.metrics.floor_support.above_floor);
  assert(latest.metrics.floor_support.lowest_clearance_m>=-.004);
 }
 if(process.env.ROBOSCENARIO_MATERIAL_RELEASE_SCREENSHOT){
  const releasedTime=latest.time_s;
  const camera=page.waitForResponse(r=>r.url().endsWith('/'+session)&&r.request().postDataJSON()?.camera==='material');
  await page.getByRole('button',{name:'Material close-up',exact:true}).click();await camera;
  assert.equal(latest.time_s,releasedTime);
  await page.screenshot({path:process.env.ROBOSCENARIO_MATERIAL_RELEASE_SCREENSHOT,fullPage:true});
 }
 await page.setViewportSize({width:390,height:844});assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
 assert(await page.evaluate(()=>{const panel=document.querySelector('.controls').getBoundingClientRect(),note=document.querySelector('#material-note').getBoundingClientRect(),status=document.querySelector('#status').getBoundingClientRect();return note.bottom<=panel.bottom&&status.top>=panel.bottom;}),'Material controls and status must not overlap on a phone');
 await page.getByRole('button',{name:'Close view',exact:true}).click();session=null;
 assert.deepEqual(await(await page.request.get(base+'/api/runs')).json(),before);assert.deepEqual(errors,[]);
 console.log(JSON.stringify({passed:true,mode,native_opposing_contacts:true,unsupported_hold:true,physical_release:true,native_wrist:panda,no_saved_runs:true}));
}finally{if(session)await fetch(`${base}/api/materials/interaction/${session}/stop`,{method:'POST'});await browser.close();}
