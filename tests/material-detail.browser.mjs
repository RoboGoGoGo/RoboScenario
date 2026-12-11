// Native cloth snapshot, paused heartbeat, return to live view; no saved jobs.
import assert from 'node:assert/strict';
const {chromium}=await import(process.env.ROBOSCENARIO_PLAYWRIGHT_MODULE||'playwright');
const base=process.env.ROBOSCENARIO_TEST_URL;assert(base,'Set ROBOSCENARIO_TEST_URL.');
const browser=await chromium.launch({headless:true,...(process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE?{executablePath:process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE}:{}),args:['--no-sandbox','--disable-dev-shm-usage']});
let session;const mode=process.env.ROBOSCENARIO_MATERIAL_TEST_MODE||'cloth';assert(['cloth','fiber','liquid'].includes(mode));
try{
 const page=await browser.newPage(),errors=[];page.on('pageerror',e=>errors.push(e.message));
 const before=await(await page.request.get(base+'/api/runs')).json();
 await page.goto(base+'/materials?mode='+mode);
 let started=page.waitForResponse(r=>r.url().endsWith('/api/materials/interaction')&&r.status()===201,{timeout:120000});
 await page.getByRole('button',{name:'Open material view',exact:true}).click();
 session=(await(await started).json()).session;
 for(let i=0;i<(mode==='liquid'?2:20);i++){
  const r=await page.request.post(`${base}/api/materials/interaction/${session}`,{data:{steps:5}});
  assert.equal(r.status(),200);assert((await r.json()).metrics.finite);
 }
 const wide=await(await page.request.post(`${base}/api/materials/interaction/${session}`,{data:{action:'frame'}})).json();
 const moved=page.waitForResponse(r=>r.url().endsWith('/'+session)&&r.request().postDataJSON()?.camera==='material');
 await page.getByRole('button',{name:'Material close-up',exact:true}).click();
 const native=await(await moved).json();assert.equal(native.camera,'material');assert.equal(native.time_s,wide.time_s);
 const response=page.waitForResponse(r=>r.url().endsWith('/'+session)&&r.request().postDataJSON()?.action==='detail',{timeout:120000});
 await page.getByRole('button',{name:'Detailed snapshot',exact:true}).click();
 const r=await response,detail=await r.json();assert.equal(r.status(),200,JSON.stringify({error:detail.detail}));
 assert.equal(detail.recording,false);assert.equal(detail.rendering.samples,32);assert(detail.rendering.denoised);
 assert.equal(detail.time_s,native.time_s);assert.equal(detail.rendering.simulation_time_s,native.time_s);
 if(mode==='liquid'){assert.equal(detail.rendering.rigid_meshes,7);assert(detail.rendering.liquid_triangles>5000);}
 await page.waitForFunction(()=>!document.querySelector('#detail-note').hidden);
 if(process.env.ROBOSCENARIO_MATERIAL_SNAPSHOT_PREVIEW)await page.locator('#frame').screenshot({path:process.env.ROBOSCENARIO_MATERIAL_SNAPSHOT_PREVIEW});
 const image=await page.locator('#frame').getAttribute('src');
 await page.waitForTimeout(33000);
 assert.equal(await page.locator('#frame').getAttribute('src'),image,'Paused heartbeat must preserve the detailed snapshot.');
 const paused=await(await page.request.post(`${base}/api/materials/interaction/${session}`,{data:{action:'frame'}})).json();
 assert.equal(paused.time_s,native.time_s);
 const stepped=page.waitForResponse(r=>r.url().endsWith('/'+session)&&r.request().postDataJSON()?.steps===4);
 await page.getByRole('button',{name:'Step physics',exact:true}).click();
 assert(!('rendering' in await(await stepped).json()));
 await page.waitForFunction(()=>document.querySelector('#detail-note').hidden);
 await page.setViewportSize({width:390,height:844});
 assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
 assert(await page.evaluate(()=>{const panel=document.querySelector('.controls').getBoundingClientRect(),note=document.querySelector('#material-note').getBoundingClientRect(),status=document.querySelector('#status').getBoundingClientRect();return note.bottom<=panel.bottom&&status.top>=panel.bottom;}));
 await page.getByRole('button',{name:'Close view',exact:true}).click();
 await page.waitForFunction(()=>!document.querySelector('#open').hidden);session=null;
 // An older still-running backend must not advertise a command it cannot accept.
 await page.route('**/api/app',route=>route.fulfill({json:{product:'roboscenario',api_revision:'roboscenario-platform-v36'}}));
 await page.goto(base+'/materials?mode='+mode);
 started=page.waitForResponse(r=>r.url().endsWith('/api/materials/interaction')&&r.status()===201);
 await page.getByRole('button',{name:'Open material view',exact:true}).click();session=(await(await started).json()).session;
 assert(await page.locator('#detail').isHidden());
 assert(await page.locator('#camera-actions').isHidden());
 assert.deepEqual(await(await page.request.get(base+'/api/runs')).json(),before);assert.deepEqual(errors,[]);
 console.log(JSON.stringify({passed:true,native_material:mode,physics_unchanged:true,paused_snapshot_preserved:true,older_backend_compatible:true,no_saved_runs:true,render_seconds:detail.rendering.wall_seconds}));
}finally{if(session)await fetch(`${base}/api/materials/interaction/${session}/stop`,{method:'POST'});await browser.close();}
