import assert from 'node:assert/strict';
import {mkdir,readFile,writeFile} from 'node:fs/promises';
const {chromium}=await import(process.env.ROBOSCENARIO_PLAYWRIGHT_MODULE||'playwright');
const base=process.env.ROBOSCENARIO_TEST_URL,output=process.env.ROBOSCENARIO_TEST_OUTPUT;assert(base&&output);
await mkdir(output,{recursive:true});
const release=JSON.parse(await readFile(new URL('../src/roboscenario/assets/room_detail/laundry-latches-current.json',import.meta.url),'utf8'));
const browser=await chromium.launch({headless:true,executablePath:process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE,args:['--no-sandbox','--disable-dev-shm-usage']});
let page,session,latest;
try{
 page=await browser.newPage({viewport:{width:1440,height:1000}});page.setDefaultTimeout(180000);
 const errors=[];page.on('pageerror',e=>errors.push(e.message));
 const before=await(await page.request.get(base+'/api/runs')).json();
 page.on('response',async r=>{if(r.ok()&&r.url().includes('/api/laundry/interaction')&&!r.url().endsWith('/stop')){const value=await r.json();if(value.session)latest=value;}});
 const ready=()=>page.waitForFunction(()=>document.querySelector('#studio').getAttribute('aria-busy')==='false',null,{timeout:180000});
 await page.goto(base+'/laundry');await page.waitForFunction(()=>!document.querySelector('#start').disabled);
 const opened=page.waitForResponse(r=>r.status()===201&&r.url().endsWith('/api/laundry/interaction'));
 await page.locator('#start').click();latest=await(await opened).json();session=latest.session;await ready();
 assert(latest.current_latch_release&&!latest.candidate&&!latest.recording);
 assert.equal(latest.scene_identity.sha256,release.scene_sha256);assert.equal(latest.native_model_sha256,release.native_model_sha256);
 assert.deepEqual(latest.implementation_sha256,release.implementation_sha256);
 await page.locator('#zone-choices').selectOption('all');await page.locator('#fixture-group').evaluate(el=>el.open=true);
 await page.locator('[data-asset="washer-drum"]').click();await ready();
 await page.locator('#asset-open').click();await ready();assert(latest.door_latches.washer.engaged&&latest.drums.washer.running);
 await page.screenshot({path:output+'/current-washer-latched.png',fullPage:true});
 await page.locator('#asset-close').click();await ready();
 const deadline=Date.now()+180000;
 while(latest.drum_braking.length){assert(Date.now()<deadline);assert.notEqual(await page.locator('#message').getAttribute('data-error'),'true');await page.waitForTimeout(150);}
 assert(!latest.door_latches.washer.engaged&&!latest.drums.washer.running&&latest.door_latches.washer.stable_stop_steps>=20);
 await page.screenshot({path:output+'/current-washer-unlocked.png',fullPage:true});
 const stopped=page.waitForResponse(r=>r.status()===204&&r.url().endsWith('/stop'));await page.locator('#stop').click();await stopped;session=null;
 assert.deepEqual(await(await page.request.get(base+'/api/runs')).json(),before);assert.deepEqual(errors,[]);
 const result={passed:true,current_worker:true,scene_sha256:latest.scene_identity.sha256,native_model_sha256:latest.native_model_sha256,implementation_sha256:latest.implementation_sha256,native_lock_and_stable_unlock:true,recording:false,new_jobs:0};
 await writeFile(output+'/evidence.json',JSON.stringify(result,null,2)+'\n');console.log(JSON.stringify(result));
}catch(error){if(page){await page.screenshot({path:output+'/failure.png',fullPage:true,timeout:10000});await writeFile(output+'/failure.json',JSON.stringify({passed:false,error:String(error),frame:{...latest,image:undefined}},null,2)+'\n');}throw error;}
finally{if(session)await fetch(base+'/api/laundry/interaction/'+session+'/stop',{method:'POST'});await browser.close();}
