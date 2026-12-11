import assert from 'node:assert/strict';
import {mkdir,writeFile} from 'node:fs/promises';
const {chromium}=await import(process.env.ROBOSCENARIO_PLAYWRIGHT_MODULE||'playwright');
const base=process.env.ROBOSCENARIO_TEST_URL,output=process.env.ROBOSCENARIO_TEST_OUTPUT;assert(base&&output);
await mkdir(output,{recursive:true});
const browser=await chromium.launch({headless:true,executablePath:process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE,args:['--no-sandbox','--disable-dev-shm-usage']});
try{
 const page=await browser.newPage({viewport:{width:1440,height:1000}}),errors=[];let nativeStarts=0;
 page.on('pageerror',e=>errors.push(e.message));
 page.on('request',r=>{if(r.method()==='POST'&&r.url().endsWith('/api/materials/interaction'))nativeStarts++;});
 for(const availability of [false,'offline',true]){
  await page.route('**/api/app',async route=>{
   if(availability==='offline'){await route.abort();return;}
   await route.fulfill({json:{material_sewn_garment:availability,material_detailed_snapshots:true,material_camera_controls:true}});
  });
  await page.goto(base+'/materials?mode=sewn-garment');
  if(availability===true){
   await page.waitForFunction(()=>document.querySelector('#mode').value==='sewn-garment'&&!document.querySelector('#open').disabled);
   assert.equal(await page.locator('#mode option[value="sewn-garment"]').count(),1);
  }else{
   await page.waitForFunction(()=>document.querySelector('#status').dataset.error==='true');
   assert.equal(await page.locator('#mode').inputValue(),'sewn-garment');
   assert(await page.locator('#open').isDisabled());
   assert((await page.locator('#mode option:checked').textContent()).includes('unavailable'));
   await page.screenshot({path:output+'/'+availability+'.png',fullPage:true});
   await page.locator('#mode').selectOption('cloth');assert(await page.locator('#open').isEnabled());
  }
  await page.unroute('**/api/app');
 }
 await page.setViewportSize({width:390,height:844});
 assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
 assert.equal(nativeStarts,0);assert.deepEqual(errors,[]);
 const evidence={passed:true,unavailable_deep_link_explicit:true,offline_deep_link_explicit:true,no_silent_fallback:true,qualified_option_enabled:true,new_native_sessions:0,recording:false};
 await writeFile(output+'/evidence.json',JSON.stringify(evidence,null,2)+'\n');console.log(JSON.stringify(evidence));
}finally{await browser.close();}
