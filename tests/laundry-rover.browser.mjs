// Actual native laundry rover controls and physical cameras; no generated jobs.
import assert from 'node:assert/strict';
import {mkdir, writeFile} from 'node:fs/promises';
import {observePBRSource} from './pbr-source-evidence.mjs';
const {chromium} = await import(process.env.ROBOSCENARIO_PLAYWRIGHT_MODULE || 'playwright');
const base = process.env.ROBOSCENARIO_TEST_URL, output = process.env.ROBOSCENARIO_TEST_OUTPUT;
assert(base && output); await mkdir(output, {recursive:true});
const expectPBR=process.env.ROBOSCENARIO_EXPECT_PBR==='1';
const browser = await chromium.launch({headless:true, executablePath:process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE, args:['--no-sandbox','--disable-dev-shm-usage',...(expectPBR?['--enable-unsafe-swiftshader','--use-angle=swiftshader','--enable-webgl']:[])]});
let page, session, latest, manualSession, manualLatest;
try {
  page = await browser.newPage({viewport:{width:1440,height:1000}}); page.setDefaultTimeout(180000);
  const loadedPBRSource=expectPBR?observePBRSource(page):null;
  const startupDeadline=Date.now()+120000;
  while(true){try{if((await page.request.get(base+'/api/app',{timeout:3000})).ok())break;}catch{}assert(Date.now()<startupDeadline,'The QA workspace did not become ready');await page.waitForTimeout(200);}
  const errors = []; page.on('pageerror', error => errors.push(error.message));
  const before = await (await page.request.get(base+'/api/runs')).json();
  const scene = await (await page.request.get(base+'/api/laundry')).json(); assert(scene.robot_view_available);
  const ready = () => page.waitForFunction(() => document.querySelector('#studio').getAttribute('aria-busy') === 'false');
  page.on('response', async response => {
    if (response.ok() && response.url().includes('/api/laundry/robot-view') && !response.url().endsWith('/stop')) {
      const value = await response.json(); if (value.session && (!latest || value.time_s >= latest.time_s)) latest = value;
    }
    if (response.ok() && response.url().includes('/api/laundry/interaction') && !response.url().endsWith('/stop')) {
      const value = await response.json();
      if (value.session && (!manualLatest || value.simulation_time_s >= manualLatest.simulation_time_s)) manualLatest = value;
    }
  });
  await page.goto(base+'/laundry'); await page.waitForFunction(() => !document.querySelector('#robot-view-start').disabled);
  if(expectPBR)await page.waitForFunction(()=>window.workspacePBR?.ready&&workspacePBR.frame.pbr_preview,null,{timeout:240000});
  const started = page.waitForResponse(r => r.status() === 201 && r.url().endsWith('/robot-view'));
  await page.locator('#robot-view-start').click(); latest = await (await started).json(); session = latest.session; await ready();
  assert.equal(latest.native_backend,'mujoco-4.1.0'); assert.deepEqual(latest.scene_identity,scene.scene_identity);
  if (process.env.ROBOSCENARIO_EXPECT_CURRENT_ROVER === '1') assert(latest.current && !latest.candidate);
  if (process.env.ROBOSCENARIO_EXPECT_CORRECTED_OPTICS === '1') {
    assert.equal(latest.optics_revision,'wrist-clearance-v1');
    assert(Math.abs(latest.native_near_clip_m-.005)<1e-6);
    assert(latest.initial_wrist_visual_ray_clearance);
    assert(latest.initial_finger_workspace_visible);
  }
  assert(latest.camera_solver_caches_unchanged && latest.cameras.front.image && latest.cameras.wrist.image);
  if(expectPBR){
    assert(latest.pbr_pose&&latest.pbr_projections.front&&latest.pbr_projections.wrist);
    await page.waitForFunction(()=>window.workspacePBR?.ready,null,{timeout:240000});
    const pbr=await page.evaluate(()=>({triangles:workspacePBR.manifest.surface_records.filter(r=>r.source==='native imported mesh').reduce((n,r)=>n+r.source_faces,0),bodyCount:workspacePBR.bodies.size,artifact:workspacePBR.identity}));
    assert.equal(pbr.triangles,1997955);assert.equal(pbr.bodyCount,50);assert.equal(pbr.artifact,latest.pbr_identity.artifact_manifest_sha256);
  }
  assert.equal(latest.recording,false); assert.equal(latest.generated_episodes,0); assert.deepEqual(latest.grasp_toys,[]);
  assert(await page.locator('#robot-grasp-controls').isHidden());
  assert.equal((await page.request.post(base+'/api/laundry/interaction',{data:{seed:3101}})).status(),409);
  await page.screenshot({path:output+'/front-and-wrist.png',fullPage:true});
  const step = condition => page.waitForResponse(r => r.ok() && r.url().endsWith('/robot-view/'+session) && condition(r.request().postDataJSON()), {timeout:60000});
  const initial = latest, origin = latest.robot_state.base_position_m;
  await page.keyboard.down('w'); let driven;
  try {
    for (let i=0;i<10;i++) {
      driven = await (await step(p => p.drive?.[0] === 1)).json();
      if (Math.hypot(...driven.robot_state.base_position_m.slice(0,2).map((v,i) => v-origin[i])) > .006) break;
    }
  } finally { await page.keyboard.up('w'); }
  const distance = Math.hypot(...driven.robot_state.base_position_m.slice(0,2).map((v,i) => v-origin[i])); assert(distance > .006);
  assert(driven.last_drive_plan.accepted && driven.last_drive_plan.inside_floor);
  console.log(JSON.stringify({stage:'native-base',distance_m:distance}));
  await page.locator('#robot-mode-arm').click(); const height = latest.robot_state.tool_position_m[2];
  await page.keyboard.down('r'); let raised;
  try {
    for (let i=0;i<15;i++) {
      raised = await (await step(p => p.arm?.[2] === 1)).json();
      if (raised.robot_state.tool_position_m[2]-height > .012) break;
    }
  } finally { await page.keyboard.up('r'); }
  assert(raised.robot_state.tool_position_m[2]-height > .012, JSON.stringify(raised.last_arm_plan));
  await page.screenshot({path:output+'/native-arm-raised.png',fullPage:true});
  const switched = step(p => p.primary_camera === 'scene'); await page.locator('#robot-camera-scene').click();
  const external = await (await switched).json(); await ready(); assert(external.cameras.scene.image && external.cameras.wrist.image);
  const orbit = step(p => p.camera === 'left'); await page.locator('[data-camera="left"]').click();
  assert((await (await orbit).json()).camera_solver_caches_unchanged); await ready();
  await page.screenshot({path:output+'/scene-and-wrist.png',fullPage:true});
  await page.locator('#robot-gripper').click(); let closed;
  for (let i=0;i<40;i++) {
    closed = await (await step(p => p.gripper === 1)).json();
    if (Math.abs(closed.robot_state.gripper_positions[0]) < .003) break;
  }
  assert(Math.abs(closed.robot_state.gripper_positions[0]) < .003, JSON.stringify(closed.robot_state));
  assert.deepEqual(closed.implementation_sha256, initial.implementation_sha256);
  await page.setViewportSize({width:390,height:844}); assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth+1));
  await page.screenshot({path:output+'/phone.png',fullPage:true});
  const stopped = page.waitForResponse(r => r.status() === 204 && r.url().endsWith('/stop'));
  await page.locator('#robot-view-stop').click(); await stopped; await ready(); session = null;
  if(expectPBR)await page.waitForFunction(()=>workspacePBR.ready&&workspacePBR.frame.pbr_preview);
  const manualStarted = page.waitForResponse(r => r.status() === 201 && r.url().endsWith('/api/laundry/interaction'));
  await page.locator('#start').click(); manualLatest = await (await manualStarted).json(); manualSession = manualLatest.session; await ready();
  assert(manualLatest.current_latch_release); assert(manualLatest.door_latches.washer);
  if(expectPBR){assert(manualLatest.pbr_pose);await page.waitForFunction(()=>workspacePBR.ready&&workspacePBR.frame.pbr_primary_key==='main'&&!workspacePBR.frame.pbr_preview);}
  assert.deepEqual(manualLatest.scene_identity,scene.scene_identity);
  assert(await page.locator('#robot-view-start').isDisabled());
  assert.equal((await page.request.post(base+'/api/laundry/robot-view',{data:{seed:3101,layout:'rover'}})).status(),409);
  await page.locator('#assets-tab').click();
  await page.locator('#zone-choices').selectOption('all'); await page.locator('#fixture-group').evaluate(el => el.open=true);
  await page.locator('[data-asset="washer"]').click(); await ready(); await page.locator('#asset-open').click(); await ready();
  const manualDeadline = Date.now()+180000;
  while(manualLatest.door_deg < 80) {
    assert(Date.now() < manualDeadline,'Manual washer opening failed after rover mode');
    assert.notEqual(await page.locator('#message').getAttribute('data-error'),'true');
    await page.waitForTimeout(100);
  }
  const manualStopped = page.waitForResponse(r => r.status() === 204 && r.url().endsWith('/interaction/'+manualSession+'/stop'));
  await page.locator('#stop').click(); await manualStopped; manualSession = null; await ready();
  assert.deepEqual(await (await page.request.get(base+'/api/runs')).json(),before); assert.deepEqual(errors,[]);
  const evidence = {
    passed:true, scene_sha256:scene.scene_identity.sha256, native_model_sha256:closed.native_model_sha256,
    implementation_sha256:closed.implementation_sha256, current_worker:closed.current,
    native_control_cycle_completed:true, native_drive_distance_m:distance,
    corrected_optics:initial.optics_revision==='wrist-clearance-v1',
    coupled_pbr:expectPBR?initial.pbr_identity:null,
    manual_coupled_pbr:expectPBR?manualLatest.pbr_identity:null,
    default_preview_coupled_pbr:expectPBR,
    default_preview_identity:expectPBR?scene.pbr_preview.pbr_identity:null,
    renderer_source_sha256:loadedPBRSource?await loadedPBRSource():null,
    manual_robot_mode_exclusion:true, manual_washer_opened_deg:manualLatest.door_deg,
    cartesian_raise_m:raised.robot_state.tool_position_m[2]-height,
    native_finger_closure_m:closed.robot_state.gripper_positions,
    front_and_wrist:true, external_scene_camera:true, scene_orbit:true, phone_layout:true,
    sampled_command_wall_s:closed.command_wall_s, sampled_camera_render_wall_s:closed.camera_render_wall_s,
    robot_grasp_qualified:false, new_jobs:0, recording:false, generated_episodes:0,
  };
  await writeFile(output+'/evidence.json',JSON.stringify(evidence,null,2)+'\n'); console.log(JSON.stringify(evidence));
} catch(error) {
  if(page) {
    await page.screenshot({path:output+'/failure.png',fullPage:true,timeout:10000}).catch(()=>{});
    await writeFile(output+'/failure.json',JSON.stringify({passed:false,error:String(error),frame:{...latest,cameras:undefined}},null,2)+'\n');
  }
  throw error;
} finally {
  if(session) await fetch(base+'/api/laundry/robot-view/'+session+'/stop',{method:'POST'});
  if(manualSession) await fetch(base+'/api/laundry/interaction/'+manualSession+'/stop',{method:'POST'});
  await browser.close();
}
