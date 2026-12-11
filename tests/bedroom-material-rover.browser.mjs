// Private material-room rover controls. No recordings or generated jobs.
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
 const deadline=Date.now()+60000;
 while(true){
  try{const health=await page.request.get(base+'/api/runs',{timeout:5000});if(health.ok())break;}catch{}
  assert(Date.now()<deadline,'Private server did not become ready');await new Promise(resolve=>setTimeout(resolve,500));
 }
 const before=await(await page.request.get(base+'/api/runs')).json();
 const scene=await(await page.request.get(base+'/api/bedroom')).json();
 assert(scene.robot_view_available);
 const ready=()=>page.waitForFunction(()=>document.querySelector('#studio').getAttribute('aria-busy')==='false',null,{timeout:180000});
 page.on('response',async response=>{
  if(response.ok()&&response.url().includes('/api/bedroom/robot-view')&&!response.url().endsWith('/stop')){
   const value=await response.json();if(value.session&&(!latest||value.time_s>=latest.time_s))latest=value;
  }
 });
 await page.goto(base+'/bedroom');await page.waitForFunction(()=>!document.querySelector('#robot-view-start').disabled);
 const started=page.waitForResponse(r=>r.status()===201&&r.url().endsWith('/robot-view'));
 await page.locator('#robot-view-start').click();latest=await(await started).json();session=latest.session;await ready();
 assert.equal(latest.native_backend,'mujoco-4.1.0');assert.deepEqual(latest.scene_identity,scene.scene_identity);
 if(process.env.ROBOSCENARIO_EXPECT_CURRENT_ROVER==='1')assert(latest.current&&!latest.candidate);
 assert.equal(latest.primary_camera,'front');assert(latest.cameras.front.image&&latest.cameras.wrist.image);
 assert.equal(latest.recording,false);assert.deepEqual(latest.grasp_toys,[]);assert(await page.locator('#robot-grasp').isDisabled());
 assert(await page.locator('#robot-grasp-controls').isHidden());
 await page.screenshot({path:output+'/front-and-wrist.png',fullPage:true});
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
 const switched=step(p=>p.primary_camera==='scene');await page.locator('#robot-camera-scene').click();const sceneFrame=await(await switched).json();await ready();
 assert(sceneFrame.cameras.scene.image&&sceneFrame.cameras.wrist.image);assert.equal(sceneFrame.primary_camera,'scene');
 await page.screenshot({path:output+'/scene-and-wrist.png',fullPage:true});
 const orbit=step(p=>p.camera==='left');await page.locator('[data-camera="left"]').click();assert((await(await orbit).json()).physics_valid);await ready();
 await page.locator('#robot-gripper').click();
 let closed;
 for(let i=0;i<35;i++){
  closed=await(await step(p=>p.gripper===1)).json();
  if(Math.abs(closed.robot_state.gripper_positions[0])<.003)break;
 }
 assert(Math.abs(closed.robot_state.gripper_positions[0])<.003,JSON.stringify(closed.robot_state));
 const stopped=page.waitForResponse(r=>r.status()===204&&r.url().endsWith('/stop'));
 await page.locator('#robot-view-stop').click();await stopped;await ready();session=null;
 assert.deepEqual(await(await page.request.get(base+'/api/runs')).json(),before);assert.deepEqual(errors,[]);
 assert.deepEqual(closed.implementation_sha256,raised.implementation_sha256);
 const evidence={passed:true,current_scene_identity:scene.scene_identity,native_model_sha256:closed.native_model_sha256,implementation_sha256:closed.implementation_sha256,current_worker:closed.current,front_and_wrist:true,external_scene_camera:true,scene_orbit:true,cartesian_raise_m:raised.robot_state.tool_position_m[2]-start,native_finger_closure_m:closed.robot_state.gripper_positions,sampled_command_wall_s:closed.command_wall_s,sampled_camera_render_wall_s:closed.camera_render_wall_s,robot_grasp_qualified:false,recording:false,new_jobs:0};
 await writeFile(output+'/evidence.json',JSON.stringify(evidence,null,2)+'\n');console.log(JSON.stringify(evidence));
}catch(error){
 if(page){await page.screenshot({path:output+'/failure.png',fullPage:true,timeout:10000});await writeFile(output+'/failure.json',JSON.stringify({passed:false,error:String(error),message:await page.locator('#message').count()?await page.locator('#message').textContent():null,frame:{...latest,cameras:undefined}},null,2)+'\n');}
 throw error;
}finally{
 if(session)await fetch(base+'/api/bedroom/robot-view/'+session+'/stop',{method:'POST'});await browser.close();
}
