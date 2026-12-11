// Native interactive checks. Creates no saved robot job, episode or dataset.
import assert from 'node:assert/strict';
const {chromium}=await import(process.env.ROBOSCENARIO_PLAYWRIGHT_MODULE || 'playwright');
const base=process.env.ROBOSCENARIO_TEST_URL;assert(base,'Set ROBOSCENARIO_TEST_URL.');
const mode=process.env.ROBOSCENARIO_MATERIAL_TEST_MODE || 'fiber';
assert(['fiber','cloth','liquid'].includes(mode));
const browser=await chromium.launch({headless:true,...(process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE?{executablePath:process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE}:{}),args:['--no-sandbox','--disable-dev-shm-usage']});
let session;
try {
 const page=await browser.newPage({viewport:{width:1440,height:1000}}),errors=[];
 page.on('pageerror',e=>errors.push(e.message));
 const before=await(await page.request.get(base+'/api/runs')).json();
 await page.goto(`${base}/materials?mode=${mode}`);
 const opened=page.waitForResponse(r=>r.url().endsWith('/api/materials/interaction')&&r.status()===201,{timeout:360000});
 await page.getByRole('button',{name:'Open material view',exact:true}).click();
 const first=await(await opened).json();session=first.session;
 assert.equal(first.recording,false);assert.equal(first.mode,mode);assert(first.metrics.finite);
 await page.waitForFunction(()=>document.querySelector('#frame').naturalWidth===768&&!document.querySelector('#step').disabled);
 await page.locator('#target').fill(mode==='liquid'?'0.2':'0.12');
 const stepped=page.waitForResponse(r=>r.url().endsWith('/'+session)&&r.request().postDataJSON()?.steps===4);
 await page.getByRole('button',{name:'Step physics',exact:true}).click();
 let state=await(await stepped).json();
 // A loaded support can initially sag under gravity before its reference
 // exceeds the load. Wait for actual native lift rather than a visual change.
 for(let i=0;i<5&&state.metrics.fixture_position<=first.metrics.fixture_position;i++){
  await page.waitForFunction(()=>!document.querySelector('#step').disabled);
  const next=page.waitForResponse(r=>r.url().endsWith('/'+session)&&r.request().postDataJSON()?.steps===4);
  await page.getByRole('button',{name:'Step physics',exact:true}).click();state=await(await next).json();
 }
 assert(state.time_s>first.time_s);assert(state.metrics.finite);assert(state.metrics.fixture_position>first.metrics.fixture_position);
 assert(state.metrics.actuator_reference<state.target,'Fixture reference must approach a distant target gradually');
 if(mode==='liquid'){
  assert.equal(first.metrics.particles,2340);assert.equal(first.metrics.particle_spacing_m,.008);
  const q=state.metrics.solver_quality;
  assert(q.finite&&q.density_solve_converged);
  assert(q.sample_time_s<state.time_s&&state.time_s-q.sample_time_s<.003);
  assert(q.mean_density_residual_percent<=.1001);
  await page.waitForFunction(()=>document.querySelector('#metrics').textContent.includes('Mean density residual'));
 }
 await page.waitForFunction(()=>!document.querySelector('#step').disabled);
 await page.getByRole('button',{name:'Run physics',exact:true}).click();
 await page.getByRole('button',{name:'Pause physics',exact:true}).click();
 await page.waitForFunction(()=>!document.querySelector('#step').disabled,{},{timeout:40000});
 await page.setViewportSize({width:390,height:844});
 assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
 assert(await page.evaluate(()=>{const panel=document.querySelector('.controls').getBoundingClientRect(),note=document.querySelector('#material-note').getBoundingClientRect(),status=document.querySelector('#status').getBoundingClientRect();return note.bottom<=panel.bottom&&status.top>=panel.bottom;}),'Material controls and status must not overlap on a phone');
 if(process.env.ROBOSCENARIO_MATERIAL_SCREENSHOT)await page.screenshot({path:process.env.ROBOSCENARIO_MATERIAL_SCREENSHOT,fullPage:true});
 await page.getByRole('button',{name:'Reset scene',exact:true}).click();
 await page.waitForFunction(()=>!document.querySelector('#step').disabled);
 await page.getByRole('button',{name:'Close view',exact:true}).click();session=null;
 assert.deepEqual(await(await page.request.get(base+'/api/runs')).json(),before);
 assert.deepEqual(errors,[]);console.log(JSON.stringify({passed:true,mode,no_saved_runs:true}));
} finally {if(session)await fetch(`${base}/api/materials/interaction/${session}/stop`,{method:'POST'});await browser.close();}
