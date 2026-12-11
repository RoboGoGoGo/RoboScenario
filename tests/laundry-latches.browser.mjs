// Native incremental braking and physical latch controls; no generated jobs.
import assert from 'node:assert/strict';
import {mkdir,writeFile} from 'node:fs/promises';
const {chromium}=await import(process.env.ROBOSCENARIO_PLAYWRIGHT_MODULE||'playwright');
const base=process.env.ROBOSCENARIO_TEST_URL,output=process.env.ROBOSCENARIO_TEST_OUTPUT;assert(base&&output);
await mkdir(output,{recursive:true});
const browser=await chromium.launch({headless:true,executablePath:process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE,args:['--no-sandbox','--disable-dev-shm-usage']});
let page,session,latest;
try{
 page=await browser.newPage({viewport:{width:1440,height:1000}});page.setDefaultTimeout(180000);
 const errors=[],unlocks={},engaged={};page.on('pageerror',e=>errors.push(e.message));
 const before=await(await page.request.get(base+'/api/runs')).json();
 const scene=await(await page.request.get(base+'/api/laundry')).json();
 assert.deepEqual(scene.scene_identity.profile.native_door_latches,['washer','dryer']);
 page.on('response',async response=>{
  if(response.ok()&&response.url().includes('/api/laundry/interaction')&&!response.url().endsWith('/stop')){
   const frame=await response.json();if(!frame.session)return;
   if(!latest||frame.simulation_time_s>=latest.simulation_time_s)latest=frame;
   for(const name of ['washer','dryer']){
    const latch=frame.door_latches?.[name];if(!latch)continue;
    if(latch.engaged)engaged[name]=true;
    else if(engaged[name]&&!unlocks[name])unlocks[name]={stable_native_steps:latch.stable_stop_steps,speed_rpm:frame.drums[name].speed_rpm,time_s:frame.simulation_time_s};
   }
  }
 });
 const ready=()=>page.waitForFunction(()=>document.querySelector('#studio').getAttribute('aria-busy')==='false',null,{timeout:180000});
 const until=async(predicate,label)=>{const deadline=Date.now()+900000;while(!predicate()){assert(Date.now()<deadline,label);assert.notEqual(await page.locator('#message').getAttribute('data-error'),'true',await page.locator('#message').textContent());await page.waitForTimeout(150);}};
 const select=async name=>{await page.locator('#zone-choices').selectOption('all');await page.locator('#fixture-group').evaluate(el=>el.open=true);await page.locator(`[data-asset="${name}"]`).click();await ready();};
 const reply=predicate=>page.waitForResponse(r=>r.ok()&&r.url().endsWith('/interaction/'+session)&&predicate(r.request().postDataJSON()),{timeout:180000});
 await page.goto(base+'/laundry');await page.waitForFunction(()=>!document.querySelector('#start').disabled);
 const opened=page.waitForResponse(r=>r.status()===201&&r.url().endsWith('/api/laundry/interaction'));
 await page.locator('#start').click();latest=await(await opened).json();session=latest.session;await ready();
 assert.deepEqual(latest.scene_identity,scene.scene_identity);assert.equal(latest.recording,false);assert.equal(latest.generated_episodes,0);
 const initial=latest,rows=[];
 for(const name of ['washer','dryer']){
  await select(name+'-drum');await page.locator('#asset-open').click();await ready();
  assert(latest.door_latches[name].engaged&&latest.door_latches[name].drive_enabled);
  await until(()=>latest.drums[name].speed_rpm>10,'Drum did not accelerate');
  await page.screenshot({path:output+'/'+name+'-spinning-latched.png',fullPage:true});
  console.log(JSON.stringify({stage:'spinning-latched',appliance:name,speed_rpm:latest.drums[name].speed_rpm}));
  await select(name);
  const pending=reply(p=>p.fixture===name&&p.open===true);const started=Date.now();await page.locator('#asset-open').click();
  const braking=await(await pending).json();await ready();
  const commandWall=(Date.now()-started)/1000;
  assert(braking.door_latches[name].engaged&&!braking.drums[name].running);
  assert(braking.drum_braking.includes(name)&&braking.pending_appliance_doors.includes(name));
  await page.screenshot({path:output+'/'+name+'-braking.png',fullPage:true});
  await until(()=>!latest.door_latches[name].engaged,'Door did not unlock after braking');
  assert(unlocks[name]&&unlocks[name].stable_native_steps>=20);
  assert(Math.abs(unlocks[name].speed_rpm)<.01*60/(2*Math.PI));
  await until(()=>!latest.fixture_motions.length&&!latest.drum_braking.length&&!latest.pending_appliance_doors.length,'Deferred door opening did not complete');await ready();
  const angle=name==='washer'?latest.door_deg:latest.fixtures.dryer;assert(angle>99);
  await page.screenshot({path:output+'/'+name+'-open-unlocked.png',fullPage:true});
  await page.locator('#asset-close').click();await ready();await until(()=>!latest.fixture_motions.length,'Door did not close');
  rows.push({appliance:name,sampled_open_command_wall_s:commandWall,unlock:unlocks[name],opened_angle_deg:angle});
  console.log(JSON.stringify({stage:'reopened-after-stable-stop',...rows.at(-1)}));
 }
 assert.deepEqual(latest.implementation_sha256,initial.implementation_sha256);
 await page.setViewportSize({width:390,height:844});assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
 await page.screenshot({path:output+'/phone.png',fullPage:true});
 const stopped=page.waitForResponse(r=>r.status()===204&&r.url().endsWith('/stop'));await page.locator('#stop').click();await stopped;session=null;
 assert.deepEqual(await(await page.request.get(base+'/api/runs')).json(),before);assert.deepEqual(errors,[]);
 const evidence={passed:true,scene_sha256:initial.scene_identity.sha256,native_model_sha256:initial.native_model_sha256,implementation_sha256:initial.implementation_sha256,current_worker:initial.current_latch_release,rows,native_latches_engaged:true,native_stable_stop_before_unlock:true,doors_reopened_after_stop:true,incremental_braking_frames:true,new_jobs:0,recording:false,generated_episodes:0};
 await writeFile(output+'/evidence.json',JSON.stringify(evidence,null,2)+'\n');console.log(JSON.stringify(evidence));
}catch(error){
 if(page){await page.screenshot({path:output+'/failure.png',fullPage:true,timeout:10000});await writeFile(output+'/failure.json',JSON.stringify({passed:false,error:String(error),message:await page.locator('#message').count()?await page.locator('#message').textContent():null,frame:{...latest,image:undefined}},null,2)+'\n');}
 throw error;
}finally{if(session)await fetch(base+'/api/laundry/interaction/'+session+'/stop',{method:'POST'});await browser.close();}
