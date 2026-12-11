import assert from 'node:assert/strict';
import { mkdir, writeFile } from 'node:fs/promises';
const { chromium } = await import(process.env.ROBOSCENARIO_PLAYWRIGHT_MODULE || 'playwright');
const base = process.env.ROBOSCENARIO_TEST_URL;
assert(base, 'Set ROBOSCENARIO_TEST_URL.');
const out = process.env.ROBOSCENARIO_TEST_OUTPUT || 'runs/household-cleanup-browser';
await mkdir(out, { recursive: true });
const browser = await chromium.launch({ headless: true,
  ...(process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE ? { executablePath: process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE } : {}),
  args: ['--no-sandbox', '--disable-dev-shm-usage'] });
const report = { scope: 'Native browser start/watch/reload/cancel; no completed-cleanup success credit.' };
try {
  const page = await browser.newPage({ viewport: { width: 1440, height: 1000 } });
  const errors = []; page.on('pageerror', error => errors.push(error.message));
  await page.goto(base + '/living-room');
  await page.waitForFunction(() => !document.querySelector('#start').disabled);
  await page.getByRole('tab', { name: 'Room controls', exact: true }).click();
  await page.getByRole('button', { name: 'Clean up all six toys', exact: true }).waitFor();
  const created = page.waitForResponse(r => r.status() === 201 && r.url().endsWith('/cleanup-trials'));
  await page.getByRole('button', { name: 'Clean up all six toys', exact: true }).click();
  const job = await (await created).json(); report.job = job.id;
  await page.waitForFunction(() => !document.querySelector('#robot-stop').hidden);
  assert(await page.locator('#start').isDisabled());
  assert(await page.locator('#robot-run').isDisabled());
  await page.waitForFunction(() => document.querySelector('#frame').src.includes('/cleanup-trials/')
    && document.querySelector('#frame').complete && document.querySelector('#frame').naturalWidth > 0,
    null, { timeout: 120000 });
  await page.waitForFunction(() => document.querySelector('#view-label').textContent.includes('Live'), null, { timeout: 60000 });
  assert.match(await page.locator('#view-label').textContent(), /mobile robot/);
  assert.doesNotMatch(await page.locator('#robot-status').textContent(), /undefined|NaN/);
  await page.screenshot({ path: out + '/native-running.png', fullPage: true });
  await page.reload();
  await page.getByRole('tab', { name: 'Room controls', exact: true }).click();
  await page.waitForFunction(() => !document.querySelector('#robot-stop').hidden);
  await page.getByRole('button', { name: 'Stop trial', exact: true }).click();
  await page.waitForFunction(() => document.querySelector('#robot-status').textContent.includes('Cleanup stopped'), null, { timeout: 60000 });
  const saved = await (await page.request.get(base + '/api/runs/' + job.id)).json();
  assert.equal(saved.status, 'cancelled');
  assert(saved.summary.cancelled && !saved.summary.passed && !saved.summary.source_changed);
  assert(saved.summary.steps > 0 && saved.summary.camera_samples > 0);
  assert.equal(saved.summary.native_resets_between_tasks, 0);
  const trace = await (await page.request.get(base + '/api/runs/' + job.id + '/files/trace.json')).json();
  assert.equal(trace.length, saved.summary.steps);
  assert.equal(await page.locator('#robot-episode').textContent(), 'Native trace');
  await page.setViewportSize({ width: 390, height: 844 });
  await page.screenshot({ path: out + '/mobile.png', fullPage: true });
  assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1));
  await page.goto(base + '/bedroom');
  await page.waitForFunction(() => !document.querySelector('#start').disabled);
  await page.getByRole('tab', { name: 'Room controls', exact: true }).click();
  assert(!(await page.getByRole('button', { name: 'Clean up all six toys', exact: true }).isVisible()));
  assert.deepEqual(errors, []);
  report.passed = true; report.steps = saved.summary.steps; report.camera_samples = saved.summary.camera_samples;
} finally {
  await writeFile(out + '/summary.json', JSON.stringify(report, null, 2) + '\n');
  await browser.close();
}
