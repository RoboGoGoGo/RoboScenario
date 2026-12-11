import assert from 'node:assert/strict';
import { access, mkdir, writeFile } from 'node:fs/promises';
import { join } from 'node:path';
const { chromium } = await import(process.env.ROBOSCENARIO_PLAYWRIGHT_MODULE || 'playwright');
const base = process.env.ROBOSCENARIO_TEST_URL, workspace = process.env.ROBOSCENARIO_TEST_WORKSPACE;
assert(base && workspace, 'Set the local app URL and its workspace for the cancellation test.');
const out = process.env.ROBOSCENARIO_TEST_OUTPUT || 'runs/household-robot-controls-browser';
await mkdir(out, { recursive: true });
const browser = await chromium.launch({ headless: true,
  ...(process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE ? { executablePath: process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE } : {}),
  args: ['--no-sandbox', '--disable-dev-shm-usage'] });
try {
  const page = await browser.newPage();
  const errors = []; page.on('pageerror', e => errors.push(e.message));
  await page.goto(base + '/living-room');
  await page.waitForFunction(() => !document.querySelector('#start').disabled);
  await page.getByRole('button', { name: 'Start live view', exact: true }).click();
  await page.waitForFunction(() => !document.querySelector('#stop').hidden, null, { timeout: 125000 });
  await page.getByRole('tab', { name: 'Room controls', exact: true }).click();
  assert(await page.locator('#robot-run').isDisabled());
  const denied = await page.request.post(base + '/api/living-room/robot-trials', { data: { seed: 4101, asset: 'robot-toy', goal: 'lift' } });
  assert.equal(denied.status(), 409);
  await page.getByRole('button', { name: 'End live view', exact: true }).click();
  await page.waitForFunction(() => !document.querySelector('#robot-run').disabled);
  const created = page.waitForResponse(r => r.status() === 201 && r.url().endsWith('/robot-trials'));
  await page.getByRole('button', { name: 'Run robot trial', exact: true }).click();
  const job = await (await created).json();
  const initial = join(workspace, 'jobs', job.id, 'data', 'seed-4101', 'initial.png');
  let found = false;
  for (let i = 0; i < 100; i++) {
    try { await access(initial); found = true; break; } catch {}
    await new Promise(resolve => setTimeout(resolve, 1000));
  }
  assert(found, 'The native loop must start before exercising its recording cancellation fence.');
  await page.getByRole('button', { name: 'Stop trial', exact: true }).click();
  await page.waitForFunction(() => /Robot trial stopped/.test(document.querySelector('#robot-status').textContent), null, { timeout: 25000 });
  const result = await (await page.request.get(base + '/api/runs/' + job.id)).json();
  assert.equal(result.status, 'cancelled');
  assert.equal(result.summary.runs[0].end_reason, 'cancelled');
  assert(result.summary.runs[0].steps > 0);
  assert((await page.request.get(`${base}/api/runs/${job.id}/files/episode.rwepisode`)).ok());
  await page.goto(`${base}/lab?run=${job.id}#runs`);
  await page.waitForFunction(() => document.querySelector('#log').textContent.includes('controller'));
  assert(await page.locator('#reuse-scene').isDisabled());
  assert(await page.locator('#export-dataset').evaluate(el => el.classList.contains('hidden')));
  assert.match(await page.locator('#episode-rows').textContent(), /Scripted robot trial/);
  assert.deepEqual(errors, []);
  await page.screenshot({ path: out + '/cancelled-trial-history.png' });
  await writeFile(out + '/result.json', JSON.stringify({ passed: true, job: job.id, summary: result.summary }, null, 2));
  console.log('Manual/robot exclusion, graceful native recording cancellation and run history passed.');
} finally { await browser.close(); }
