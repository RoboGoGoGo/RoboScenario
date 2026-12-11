// Private full-native-scene renderer check; never creates Workspace jobs.
import assert from 'node:assert/strict';
import {mkdir,writeFile} from 'node:fs/promises';
import {createHash} from 'node:crypto';
const {chromium}=await import(process.env.ROBOSCENARIO_PLAYWRIGHT_MODULE||'playwright');
const base=process.env.ROBOSCENARIO_TEST_URL,output=process.env.ROBOSCENARIO_TEST_OUTPUT;assert(base&&output);await mkdir(output,{recursive:true});
const browser=await chromium.launch({headless:true,executablePath:process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE,args:['--no-sandbox','--disable-dev-shm-usage','--enable-unsafe-swiftshader','--use-angle=swiftshader','--enable-webgl']});
let page;
try{
  page=await browser.newPage({viewport:{width:1440,height:1000}});page.setDefaultTimeout(240000);
  const errors=[],failed=[];page.on('pageerror',e=>errors.push(e.message));page.on('requestfailed',r=>failed.push({url:r.url(),error:r.failure()?.errorText}));
  const deadline=Date.now()+120000;let identity;
  while(true){try{const r=await page.request.get(base+'/api/identity',{timeout:3000});if(r.ok()){identity=await r.json();break;}}catch{}assert(Date.now()<deadline,'Private PBR server unavailable');await page.waitForTimeout(300);}
  const js=page.waitForResponse(r=>r.url()===base+'/pbr-room.js');
  const html=await page.goto(base+'/');await page.waitForFunction(()=>window.pbrEvidence?.ready,null,{timeout:240000});
  const loaded={
    'src/roboscenario/pbr-room.html':createHash('sha256').update(await html.body()).digest('hex'),
    'src/roboscenario/pbr-room.js':createHash('sha256').update(await(await js).body()).digest('hex'),
  };
  for(const [name,hash] of Object.entries(loaded))assert.equal(hash,identity.implementation_sha256[name]);
  assert.deepEqual(errors,[]);assert.deepEqual(failed,[]);
  await page.screenshot({path:output+'/scene-and-wrist.png',fullPage:true,timeout:120000});
  const inspect=()=>page.evaluate(()=>{
    const e=window.pbrEvidence,byId=new Map(e.nativeFrame.body_ids.map((id,i)=>[id,i]));let maxBodyError=0,maxQuaternionError=0,maxFlexError=0,maxRodError=0,rodNodes=0,rodEdges=0,normalMaps=0,roughnessMaps=0;
    for(const [id,node] of e.bodyNodes){
      const i=byId.get(id),p=e.nativeFrame.body_positions_m[i];
      maxBodyError=Math.max(maxBodyError,...node.position.toArray().map((v,a)=>Math.abs(v-p[a])));
      const [w,x,y,z]=e.nativeFrame.body_quaternions_wxyz[i];maxQuaternionError=Math.max(maxQuaternionError,...node.quaternion.toArray().map((v,a)=>Math.abs(v-[x,y,z,w][a])));
    }
    e.root.traverse(node=>{
      if(node.isMesh){if(node.material.normalMap)normalMaps++;if(node.material.roughnessMap)roughnessMaps++;}
      if(Number.isInteger(node.userData.native_flex_id)){
        const f=node.userData.native_flex_id,b=e.manifest.flex_bindings.find(b=>b.native_flex_id===f),p=node.geometry.getAttribute('position');
        b.corner_vertex_ids.forEach((id,i)=>{const expected=e.nativeFrame.flex_positions_m[f][id];maxFlexError=Math.max(maxFlexError,Math.abs(p.getX(i)-expected[0]),Math.abs(p.getY(i)-expected[1]),Math.abs(p.getZ(i)-expected[2]));});
      }
      if(node.userData.native_rod_node){
        const {flex,vertex}=node.userData.native_rod_node,p=e.nativeFrame.flex_positions_m[flex][vertex];rodNodes++;
        maxRodError=Math.max(maxRodError,...node.position.toArray().map((v,i)=>Math.abs(v-p[i])));
      }
      if(node.userData.native_rod_edge){
        const {flex,vertices}=node.userData.native_rod_edge;rodEdges++;
        for(const [i,z] of [[0,-.5],[1,.5]]){
          const p=node.position.clone().set(0,0,z*node.scale.z).applyQuaternion(node.quaternion).add(node.position).toArray(),expected=e.nativeFrame.flex_positions_m[flex][vertices[i]];
          maxRodError=Math.max(maxRodError,...p.map((v,a)=>Math.abs(v-expected[a])));
        }
      }
    });
    const pose=e.nativeFrame.cameras.find(c=>c.name==='robot0_eye_in_hand'),r=pose.rotation_matrix,wrist=e.wrist;
    const expectedPosition=[pose.position_m[0],pose.position_m[2],-pose.position_m[1]],expectedDirection=[-r[0][2],-r[2][2],r[1][2]],direction=wrist.getWorldDirection(wrist.position.clone()).toArray();
    const wristProjectionError=Math.max(...wrist.position.toArray().map((v,i)=>Math.abs(v-expectedPosition[i])),...direction.map((v,i)=>Math.abs(v-expectedDirection[i])),Math.abs(wrist.fov*Math.PI/180-pose.yfov_rad),Math.abs(wrist.near-pose.near_clip_m),Math.abs(wrist.far-pose.far_clip_m));
    return {frames:e.frames,time_s:e.nativeFrame.time_s,model:e.nativeFrame.native_model_sha256,bodyNodes:e.bodyNodes.size,expectedBodies:Object.keys(e.manifest.body_nodes).length,maxBodyError,maxQuaternionError,maxFlexError,maxRodError,rodNodes,rodEdges,wristProjectionError,sceneCameraInsideRoom:e.sceneBounds.containsPoint(e.camera.position),architecturalSurfaces:e.manifest.architectural_appearance?.authored.length||0,normalMaps,roughnessMaps,sourceTriangles:e.manifest.surface_records.filter(r=>r.source==='native imported mesh').reduce((n,r)=>n+r.source_faces,0),source4k:e.manifest.textures.filter(t=>t.dimensions[0]>=4096).length,renderer:e.renderInfo,toolHeight:e.nativeFrame.robot_state.tool_position_m[2],poseImmutable:e.nativeFrame.snapshot_preserves_executing_state};
  });
  const bedroom=identity.profile?.room==='bedroom';
  const initial=await inspect();assert.equal(initial.sourceTriangles,bedroom?3159025:1997955);assert.equal(initial.bodyNodes,initial.expectedBodies);assert(initial.maxBodyError<1e-12&&initial.normalMaps>=5&&initial.roughnessMaps>=5&&initial.source4k>=5&&initial.poseImmutable);
  if(bedroom)assert(initial.rodNodes===81&&initial.rodEdges===80&&initial.maxRodError<1e-12);
  assert(initial.maxQuaternionError<1e-12&&initial.maxFlexError<1e-6&&initial.wristProjectionError<1e-12&&initial.sceneCameraInsideRoom);
  if(process.env.ROBOSCENARIO_EXPECT_ARCHITECTURE==='1')assert.equal(initial.architecturalSurfaces,6);
  await page.waitForTimeout(500);const idle=await inspect();assert.equal(idle.time_s,initial.time_s);assert(idle.frames<=initial.frames+1,'The idle request-stepped scene must not render continuously');
  console.log(JSON.stringify({stage:'full-detail-loaded',...initial}));
  const count=initial.frames;await page.mouse.move(850,420);await page.mouse.down();await page.mouse.move(970,440,{steps:8});await page.mouse.up();
  await page.waitForTimeout(1000);const orbit=await inspect();assert.equal(orbit.time_s,initial.time_s);assert(orbit.frames>count);
  assert(orbit.sceneCameraInsideRoom);
  await page.screenshot({path:output+'/scene-orbit.png',fullPage:true,timeout:120000});
  for(const view of bedroom?['wardrobe','desk']:['transfer','folding']){
    await page.locator('#scene-angle').selectOption(view);await page.waitForTimeout(300);assert.equal((await inspect()).time_s,initial.time_s);
    await page.screenshot({path:output+'/scene-'+view+'.png',fullPage:true,timeout:120000});
  }
  await page.locator('#rover').click();await page.waitForTimeout(300);
  await page.screenshot({path:output+'/rover-and-wrist.png',fullPage:true,timeout:120000});
  const response=page.waitForResponse(r=>r.ok()&&r.url().endsWith('/api/pose')&&r.request().postDataJSON().arm?.[2]===1);
  await page.locator('[data-control="up"]').click();const raised=await(await response).json();await page.waitForFunction(time=>window.pbrEvidence.nativeFrame.time_s>=time,raised.time_s);
  const after=await inspect();assert(after.time_s>initial.time_s&&after.maxBodyError<1e-12&&after.poseImmutable);assert(raised.last_arm_plan.accepted);
  await page.screenshot({path:output+'/native-arm-step.png',fullPage:true,timeout:120000});
  await page.setViewportSize({width:390,height:844});await page.waitForTimeout(300);assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
  await page.screenshot({path:output+'/phone.png',fullPage:true,timeout:120000});assert.deepEqual(errors,[]);assert.deepEqual(failed,[]);
  assert(after.maxQuaternionError<1e-12&&after.maxFlexError<1e-6&&after.wristProjectionError<1e-12);
  assert(after.maxRodError<1e-12);
  const result={passed:true,identity,loaded_source_sha256:loaded,initial,after,idle_does_not_render_continuously:true,camera_orbit_does_not_step_physics:true,scene_angles_do_not_step_physics:true,native_arm_command_accepted:true,phone_layout:true,source_visual_decimation:false,normal_and_roughness_maps_present:true,live_room_promoted:false,recording:false,generated_episodes:0};
  await writeFile(output+'/evidence.json',JSON.stringify(result,null,2)+'\n');console.log(JSON.stringify(result));
}catch(error){
  if(page){try{await page.screenshot({path:output+'/failure.png',fullPage:true,timeout:10000});}catch{}await writeFile(output+'/failure.json',JSON.stringify({passed:false,error:String(error),message:await page.locator('#error').textContent().catch(()=>null)},null,2)+'\n');}
  throw error;
}finally{await browser.close();}
