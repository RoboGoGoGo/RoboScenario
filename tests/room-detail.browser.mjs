// Render the current room in memory, return to interactive view, record no jobs.
import assert from 'node:assert/strict';
const {chromium}=await import(process.env.ROBOSCENARIO_PLAYWRIGHT_MODULE || 'playwright');
const base=process.env.ROBOSCENARIO_TEST_URL;assert(base,'Set ROBOSCENARIO_TEST_URL.');
const browser=await chromium.launch({headless:true,...(process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE?{executablePath:process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE}:{}),args:['--no-sandbox','--disable-dev-shm-usage']});
const kind=process.env.ROBOSCENARIO_DETAIL_ROOM||'living-room';assert(['living-room','bedroom','laundry'].includes(kind));
let session;
try {
 const page=await browser.newPage(),errors=[];page.on('pageerror',e=>errors.push(e.message));
 const before=await(await page.request.get(base+'/api/runs')).json();
 await page.goto(base+'/'+kind);
 const started=page.waitForResponse(r=>r.url().endsWith('/api/'+kind+'/interaction')&&r.status()===201,{timeout:120000});
 await page.getByRole('button',{name:'Detailed snapshot',exact:true}).click();
 session=(await(await started).json()).session;
 const snapshot=await page.waitForResponse(r=>r.url().endsWith('/'+session)&&r.request().postDataJSON()?.action==='detail',{timeout:120000});
 const rendered=await snapshot.json();assert.equal(snapshot.status(),200,JSON.stringify(rendered));
 assert(rendered.rendering?.denoised);assert.equal(rendered.rendering.samples,32);
 await page.waitForFunction(()=>document.querySelector('#view-label').textContent.includes('Detailed snapshot'));
 if(process.env.ROBOSCENARIO_DETAIL_SCREENSHOT)await page.screenshot({path:process.env.ROBOSCENARIO_DETAIL_SCREENSHOT,fullPage:true});
 const camera=page.waitForResponse(r=>r.url().endsWith('/'+session)&&r.request().postDataJSON()?.camera==='left');
 await page.getByRole('button',{name:'Rotate left',exact:true}).click();
 assert(!('rendering' in await(await camera).json()));
 assert.deepEqual(await(await page.request.get(base+'/api/runs')).json(),before);
 assert.deepEqual(errors,[]);console.log(JSON.stringify({passed:true,kind,current_native_state:true,no_saved_runs:true}));
} finally {if(session)await fetch(`${base}/api/${kind}/interaction/${session}/stop`,{method:'POST'});await browser.close();}
