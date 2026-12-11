// Native garment handling through the frontend. No jobs, datasets or episodes.
import assert from 'node:assert/strict';
import {mkdir,writeFile} from 'node:fs/promises';
const {chromium}=await import(process.env.ROBOSCENARIO_PLAYWRIGHT_MODULE||'playwright');
const base=process.env.ROBOSCENARIO_TEST_URL,output=process.env.ROBOSCENARIO_TEST_OUTPUT;
assert(base&&output);await mkdir(output,{recursive:true});
const browser=await chromium.launch({headless:true,executablePath:process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE,args:['--no-sandbox','--disable-dev-shm-usage']});
 let page,session,latest;
try{
 page=await browser.newPage({viewport:{width:1440,height:1000}});page.setDefaultTimeout(180000);
 const errors=[];page.on('pageerror',error=>errors.push(error.message));
 const before=await(await page.request.get(base+'/api/runs')).json();let progressBucket=-1;
 page.on('response',async response=>{
  if(response.ok()&&response.url().includes('/api/materials/interaction')&&!response.url().endsWith('/stop')){
   const frame=await response.json();if(frame.session){latest=frame;const bucket=Math.floor(frame.time_s*2);if(bucket!==progressBucket){progressBucket=bucket;console.log(JSON.stringify({stage:frame.grip.phase,time_s:frame.time_s,peak_strain:frame.metrics.native_step_peak_edge_strain}));}}
  }
 });
 const ready=()=>page.waitForFunction(()=>!document.querySelector('#reset').disabled);
 const reply=predicate=>page.waitForResponse(r=>r.ok()&&r.url().endsWith('/interaction/'+session)&&predicate(r.request().postDataJSON()),{timeout:180000});
 await page.goto(base+'/materials?mode=sewn-garment');
 await page.waitForFunction(()=>document.querySelector('#mode').value==='sewn-garment'&&!document.querySelector('#open').disabled);
 const opened=page.waitForResponse(r=>r.status()===201&&r.url().endsWith('/api/materials/interaction'));
 await page.locator('#open').click();latest=await(await opened).json();session=latest.session;await ready();
 assert.equal(latest.mode,'sewn-garment');assert.equal(latest.metrics.openings,4);assert.equal(latest.metrics.pinned_nodes,0);
 assert.equal(latest.recording,false);assert.equal(latest.generated_episodes,0);assert.equal(latest.robot_grasp_qualified,false);
 assert.equal(latest.room_integration_qualified,false);assert(await page.locator('#lift-setting').isHidden());
 assert(!(await page.locator('#metrics').textContent()).includes('Opposing pad contacts'));
 await page.screenshot({path:output+'/initial.png',fullPage:true});
 const initial=latest;
 const camera=reply(p=>p.camera==='material');await page.locator('#camera-material').click();await camera;await ready();
 assert.equal(latest.time_s,initial.time_s);
 const detail=reply(p=>p.action==='detail');await page.locator('#detail').click();const snapshot=await(await detail).json();await ready();
 assert.equal(snapshot.time_s,initial.time_s);assert.equal(snapshot.rendering.samples,128);assert.equal(snapshot.rendering.denoised,false);
 assert(snapshot.rendering.native_state_unchanged&&!snapshot.rendering.source_maps_resampled);
 await page.screenshot({path:output+'/jersey-snapshot.png',fullPage:true});
 const scene=reply(p=>p.camera==='scene');await page.locator('#camera-scene').click();await scene;await ready();
 await page.getByRole('button',{name:'Lift by hem',exact:true}).click();
 await page.waitForFunction(()=>document.querySelector('#grip-state').textContent.startsWith('Lifting'),null,{timeout:180000});
 await page.getByRole('button',{name:'Pause physics',exact:true}).click();await ready();
 const paused=latest.time_s;await page.waitForTimeout(1000);assert.equal(latest.time_s,paused);
 await page.getByRole('button',{name:'Run physics',exact:true}).click();
 console.log(JSON.stringify({stage:'lifting',native_model_sha256:initial.native_model_sha256}));
 await page.waitForFunction(()=>{if(document.querySelector('#status').dataset.error==='true')throw Error(document.querySelector('#status').textContent);return document.querySelector('#grip-state').textContent.startsWith('Garment held clear');},null,{timeout:1800000});await ready();
 const held=latest;
 assert(held.grip.held&&held.grip.unsupported&&held.metrics.floor_contacts===0&&held.metrics.lowest_point_m>.01);
 assert(held.metrics.native_step_peak_edge_strain<.05&&held.metrics.manual_peak_force_n<=3+1e-9);
 await page.screenshot({path:output+'/unsupported-hold.png',fullPage:true});
 console.log(JSON.stringify({stage:'held',time_s:held.time_s,metrics:held.metrics}));
 await page.getByRole('button',{name:'Release hem',exact:true}).click();
 await page.waitForFunction(()=>{if(document.querySelector('#status').dataset.error==='true')throw Error(document.querySelector('#status').textContent);return document.querySelector('#grip-state').textContent.startsWith('Garment released.');},null,{timeout:900000});await ready();
 const released=latest;assert(!released.grip.held&&released.metrics.floor_contacts>0);
 assert(held.metrics.highest_point_m-released.metrics.highest_point_m>.2);
 assert(released.metrics.native_step_peak_edge_strain<.05&&released.metrics.finite);
 assert(released.metrics.native_warnings.every(x=>x===0));
 assert.deepEqual(released.implementation_sha256,initial.implementation_sha256);
 await page.screenshot({path:output+'/released.png',fullPage:true});
 const reset=reply(p=>p.action==='reset');await page.locator('#reset').click();const restored=await(await reset).json();await ready();
 assert.equal(restored.grip.phase,'idle');assert.equal(restored.time_s,initial.time_s);
 assert.deepEqual(restored.metrics,initial.metrics);
 await page.setViewportSize({width:390,height:844});
 assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
 await page.screenshot({path:output+'/phone.png',fullPage:true});
 const stopped=page.waitForResponse(r=>r.status()===204&&r.url().endsWith('/stop'));await page.locator('#close').click();await stopped;session=null;
 assert.deepEqual(await(await page.request.get(base+'/api/runs')).json(),before);assert.deepEqual(errors,[]);
 const evidence={passed:true,native_model_sha256:initial.native_model_sha256,implementation_sha256:initial.implementation_sha256,current_worker:initial.current_material_profile,complete_hem_lift_and_release:true,unsupported_hold:true,held_metrics:held.metrics,released_metrics:released.metrics,reset_exact:true,camera_and_snapshot_state_unchanged:true,original_surface_maps:true,robot_grasp_qualified:false,room_integration_qualified:false,new_jobs:0,recording:false,generated_episodes:0};
 await writeFile(output+'/evidence.json',JSON.stringify(evidence,null,2)+'\n');console.log(JSON.stringify(evidence));
}catch(error){
 if(page){await page.screenshot({path:output+'/failure.png',fullPage:true,timeout:10000});await writeFile(output+'/failure.json',JSON.stringify({passed:false,error:String(error),status:await page.locator('#status').textContent(),frame:{...latest,image:undefined}},null,2)+'\n');}
 throw error;
}finally{
 if(session)await fetch(base+'/api/materials/interaction/'+session+'/stop',{method:'POST'});await browser.close();
}
