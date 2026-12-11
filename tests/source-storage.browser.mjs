// Full-source cabinet controls in the actual larger furnished room. No recording.
import assert from "node:assert/strict";
import {mkdir,writeFile} from "node:fs/promises";
const {chromium}=await import(process.env.ROBOSCENARIO_PLAYWRIGHT_MODULE || "playwright");
const base=process.env.ROBOSCENARIO_TEST_URL, output=process.env.ROBOSCENARIO_TEST_OUTPUT;
assert(base); if(output)await mkdir(output,{recursive:true});
const browser=await chromium.launch({headless:true,...(process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE?{executablePath:process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE}:{}),args:["--no-sandbox","--disable-dev-shm-usage"]});
let session;
try {
 const page=await browser.newPage({viewport:{width:1440,height:1000}}), errors=[], results=[];
 page.on("pageerror",e=>errors.push(e.message));
 const before=await(await page.request.get(base+"/api/runs")).json();
 const query="?assets=scanned&layout=rover-source-storage";
 const description=await(await page.request.get(base+"/api/living-room"+query)).json();
 assert.equal(description.scene_identity.profile.storage,"painted_wooden_cabinet");
 assert.equal(description.fixtures.length,14);
 const resolved=await(await page.request.get(base+"/api/living-room/scene"+query)).json();
 assert.equal(description.scene_identity.sha256,resolved.lock.scene_sha256);
 await page.goto(base+"/living-room"+query);
 await page.waitForFunction(()=>!document.querySelector("#start").disabled);
 assert.equal(await page.locator("#room-layout").count(),0);
 assert(description.views.every(v=>v.preview?.includes("layout=rover-source-storage")));
 const opened=page.waitForResponse(r=>r.status()===201&&r.url().endsWith("/interaction"),{timeout:120000});
 await page.locator("#start").click();
 const initial=await(await opened).json();session=initial.session;
 assert.deepEqual(initial.scene_identity,description.scene_identity);
 const ready=()=>page.waitForFunction(()=>document.querySelector("#studio").getAttribute("aria-busy")==="false");
 await ready();
 await page.locator("#fixture-group").evaluate(el=>el.open=true);
 for(const suffix of ["drawer-left","drawer-right","door-left","door-right"]){
  const id="source-cabinet-"+suffix;
  await page.locator('[data-asset="'+id+'"]').click();await ready();
  assert.match(await page.locator("#asset-model").textContent(),/Source mesh.*articulated rigid contacts.*Poly Haven.*CC0/);
  const move=async(open)=>{
   const response=page.waitForResponse(r=>r.status()===200&&r.url().endsWith("/interaction/"+session)&&r.request().postDataJSON()?.fixture===id&&r.request().postDataJSON()?.open===open,{timeout:90000});
   await page.locator(open?"#asset-open":"#asset-close").click();
   const frame=await(await response).json();await ready();return frame.fixture_states[id];
  };
  const fraction=await move(true);assert(fraction>.9);
  if(output)await page.screenshot({path:output+"/"+suffix+"-open.png",fullPage:true});
  const closed=await move(false);assert(closed<.05);
  results.push({id,opened:fraction,closed});
 }
 await page.setViewportSize({width:320,height:740});
 assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
 if(output)await page.screenshot({path:output+"/phone.png",fullPage:true});
 await page.locator("#stop").click();session=null;
 await page.waitForFunction(()=>!document.querySelector("#start").disabled);
 const current=await(await page.request.get(base+"/api/living-room")).json();
 assert.equal(current.scene_identity.sha256,description.scene_identity.sha256);
 assert.equal((await page.request.get(base+"/api/bedroom?layout=rover-source-storage")).status(),400);
 assert.deepEqual(await(await page.request.get(base+"/api/runs")).json(),before);
 assert.deepEqual(errors,[]);
 const evidence={passed:true,scene_identity:description.scene_identity,fixtures:results,single_current_room:true,phone:true,recording:false,new_jobs:0,errors};
 if(output)await writeFile(output+"/evidence.json",JSON.stringify(evidence,null,2)+"\n");
 console.log(JSON.stringify(evidence));
}finally{
 if(session)await fetch(base+"/api/living-room/interaction/"+session+"/stop",{method:"POST"});
 await browser.close();
}
