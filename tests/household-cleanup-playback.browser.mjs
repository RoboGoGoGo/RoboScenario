import assert from 'node:assert/strict';
import { mkdir, writeFile } from 'node:fs/promises';
const { chromium } = await import(process.env.ROBOSCENARIO_PLAYWRIGHT_MODULE || 'playwright');
const base = process.env.ROBOSCENARIO_TEST_URL, id = process.env.ROBOSCENARIO_CLEANUP_RECORDING_ID;
assert(base && id, 'Set the app URL and completed native recording ID.');
const out = process.env.ROBOSCENARIO_TEST_OUTPUT || 'runs/household-cleanup-playback-browser';
await mkdir(out, { recursive: true });
const browser = await chromium.launch({ headless: true,
  ...(process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE ? { executablePath: process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE } : {}),
  args: ['--no-sandbox', '--disable-dev-shm-usage'] });
const report = { scope: 'Playback of an imported, unchanged completed native qualification recording. No additional execution credit.' };
try {
  const page = await browser.newPage({ viewport: { width: 1440, height: 1000 } });
  const errors = []; page.on('pageerror', e => errors.push(e.message));
  await page.addInitScript(identity => localStorage.setItem('roboscenario.living-room.robot-trial', identity), id);
  await page.goto(base + '/living-room');
  await page.waitForFunction(() => document.querySelector('#view-label').textContent.includes('Final frame'));
  await page.getByRole('tab', { name: 'Room controls', exact: true }).click();
  await page.waitForFunction(() => document.querySelector('#frame').complete && document.querySelector('#frame').naturalWidth > 0);
  assert.match(await page.locator('#view-label').textContent(), /6\/6 toys put away/);
  assert.match(await page.locator('#robot-status').textContent(), /All six toys put away.*6\/6 toys placed.*settling passed/);
  assert.doesNotMatch(await page.locator('#robot-status').textContent(), /undefined|NaN|different task version/);
  assert.match(await page.locator('#frame').getAttribute('src'), /cleanup-trials\/.*\/frame\?/);
  await page.screenshot({ path: out + '/final-native-frame.png', fullPage: true });
  await page.getByRole('button', { name: 'Replay recording', exact: true }).click();
  await page.waitForFunction(() => document.querySelector('#frame').src.endsWith('/recording') && document.querySelector('#frame').complete);
  assert.match(await page.locator('#view-label').textContent(), /Recorded mobile toy cleanup.*5×/);
  const job = await (await page.request.get(base + '/api/runs/' + id)).json();
  assert(job.summary.passed && job.summary.camera_samples === 2034);
  assert(job.origin.kind.includes('qualification'));
  assert.deepEqual(errors, []); report.passed = true; report.job = id;
} finally {
  await writeFile(out + '/summary.json', JSON.stringify(report, null, 2) + '\n');
  await browser.close();
}
