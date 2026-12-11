// Real frontend and native robot contacts. Creates no episodes or run jobs.
import assert from 'node:assert/strict';
import {mkdir,writeFile,readFile} from 'node:fs/promises';
import {observePBRSource} from './pbr-source-evidence.mjs';
const {chromium}=await import(process.env.ROBOSCENARIO_PLAYWRIGHT_MODULE || 'playwright');
const base=process.env.ROBOSCENARIO_TEST_URL;assert(base);
const toy=process.env.ROBOSCENARIO_GRASP_ASSET||'toy-train';assert(['toy-train','robot-toy'].includes(toy));
const layout='rover-source-storage',output=process.env.ROBOSCENARIO_TEST_OUTPUT;assert(output);await mkdir(output,{recursive:true});
const browser=await chromium.launch({headless:true,...(process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE?{executablePath:process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE}:{}),args:['--no-sandbox','--disable-dev-shm-usage','--enable-unsafe-swiftshader','--use-angle=swiftshader','--enable-webgl']});
let session;
try {
 const page=await browser.newPage({viewport:{width:1440,height:1000}}),errors=[];
 page.setDefaultTimeout(240000);const sources=observePBRSource(page);page.on('pageerror',e=>errors.push(e.message));let latest;
 page.on('response',async r=>{if(r.url().includes('/robot-view/')&&r.status()===200){try{const v=await r.json();if(v.robot_state)latest=v;}catch{}}});
 const before=await(await page.request.get(base+'/api/runs')).json();
 const approach=JSON.parse(await readFile(process.env.ROBOSCENARIO_APPROACH,'utf8'));assert(approach.passed&&approach.asset===toy);
 await page.goto(base+'/living-room?assets=scanned&layout='+encodeURIComponent(layout));
 await page.waitForFunction(()=>!document.querySelector('#robot-view-start').disabled);
 assert.equal(await page.locator('#robot-assets').count(),0);
 assert.equal(new URL(page.url()).searchParams.get('layout'),null);
 const opened=page.waitForResponse(r=>r.status()===201&&r.url().endsWith('/robot-view'),{timeout:120000});
 await page.getByRole('button',{name:'Enter robot view',exact:true}).click();
 const initial=await(await opened).json();session=initial.session;
 assert.equal(initial.asset_profile,'scanned');assert.equal(initial.recording,false);
 assert.equal(initial.scene_identity.profile.layout,'rover');
 if(layout==='rover-source-storage')assert.equal(initial.scene_identity.profile.storage,'painted_wooden_cabinet');
 if(process.env.ROBOSCENARIO_EXPECT_SOURCE_PILLOWS==='1')assert.equal(initial.source_pillows,true);
 assert.deepEqual(initial.grasp_toys,['toy-car','toy-train','robot-toy']);
 assert.equal(initial.cameras.front.native_camera,'rover_front');
 assert.equal(initial.cameras.wrist.native_camera,'robot0_eye_in_hand');
 await page.locator('#robot-assets-note').waitFor({state:'visible'});
 assert.match(await page.locator('#robot-assets-note').textContent(),/rigid contacts/);
 await page.waitForFunction(()=>window.workspacePBR?.ready&&workspacePBR.nativeSwitches);

 const routeExecution=await page.evaluate(async approach=>{
  const originalLoop=robotViewLoop;robotViewLoop=()=>{};clearTimeout(robotViewTimer);robotKeys.clear();
  const waypoints=[],started=performance.now();
  const pose=()=>{
   const packet=robotView.pbr_pose,index=packet.body_ids.indexOf(approach.base_site_body_id);
   if(index<0)throw Error('Missing native base pose');
   const [w,x,y,z]=packet.body_quaternions_wxyz[index],[a,b,c,d]=approach.base_site_local_quaternion_wxyz;
   const qw=w*a-x*b-y*c-z*d,qx=w*b+x*a+y*d-z*c,qy=w*c-x*d+y*a+z*b,qz=w*d+x*c-y*b+z*a;
   return [...robotView.robot_state.base_position_m.slice(0,2),Math.atan2(2*(qw*qz+qx*qy),1-2*(qy*qy+qz*qz))];
  };
  const wrap=value=>Math.atan2(Math.sin(value),Math.cos(value)),clamp=value=>Math.max(-.3,Math.min(.3,value));
  const send=async drive=>{
   robotView=await request(`${robotViewEndpoint}/${robotView.session}`,{drive,arm:[0,0,0,0,0,0],gripper:-1});
   if(!robotView.physics_valid)throw Error(robotView.message);render();
  };
  try{
   for(const goal of approach.route.route){
    const deadline=performance.now()+240000;let steps=0,current;
    while(true){
     current=pose();const dx=goal[0]-current[0],dy=goal[1]-current[1],angle=wrap(goal[2]-current[2]);
     if(Math.hypot(dx,dy)<.006&&Math.abs(angle)<.01)break;
     if(performance.now()>deadline)throw Error('Native route waypoint timed out: '+JSON.stringify({goal,current}));
     const c=Math.cos(current[2]),s=Math.sin(current[2]);
     await send([clamp((c*dx+s*dy)/.065),clamp((-s*dx+c*dy)/.065),clamp(angle/.1)]);
     steps++;await new Promise(resolve=>setTimeout(resolve,80));
    }
    await send([0,0,0]);waypoints.push({goal,actual:current,requests:steps});
   }
   await send([0,0,0]);return {waypoints,wall_s:(performance.now()-started)/1000,final_pose:pose()};
  }finally{robotViewLoop=originalLoop;robotViewLoop();}
 },approach);
 console.log(JSON.stringify({stage:'native-approach',toy,waypoints:routeExecution.waypoints.length,wall_s:routeExecution.wall_s}));
 await page.locator('#robot-grasp-toy').selectOption(toy);
 await page.getByRole('button',{name:'Grasp toy',exact:true}).click();
 await page.getByRole('button',{name:'Cancel grasp',exact:true}).click();
 await page.waitForFunction(()=>document.querySelector('#robot-grasp-status').textContent.includes('cancelled'));
 await page.getByRole('button',{name:'Grasp toy',exact:true}).click();
 await page.waitForFunction(()=>/Scanned toy held|Grasp stopped/.test(document.querySelector('#robot-grasp-status').textContent),{},{timeout:180000});
 for(let i=0;i<40&&latest?.grasp?.status!=='complete';i++)await page.waitForTimeout(50);
 assert.equal(latest?.grasp?.status,'complete',JSON.stringify(latest?.grasp));
 assert(latest.grasp.grasped&&latest.grasp.lift_m>.15&&!latest.grasp.externally_supported);
 assert(latest.physics_valid&&!latest.recording);
 await page.waitForTimeout(1500);assert(latest.grasp.grasped);
 const held=JSON.parse(JSON.stringify(latest.grasp)),identity=latest.pbr_identity;assert.equal(held.asset,toy);
 assert.equal(identity.native_model_sha256,'11e29b695fc334c34e79d1cacb02245dbc169bf33e081bc9686e5939b039c91e');
 if(process.env.ROBOSCENARIO_EXPECT_CURRENT_ROVER==='1')assert(latest.current&&!latest.candidate);
 await page.waitForFunction(()=>workspacePBR.renderedFrame?.pbr_identity.native_model_sha256===robotView.pbr_identity.native_model_sha256);
 if(process.env.ROBOSCENARIO_TEST_OUTPUT)await page.screenshot({path:process.env.ROBOSCENARIO_TEST_OUTPUT+'/scanned-held.png',fullPage:true});
 await page.getByRole('button',{name:'Open gripper',exact:true}).click();
 await page.waitForFunction(()=>document.querySelector('#robot-grasp-status').textContent.includes('released'),{},{timeout:20000});
 for(let i=0;i<100&&(!latest.grasp.externally_supported||latest.grasp.grasped);i++)await page.waitForTimeout(50);
 assert(!latest.grasp.grasped&&latest.grasp.externally_supported);
 const released=JSON.parse(JSON.stringify(latest.grasp));
 await page.getByRole('button',{name:'External scene',exact:true}).click();
 await page.waitForFunction(()=>document.querySelector('#main-camera-label').textContent==='Scene camera');
 await page.setViewportSize({width:390,height:844});await page.waitForTimeout(300);
 assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
 const cameraBounds=await page.locator('.stage.robot-cameras').boundingBox();
 const frontBounds=await page.locator('#frame').boundingBox(),wristBounds=await page.locator('#wrist-frame').boundingBox();
 assert(cameraBounds.height>=140&&frontBounds.height>=100&&wristBounds.height>=65,'Both phone camera feeds must remain usable');
 if(process.env.ROBOSCENARIO_TEST_OUTPUT)await page.screenshot({path:process.env.ROBOSCENARIO_TEST_OUTPUT+'/scanned-phone.png',fullPage:true});
 await page.getByRole('button',{name:'End robot view',exact:true}).click();session=null;
 const after=await(await page.request.get(base+'/api/runs')).json();assert.deepEqual(after,before);
 assert.deepEqual(errors,[]);
 const result={passed:true,test_target_asset:toy,route_execution:routeExecution,privileged_feedback_drives_existing_native_api:true,enduser_automatic_navigation_qualified:false,scene_sha256:initial.scene_identity.sha256,native_model_sha256:identity.native_model_sha256,pbr_identity:identity,held,released,cancel:true,existing_grasp_choices:initial.grasp_toys,renderer_source_sha256:await sources(),recording:false,new_jobs:0,generated_episodes:0,errors};await writeFile(output+'/result.json',JSON.stringify(result,null,2)+'\n');
 console.log(JSON.stringify({passed:true,profile:'original 4K rigid scans',scene_identity:initial.scene_identity,cancel:true,native_hold_and_release:true,cameras:['rover front','wrist','scene'],phone:true,recording:false,new_jobs:0}));
} catch(error){await writeFile(output+'/failure.json',JSON.stringify({passed:false,error:String(error)},null,2)+'\n');throw error;} finally {
 if(session)await fetch(base+'/api/living-room/robot-view/'+session+'/stop',{method:'POST'});
 await browser.close();
}
