// Standard launcher and completion feedback after promotion. No recordings/jobs.
import assert from "node:assert/strict";
import {mkdir,writeFile} from "node:fs/promises";
const {chromium}=await import(process.env.ROBOSCENARIO_PLAYWRIGHT_MODULE||"playwright");
const base=process.env.ROBOSCENARIO_TEST_URL, output=process.env.ROBOSCENARIO_TEST_OUTPUT;
assert(base&&output);await mkdir(output,{recursive:true});
const browser=await chromium.launch({headless:true,executablePath:process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE,args:["--no-sandbox","--disable-dev-shm-usage"]});
let session;
try {
 const page=await browser.newPage({viewport:{width:1440,height:1000}}), errors=[];
 page.on("pageerror",error=>errors.push(error.message));
 const before=await (await page.request.get(base+"/api/runs")).json();
 const scene=await (await page.request.get(base+"/api/laundry")).json();
 await page.goto(base+"/laundry");
 assert(await page.locator('script[src="/assets/laundry-web.js?v=35"]').count());
 await page.waitForFunction(()=>!document.querySelector("#start").disabled);
 const started=page.waitForResponse(response=>response.status()===201&&response.url().endsWith("/interaction"),{timeout:120000});
 await page.locator("#start").click();const initial=await (await started).json();session=initial.session;
 const ready=()=>page.waitForFunction(()=>document.querySelector("#studio").getAttribute("aria-busy")==="false",null,{timeout:120000});
 await ready();assert.equal(initial.native_backend,"mujoco-4.1.0");
 assert.deepEqual(initial.scene_identity,scene.scene_identity);
 assert(initial.assets.every(asset=>asset.supported));
 await page.locator("#zone-choices").selectOption("all");
 await page.locator("#fixture-group").evaluate(element=>element.open=true);
 await page.locator('[data-asset="sink"]').click();await ready();
 await page.locator("#asset-open").click();await ready();
 await page.waitForFunction(()=>document.querySelector("#message").textContent==="Tap reached its target.",null,{timeout:180000});
 assert(parseFloat(await page.locator("#asset-status").textContent())>70);
 await page.screenshot({path:output+"/standard-launcher-and-feedback.png",fullPage:true});
 await page.locator("#stop").click();await ready();session=null;
 assert.deepEqual(await (await page.request.get(base+"/api/runs")).json(),before);
 assert.deepEqual(errors,[]);
 const result={passed:true,scene_identity:scene.scene_identity,standard_launcher:true,completion_message:true,new_jobs:0,recording:false};
 await writeFile(output+"/evidence.json",JSON.stringify(result,null,2)+"\n");console.log(JSON.stringify(result));
}finally{
 if(session)await fetch(base+"/api/laundry/interaction/"+session+"/stop",{method:"POST"});
 await browser.close();
}
