// Full-detail clock, native hand motion and physical handling; no saved runs.
import assert from 'node:assert/strict';
const {chromium}=await import(process.env.ROBOSCENARIO_PLAYWRIGHT_MODULE||'playwright');
const base=process.env.ROBOSCENARIO_TEST_URL;assert(base,'Set ROBOSCENARIO_TEST_URL.');
const browser=await chromium.launch({headless:true,...(process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE?{executablePath:process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE}:{}),args:['--no-sandbox','--disable-dev-shm-usage']});
let session;
try{
 const page=await browser.newPage({viewport:{width:1440,height:1000}}),errors=[];
 page.on('pageerror',e=>errors.push(e.message));
 const before=await(await page.request.get(base+'/api/runs')).json();
 async function ready(){await page.waitForFunction(()=>document.querySelector('#studio').getAttribute('aria-busy')==='false',null,{timeout:125000});assert.notEqual(await page.locator('#message').getAttribute('data-error'),'true',await page.locator('#message').textContent());}
 await page.goto(base+'/bedroom');await ready();
 await page.getByRole('tab',{name:'Assets',exact:true}).click();
 await page.locator('#asset-search').fill('');await page.locator('#zone-choices').selectOption('all');
 await page.locator('[data-asset="alarm-clock"]').click();await ready();
 assert.equal(await page.locator('#asset-name').textContent(),'Twin-bell bedside clock');
 const started=page.waitForResponse(r=>r.url().endsWith('/api/bedroom/interaction')&&r.status()===201,{timeout:120000});
 const picked=page.waitForResponse(r=>r.url().includes('/api/bedroom/interaction/')&&r.request().postDataJSON()?.action==='pick',{timeout:120000});
 await page.getByRole('button',{name:'Pick up',exact:true}).click();
 const initial=await(await started).json();session=initial.session;
 const held=await(await picked).json();await ready();
 const clock=value=>value.assets.find(x=>x.id==='alarm-clock');
 assert.equal(held.held,'alarm-clock');assert.equal(clock(held).supported,false);
 assert(clock(held).position[2]-clock(initial).position[2]>.12);
 assert(Math.abs(clock(held).mass_kg-.22)<1e-8);
 const a=clock(initial).mechanism,b=clock(held).mechanism;
 const elapsed=b.simulation_time_s-a.simulation_time_s;
 assert(elapsed>0); // The bounded pickup exits as soon as its target is reached.
 assert(Math.abs(b.hands.seconds.angle_rad-a.hands.seconds.angle_rad-elapsed*2*Math.PI/60)<.001);
 const detail=page.waitForResponse(r=>r.url().endsWith('/'+session)&&r.request().postDataJSON()?.action==='detail',{timeout:120000});
 await page.getByRole('button',{name:'Detailed snapshot',exact:true}).click();
 const response=await detail,snapshot=await response.json();assert.equal(response.status(),200,JSON.stringify({detail:snapshot.detail}));
 assert(snapshot.rendering.denoised&&snapshot.rendering.samples===32);
 assert.equal(clock(snapshot).mechanism.simulation_time_s,b.simulation_time_s);await ready();
 if(process.env.ROBOSCENARIO_CLOCK_SCREENSHOT)await page.screenshot({path:process.env.ROBOSCENARIO_CLOCK_SCREENSHOT,fullPage:true});
 const placed=page.waitForResponse(r=>r.url().endsWith('/'+session)&&r.request().postDataJSON()?.action==='place',{timeout:120000});
 await page.getByRole('button',{name:'Place',exact:true}).click();
 const settled=await(await placed).json();await ready();assert.equal(settled.held,null);assert(clock(settled).supported);
 await page.setViewportSize({width:390,height:844});assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
 await page.getByRole('button',{name:'End live view',exact:true}).click();await ready();session=null;
 assert.deepEqual(await(await page.request.get(base+'/api/runs')).json(),before);assert.deepEqual(errors,[]);
 console.log(JSON.stringify({passed:true,native_clock_hand_motion:true,physical_pick_and_place:true,current_native_snapshot:true,no_saved_runs:true}));
}finally{if(session)await fetch(`${base}/api/bedroom/interaction/${session}/stop`,{method:'POST'});await browser.close();}
