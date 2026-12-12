// Read-only offline inspector: all rooms, all channels, desktop and phone.
import assert from 'node:assert/strict';
import {mkdir,writeFile} from 'node:fs/promises';
import {pathToFileURL} from 'node:url';
import path from 'node:path';

const {chromium}=await import(process.env.ROBOSCENARIO_PLAYWRIGHT_MODULE||'playwright');
const root=process.env.ROBOSCENARIO_OBSERVATION_DIR;
const output=process.env.ROBOSCENARIO_TEST_OUTPUT;
assert(root&&output,'Set the observation directory and a new output directory');
await mkdir(output,{recursive:false});
const browser=await chromium.launch({headless:true,
  executablePath:process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE,
  args:['--no-sandbox','--disable-dev-shm-usage']});
try{
  const page=await browser.newPage({viewport:{width:1440,height:1000}});
  const errors=[];page.on('pageerror',error=>errors.push(error.message));
  const rows=[];
  await page.goto(pathToFileURL(path.resolve(root,'index.html')).href);
  assert.equal(await page.locator('main article').count(),3);
  await page.screenshot({path:path.join(output,'all-rooms.png'),fullPage:true});
  for(const room of ['living-room','bedroom','laundry']){
    await page.setViewportSize({width:1440,height:1000});
    await page.goto(pathToFileURL(path.resolve(root,room,'index.html')).href);
    await page.waitForFunction(()=>Array.from(document.querySelectorAll('article img')).every(img=>img.complete&&img.naturalWidth>0));
    const cards=page.locator('article');assert.equal(await cards.count(),3);
    for(let index=0;index<3;index++){
      const card=cards.nth(index);
      for(const channel of ['Depth','Normals','Objects','RGB']){
        await card.getByRole('button',{name:channel,exact:true}).click();
        assert.equal(await card.locator('img').getAttribute('alt'),channel+' observation');
        await page.waitForFunction(()=>Array.from(document.querySelectorAll('article img')).every(img=>img.complete&&img.naturalWidth>0));
      }
    }
    await page.screenshot({path:path.join(output,room+'-desktop.png'),fullPage:true});
    await page.setViewportSize({width:390,height:844});
    assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
    await page.screenshot({path:path.join(output,room+'-phone.png'),fullPage:true});
    rows.push({room,cameras:3,channels:4,phoneOverflow:false});
  }
  assert.deepEqual(errors,[]);
  await writeFile(path.join(output,'evidence.json'),JSON.stringify({passed:true,rooms:rows,pageErrors:errors},null,2)+'\n');
  console.log(JSON.stringify({passed:true,rooms:rows}));
}finally{await browser.close();}
