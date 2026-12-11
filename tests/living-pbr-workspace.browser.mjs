// Full-detail preview, robot and manual modes through the existing living-room UI.
import assert from 'node:assert/strict';
import {mkdir,writeFile} from 'node:fs/promises';
import {observePBRSource} from './pbr-source-evidence.mjs';
const {chromium}=await import(process.env.ROBOSCENARIO_PLAYWRIGHT_MODULE||'playwright');
const base=process.env.ROBOSCENARIO_TEST_URL,output=process.env.ROBOSCENARIO_TEST_OUTPUT;
assert(base&&output);await mkdir(output,{recursive:true});
const browser=await chromium.launch({headless:true,executablePath:process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE,args:['--no-sandbox','--disable-dev-shm-usage','--enable-unsafe-swiftshader','--use-angle=swiftshader','--enable-webgl']});
let page,session,latest,manualSession;
try{
 page=await browser.newPage({viewport:{width:1440,height:1000}});page.setDefaultTimeout(180000);
 const errors=[];page.on('pageerror',error=>errors.push(error.message));
 const loadedSources=observePBRSource(page);
 const deadline=Date.now()+120000;
 while(true){
  try{const health=await page.request.get(base+'/api/runs',{timeout:5000});if(health.ok())break;}catch{}
  assert(Date.now()<deadline,'Private server did not become ready');await new Promise(resolve=>setTimeout(resolve,500));
 }
 const before=await(await page.request.get(base+'/api/runs')).json();
 const scene=await(await page.request.get(base+'/api/living-room')).json();
 assert(scene.robot_view_available);
 const ready=()=>page.waitForFunction(()=>document.querySelector('#studio').getAttribute('aria-busy')==='false',null,{timeout:180000});
 page.on('response',async response=>{
  if(response.ok()&&response.url().includes('/api/living-room/robot-view')&&!response.url().endsWith('/stop')){
   const value=await response.json();if(value.session&&(!latest||value.time_s>=latest.time_s))latest=value;
  }
 });
 await page.goto(base+'/living-room');await page.waitForFunction(()=>!document.querySelector('#robot-view-start').disabled);
 await page.waitForFunction(()=>window.workspacePBR?.ready&&workspacePBR.frame.pbr_preview,null,{timeout:240000});
 const previewIdentity=await page.evaluate(()=>workspacePBR.frame.pbr_identity);
 assert(previewIdentity.native_visual_bindings.all_visible_native_geometry_bound);
 const inspect=()=>page.evaluate(()=>{
  const viewer=workspacePBR,pose=viewer.frame.pbr_pose;let error=0,quaternionError=0,visible=0;
  pose.body_ids.forEach((id,i)=>{const node=viewer.bodies.get(id);if(!node)throw Error('Missing native body');error=Math.max(error,...node.position.toArray().map((v,a)=>Math.abs(v-pose.body_positions_m[i][a])));const q=pose.body_quaternions_wxyz[i],actual=[node.quaternion.w,node.quaternion.x,node.quaternion.y,node.quaternion.z];quaternionError=Math.max(quaternionError,...actual.map((v,a)=>Math.abs(v-q[a])));});
  viewer.root.traverse(node=>{if(Number.isInteger(node.userData.native_geom_id)&&node.visible)visible++;});
  return {error,quaternionError,visible,bodies:viewer.bodies.size,identity:viewer.frame.pbr_identity};
 });
 const preview=await inspect();assert(preview.error<1e-12&&preview.quaternionError<1e-12);assert.equal(preview.visible,previewIdentity.native_visual_bindings.visible_visual_geometry_ids.length);
 console.log(JSON.stringify({stage:'default-preview',bodies:preview.bodies}));
 await page.screenshot({path:output+'/default-preview.png',fullPage:true});
 const started=page.waitForResponse(r=>r.status()===201&&r.url().endsWith('/robot-view'));
 await page.locator('#robot-view-start').click();latest=await(await started).json();session=latest.session;await ready();
 assert.equal(latest.native_backend,'mujoco-3.3.1');assert.deepEqual(latest.scene_identity,scene.scene_identity);
 if(process.env.ROBOSCENARIO_EXPECT_CURRENT_ROVER==='1')assert(latest.current&&!latest.candidate);
 assert.equal(latest.primary_camera,'front');assert(latest.cameras.front.image&&latest.cameras.wrist.image);
 await page.waitForFunction(()=>workspacePBR.ready&&!workspacePBR.frame.pbr_preview&&workspacePBR.frame.pbr_identity.native_model_sha256==='11e29b695fc334c34e79d1cacb02245dbc169bf33e081bc9686e5939b039c91e');
 const robotIdentity=latest.pbr_identity;assert(robotIdentity);
 assert.equal((await page.request.post(base+'/api/living-room/interaction',{data:{seed:4101,view:'overview'}})).status(),409);
 assert.equal(latest.recording,false);assert.deepEqual(latest.grasp_toys,['toy-car','toy-train','robot-toy']);assert(await page.locator('#robot-grasp').isEnabled());
 assert(await page.locator('#robot-grasp-controls').isVisible());
 await page.screenshot({path:output+'/front-and-wrist.png',fullPage:true});
 console.log(JSON.stringify({stage:'native-robot-started'}));
 const step=condition=>page.waitForResponse(r=>r.ok()&&r.url().endsWith('/robot-view/'+session)&&condition(r.request().postDataJSON()),{timeout:60000});
 const start=latest.robot_state.tool_position_m[2];
 await page.locator('#robot-mode-arm').click();await page.keyboard.down('r');
 let raised;
 for(let i=0;i<12;i++){
  const reply=await step(p=>p.arm?.[2]===1);raised=await reply.json();
  if(raised.robot_state.tool_position_m[2]-start>.012)break;
 }
 await page.keyboard.up('r');assert(raised.robot_state.tool_position_m[2]-start>.012,JSON.stringify(raised.last_arm_plan));
 await page.screenshot({path:output+'/native-arm-raised.png',fullPage:true});
 console.log(JSON.stringify({stage:'native-arm-raised'}));
 const switched=step(p=>p.primary_camera==='scene');await page.locator('#robot-camera-scene').click();assert((await(await switched).json()).physics_valid);await ready();
 // The original worker returns cached images while its render thread switches.
 await page.waitForFunction(()=>robotView?.primary_camera==='scene'&&Boolean(robotView.cameras.scene?.image)&&workspacePBR.renderedFrame?.primary_camera==='scene');
 assert(await page.evaluate(()=>Boolean(robotView.cameras.wrist.image)));
 await page.screenshot({path:output+'/scene-and-wrist.png',fullPage:true});
 console.log(JSON.stringify({stage:'native-scene-camera'}));
 const orbit=step(p=>p.camera==='left');await page.locator('[data-camera="left"]').click();assert((await(await orbit).json()).physics_valid);await ready();
 await page.locator('#robot-gripper').click();
 let closed;
 for(let i=0;i<35;i++){
  closed=await(await step(p=>p.gripper===1)).json();
  if(Math.abs(closed.robot_state.gripper_positions[0])<.003)break;
 }
 assert(Math.abs(closed.robot_state.gripper_positions[0])<.003,JSON.stringify(closed.robot_state));
 console.log(JSON.stringify({stage:'native-fingers-closed'}));
 const stopped=page.waitForResponse(r=>r.status()===204&&r.url().endsWith('/stop'));
 await page.locator('#robot-view-stop').click();await stopped;await ready();session=null;
 await page.waitForFunction(()=>workspacePBR.ready&&workspacePBR.frame.pbr_preview);
 const manualStarted=page.waitForResponse(r=>r.status()===201&&r.url().endsWith('/interaction'));
 await page.locator('#start').click();const manual=await(await manualStarted).json();manualSession=manual.session;await ready();
 assert.equal(manual.pbr_identity.native_model_sha256,'88ec60dc4d3da759e5bfe6a659d9c46642a1f736ae7fee27f64f8903d74f81d8');
 await page.waitForFunction(()=>workspacePBR.ready&&!workspacePBR.frame.pbr_preview&&Boolean(workspacePBR.frame.pbr_identity.native_visual_bindings));
 assert.equal((await page.request.post(base+'/api/living-room/robot-view',{data:{seed:4101}})).status(),409);
 await page.getByRole('tab',{name:'Assets',exact:true}).click();await page.locator('#zone-choices').selectOption('all');
 await page.locator('[data-asset="toy-car"]').click();await ready();
 await page.getByRole('button',{name:'Pick up',exact:true}).click();await ready();
 assert.match(await page.locator('#asset-status').textContent(),/Held/);
 const phone=await inspect();assert(phone.error<1e-12&&phone.quaternionError<1e-12);
 await page.screenshot({path:output+'/native-toy-held.png',fullPage:true});
 await page.getByRole('button',{name:'Drop',exact:true}).click();await ready();
 await page.setViewportSize({width:390,height:844});assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
 await page.screenshot({path:output+'/phone-layout.png',fullPage:true});
 await page.locator('#stop').click();await ready();manualSession=null;
 assert.deepEqual(await(await page.request.get(base+'/api/runs')).json(),before);assert.deepEqual(errors,[]);
 assert.deepEqual(closed.pbr_identity,raised.pbr_identity);
 const gpu=await page.evaluate(()=>({submitted:workspacePBR.gpuQueue.submitted,completed:workspacePBR.gpuQueue.completed,deferred_draws:workspacePBR.gpuQueue.deferred_draws,maximum_in_flight:workspacePBR.gpuQueue.maximum_in_flight}));assert(gpu.submitted>1&&gpu.maximum_in_flight===1);
 const evidence={passed:true,current_scene_identity:scene.scene_identity,native_model_sha256:closed.native_model_sha256,implementation_sha256:closed.pbr_identity.implementation_sha256,current_worker:closed.current,preview_identity:previewIdentity,robot_identity:robotIdentity,manual_identity:manual.pbr_identity,renderer_source_sha256:await loadedSources(),gpu_queue:gpu,native_manual_body_bindings:phone.bodies,maximum_body_position_error_m:phone.error,maximum_body_quaternion_error:phone.quaternionError,manual_robot_mode_exclusion:true,phone_layout:true,front_and_wrist:true,external_scene_camera:true,scene_orbit:true,cartesian_raise_m:raised.robot_state.tool_position_m[2]-start,native_finger_closure_m:closed.robot_state.gripper_positions,sampled_command_wall_s:closed.command_wall_s,sampled_camera_render_wall_s:closed.camera_render_wall_s,native_existing_grasp_choices_preserved:true,recording:false,new_jobs:0,generated_episodes:0};
 await writeFile(output+'/evidence.json',JSON.stringify(evidence,null,2)+'\n');console.log(JSON.stringify(evidence));
}catch(error){
 await writeFile(output+'/failure.json',JSON.stringify({passed:false,error:String(error),stack:error.stack,frame:{...latest,cameras:undefined}},null,2)+'\n');
 if(page)await page.screenshot({path:output+'/failure.png',fullPage:true,timeout:10000}).catch(()=>{});
 throw error;
}finally{
 if(session)await fetch(base+'/api/living-room/robot-view/'+session+'/stop',{method:'POST',signal:AbortSignal.timeout(15000)}).catch(()=>{});
 if(manualSession)await fetch(base+'/api/living-room/interaction/'+manualSession+'/stop',{method:'POST',signal:AbortSignal.timeout(15000)}).catch(()=>{});await browser.close();
}
