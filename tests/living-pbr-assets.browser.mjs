// Every movable living-room asset and native furniture joint in the detailed UI.
import assert from 'node:assert/strict';
import {mkdir,writeFile} from 'node:fs/promises';
import {observePBRSource} from './pbr-source-evidence.mjs';
const {chromium}=await import(process.env.ROBOSCENARIO_PLAYWRIGHT_MODULE||'playwright');
const base=process.env.ROBOSCENARIO_TEST_URL,output=process.env.ROBOSCENARIO_TEST_OUTPUT;
assert(base&&output);await mkdir(output,{recursive:true});
const browser=await chromium.launch({headless:true,executablePath:process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE,
 args:['--no-sandbox','--disable-dev-shm-usage','--enable-unsafe-swiftshader','--use-angle=swiftshader','--enable-webgl']});
let page,session,identity;
try{
 page=await browser.newPage({viewport:{width:1440,height:1000}});page.setDefaultTimeout(240000);
 const sources=observePBRSource(page),errors=[];page.on('pageerror',error=>errors.push(error.message));
 const before=await(await page.request.get(base+'/api/runs')).json(),scene=await(await page.request.get(base+'/api/living-room')).json();
 const ready=async()=>{await page.waitForFunction(()=>document.querySelector('#studio').getAttribute('aria-busy')==='false');assert.notEqual(await page.locator('#message').getAttribute('data-error'),'true',await page.locator('#message').textContent());};
 const settle=()=>page.waitForFunction(()=>!frame?.fixture_motions?.length,null,{timeout:240000});
 const select=async id=>{
  await page.getByRole('tab',{name:'Assets',exact:true}).click();await page.locator('#asset-search').fill('');await page.locator('#zone-choices').selectOption('all');
  if(await page.locator(`#fixture-list [data-asset="${id}"]`).count())await page.locator('#fixture-group').evaluate(node=>node.open=true);
  await page.locator(`[data-asset="${id}"]`).click();await ready();
 };
 const action=async name=>{await page.getByRole('button',{name,exact:true}).click();await ready();};
 const reset=async()=>{await page.getByRole('tab',{name:'Room controls',exact:true}).click();await action('Reset room');await page.getByRole('tab',{name:'Assets',exact:true}).click();};
 page.on('response',async response=>{
  if(response.ok()&&response.url().includes('/api/living-room/interaction')&&!response.url().endsWith('/stop')){
   const value=await response.json();if(value.session)session=value.session;if(value.pbr_identity)identity=value.pbr_identity;
  }
 });
 await page.goto(base+'/living-room');await page.waitForFunction(()=>window.workspacePBR?.ready&&workspacePBR.frame.pbr_preview,null,{timeout:240000});
 const assets=[],fixtures=[],switches=[];
 for(const asset of scene.assets){
  if(assets.length)await reset();
  await select(asset.id);
  if(asset.gate){await page.locator('#asset-open').click();await ready();await settle();}
  await action('Pick up');assert.match(await page.locator('#asset-status').textContent(),/Held/);
  await action('Place');assert.match(await page.locator('#asset-status').textContent(),/Supported/);
  assets.push({id:asset.id,picked:true,placed:true});
  if(asset.open_label==='Turn on'){
   await page.locator('#asset-open').click();await ready();await page.locator('#asset-close').click();await ready();switches.push(asset.id);
  }
  console.log(JSON.stringify({stage:'asset',id:asset.id,completed:assets.length,total:scene.assets.length}));
 }
 await reset();
 for(const fixture of scene.fixtures.filter(value=>value.joint&&!value.switch)){
  await select(fixture.id);await action(fixture.open_label||'Open');await settle();
  await action(fixture.close_label||'Close');await settle();fixtures.push(fixture.id);
  console.log(JSON.stringify({stage:'fixture',id:fixture.id,opened_and_closed:true}));
 }
 for(const fixture of scene.fixtures.filter(value=>value.switch)){
  await select(fixture.id);await action(fixture.open_label||'Turn on');await action(fixture.close_label||'Turn off');switches.push(fixture.id);
  console.log(JSON.stringify({stage:'switch',id:fixture.id,on_and_off:true}));
 }
 assert.equal(fixtures.length,7);assert.equal(switches.length,2);
 await page.screenshot({path:output+'/all-controls.png',fullPage:true});
 await page.setViewportSize({width:390,height:844});assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
 await page.screenshot({path:output+'/phone.png',fullPage:true});
 await page.locator('#stop').click();await ready();session=null;
 assert.deepEqual(await(await page.request.get(base+'/api/runs')).json(),before);assert.deepEqual(errors,[]);
 const result={passed:true,scene_sha256:scene.scene_identity.sha256,native_model_sha256:identity.native_model_sha256,
  pbr_identity:identity,renderer_source_sha256:await sources(),assets,fixture_ids:fixtures,switch_ids:switches,
  native_joint_fixtures:fixtures.length,native_switches:switches.length,coupled_pbr:true,errors,new_jobs:0,recording:false,generated_episodes:0};
 await writeFile(output+'/result.json',JSON.stringify(result,null,2)+'\n');console.log(JSON.stringify({passed:true,assets:assets.length,fixtures:fixtures.length,switches:switches.length}));
}catch(error){
 if(page){await page.screenshot({path:output+'/failure.png',fullPage:true,timeout:10000}).catch(()=>{});await writeFile(output+'/failure.json',JSON.stringify({passed:false,error:String(error),message:await page.locator('#message').textContent().catch(()=>null)},null,2)+'\n');}
 throw error;
}finally{
 if(session)await fetch(base+'/api/living-room/interaction/'+session+'/stop',{method:'POST'});await browser.close();
}
