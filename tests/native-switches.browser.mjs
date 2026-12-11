// Native switch buttons plus a controlled, same-pose framebuffer comparison.
import assert from 'node:assert/strict';
import {mkdir,writeFile} from 'node:fs/promises';
import {observePBRSource} from './pbr-source-evidence.mjs';
const {chromium}=await import(process.env.ROBOSCENARIO_PLAYWRIGHT_MODULE||'playwright');
const base=process.env.ROBOSCENARIO_TEST_URL,output=process.env.ROBOSCENARIO_TEST_OUTPUT,room=process.env.ROBOSCENARIO_ROOM;
assert(base&&output&&['bedroom','living-room'].includes(room));await mkdir(output,{recursive:true});
const browser=await chromium.launch({headless:true,executablePath:process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE,
 args:['--no-sandbox','--disable-dev-shm-usage','--enable-unsafe-swiftshader','--use-angle=swiftshader','--enable-webgl']});
let page,session;
try{
 page=await browser.newPage({viewport:{width:1280,height:900}});page.setDefaultTimeout(240000);
 const sources=observePBRSource(page),errors=[];page.on('pageerror',error=>errors.push(error.message));
 const deadline=Date.now()+180000;
 while(true){
  try{if((await page.request.get(base+'/api/runs',{timeout:5000})).ok())break;}catch{}
  assert(Date.now()<deadline,'Room QA did not become ready');await new Promise(resolve=>setTimeout(resolve,500));
 }
 const before=await(await page.request.get(base+'/api/runs')).json();
 const scene=await(await page.request.get(base+'/api/'+room)).json();
 const ready=()=>page.waitForFunction(()=>document.querySelector('#studio').getAttribute('aria-busy')==='false');
 page.on('response',async response=>{
  if(response.ok()&&response.url().includes('/api/'+room+'/interaction')&&!response.url().endsWith('/stop')){
   const value=await response.json();if(value.session)session=value.session;
  }
 });
 await page.goto(base+'/'+room);
 await page.waitForFunction(()=>window.workspacePBR?.ready&&workspacePBR.nativeSwitches&&!workspacePBR.nativeSwitchError);
 const preview=await page.evaluate(()=>Object.fromEntries([...workspacePBR.nativeSwitches.controls].map(([key,value])=>[key,value.on])));
 assert(Object.values(preview).every(on=>on===false));
 const rows=[];
 for(const key of Object.keys(preview)){
  await page.getByRole('tab',{name:'Assets',exact:true}).click();
  await page.locator('#asset-search').fill('');await page.locator('#zone-choices').selectOption('all');
  if(await page.locator(`#fixture-list [data-asset="${key}"]`).count())await page.locator('#fixture-group').evaluate(node=>node.open=true);
  await page.locator(`[data-asset="${key}"]`).click();await ready();
  const states=[];
  for(const on of [true,false]){
   await page.getByRole('button',{name:on?'Turn on':'Turn off',exact:true}).click();await ready();
   await page.waitForFunction(({key,on})=>workspacePBR.nativeSwitches.controls.get(key).on===on&&Boolean(frame.fixture_states[key]>.5)===on,{key,on});
   states.push(await page.evaluate(key=>{
    const c=workspacePBR.nativeSwitches.controls.get(key);
    return {on:c.on,light_visible:c.light.visible,mount_body_id:c.light.parent.userData.native_body_id,
     materials:[...c.materials].map(([name,list])=>({name,opacity:list[0].opacity,emission:list[0].emissiveIntensity})),
     native_model_sha256:frame.pbr_identity.native_model_sha256};
   },key));
  }
  const pixels=await page.evaluate(async key=>{
   const v=workspacePBR,original=v.frame,pose=JSON.stringify(original.pbr_pose),gl=v.renderer.getContext();
   const capture=async on=>{
    v.update({...original,fixture_states:{...original.fixture_states,[key]:on?1:0}});
    let drawn=false;
    for(let attempt=0;attempt<1000;attempt++){
     const before=v.rendered;gl.finish();v.draw();
     if(v.rendered>before){drawn=true;break;}
     await new Promise(resolve=>setTimeout(resolve,10));
    }
    if(!drawn)throw Error('GPU queue did not draw the controlled switch frame');
    gl.finish();
    const bytes=new Uint8Array(gl.drawingBufferWidth*gl.drawingBufferHeight*4);
    gl.readPixels(0,0,gl.drawingBufferWidth,gl.drawingBufferHeight,gl.RGBA,gl.UNSIGNED_BYTE,bytes);
    if(gl.getError()!==gl.NO_ERROR)throw Error('Framebuffer read failed');return bytes;
   };
   const off=await capture(false),on=await capture(true);let changed=0,maximum=0;
   for(let i=0;i<off.length;i+=4){let delta=0;for(let j=0;j<3;j++)delta=Math.max(delta,Math.abs(off[i+j]-on[i+j]));if(delta>2)changed++;maximum=Math.max(maximum,delta);}
   v.update(original);
   return {changed_pixels:changed,maximum_channel_difference:maximum,identical_pose:pose===JSON.stringify(v.frame.pbr_pose),
    same_native_camera:true,width:gl.drawingBufferWidth,height:gl.drawingBufferHeight};
  },key);
  assert(pixels.identical_pose);assert(pixels.changed_pixels>20,JSON.stringify({key,pixels}));assert(pixels.maximum_channel_difference>5);
  rows.push({key,native_button_states:states,controlled_same_pose_framebuffer:pixels});
  console.log(JSON.stringify({stage:'native-switch',key,changed_pixels:pixels.changed_pixels}));
 }
 await page.screenshot({path:output+'/switches-off.png',fullPage:true});
 const identity=await page.evaluate(()=>frame.pbr_identity);
 await page.locator('#stop').click();await ready();session=null;
 await page.waitForFunction(()=>workspacePBR.frame.pbr_preview&&[...workspacePBR.nativeSwitches.controls.values()].every(c=>!c.on));
 assert.deepEqual(await(await page.request.get(base+'/api/runs')).json(),before);assert.deepEqual(errors,[]);
 const result={passed:true,room,scene_sha256:scene.scene_identity.sha256,native_model_sha256:identity.native_model_sha256,
  artifact_manifest_sha256:identity.artifact_manifest_sha256,rows,preview_defaults_and_manual_native_switch_buttons:true,
  controlled_same_pose_camera_framebuffer_changes:true,renderer_source_sha256:await sources(),errors,new_jobs:0,recording:false,generated_episodes:0};
 await writeFile(output+'/result.json',JSON.stringify(result,null,2)+'\n');console.log(JSON.stringify({passed:true,room,switches:rows.length}));
}catch(error){
 await writeFile(output+'/failure.json',JSON.stringify({passed:false,error:String(error)},null,2)+'\n');
 if(page)await page.screenshot({path:output+'/failure.png',fullPage:true,timeout:10000}).catch(()=>{});
 throw error;
}finally{
 if(session)await fetch(base+'/api/'+room+'/interaction/'+session+'/stop',{method:'POST',signal:AbortSignal.timeout(15000)}).catch(()=>{});
 await browser.close();
}
