import assert from 'node:assert/strict';
import { mkdir, writeFile } from 'node:fs/promises';
const { chromium } = await import(process.env.ROBOSCENARIO_PLAYWRIGHT_MODULE || 'playwright');
const base = process.env.ROBOSCENARIO_TEST_URL;
assert(base, 'Set ROBOSCENARIO_TEST_URL to the local app.');
const out = process.env.ROBOSCENARIO_TEST_OUTPUT || 'runs/household-robot-browser';
await mkdir(out, { recursive: true });
const browser = await chromium.launch({ headless: true,
  ...(process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE ? { executablePath: process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE } : {}),
  args: ['--no-sandbox', '--disable-dev-shm-usage'] });
const report = [];
const trialSeed = process.env.ROBOSCENARIO_ROBOT_SEED;
const placementAsset = process.env.ROBOSCENARIO_ROBOT_PLACEMENT_ASSET || "toy-train";
const livingFixture = process.env.ROBOSCENARIO_ROBOT_FIXTURE_ASSET || "toy-chest";
const inspectPlacement = process.env.ROBOSCENARIO_ROBOT_PLACEMENT_TRIALS === '1';
const inspectFixtures = process.env.ROBOSCENARIO_ROBOT_FIXTURE_TRIALS === '1';
const inspectAssets = process.env.ROBOSCENARIO_ROBOT_ASSET_TRIALS === '1';
try {
  for (const kind of inspectPlacement ? ['living-room'] : ['living-room', 'bedroom']) {
    const page = await browser.newPage({ viewport: { width: 1440, height: 1000 } });
    const errors = []; page.on('pageerror', e => errors.push(e.message));
    await page.goto(base + '/' + kind);
    await page.waitForFunction(() => !document.querySelector('#start').disabled);
    if (trialSeed) {
      await page.getByRole('tab', { name: 'Room controls', exact: true }).click();
      await page.locator('#seed').selectOption(trialSeed);
      await page.getByRole('tab', { name: 'Assets', exact: true }).click();
    }
    const fixtureGoal = kind === 'living-room' ? process.env.ROBOSCENARIO_ROBOT_FIXTURE_GOAL || 'open' : process.env.ROBOSCENARIO_BEDROOM_FIXTURE_GOAL || 'close';
    const created = page.waitForResponse(r => r.status() === 201 && r.url().endsWith('/robot-trials'));
    if (inspectPlacement) {
      await page.locator('#asset-search').fill(placementAsset === 'play-ball' ? 'Striped play ball' : 'Wooden toy train');
      await page.locator(`[data-asset="${placementAsset}"]`).click();
      await page.getByRole('button', { name: 'Robot: put in basket', exact: true }).click();
    } else if (inspectFixtures) {
      await page.locator('#fixture-group').evaluate(el => el.open = true);
      await page.locator(`[data-asset="${kind === 'living-room' ? livingFixture : 'wardrobe-right'}"]`).click();
      await page.getByRole('button', { name: fixtureGoal === 'open' ? 'Robot: open' : 'Robot: close', exact: true }).click();
    } else if (inspectAssets) {
      await page.locator('#asset-search').fill(kind === 'living-room' ? 'Design magazine' : 'Oak desk chair');
      await page.locator(`[data-asset="${kind === 'living-room' ? 'magazine' : 'desk-chair'}"]`).click();
      await page.getByRole('button', { name: 'Robot: push', exact: true }).click();
    } else {
      await page.getByRole('tab', { name: 'Room controls', exact: true }).click();
      await page.getByRole('button', { name: 'Run robot trial', exact: true }).click();
    }
    const job = await (await created).json();
    await page.waitForFunction(() => !document.querySelector('#robot-stop').hidden);
    assert(await page.locator('#start').isDisabled());
    await page.waitForFunction(() => document.querySelector('#robot-status').textContent.includes('Preparing the robot scene'), null, { timeout: 30000 });
    assert(await page.locator('#robot-watch').isHidden(), 'Preparing must not offer an empty robot camera.');
    assert.doesNotMatch(await page.locator('#view-label').textContent(), /Live.*Panda/);
    await page.waitForFunction(() => document.querySelector('#frame').src.includes('/frame?') && document.querySelector('#frame').complete && document.querySelector('#frame').naturalWidth > 0, null, { timeout: 120000 });
    assert.match(await page.locator('#view-label').textContent(), /Live.*Panda/);
    await page.reload();
    await page.getByRole('tab', { name: 'Room controls', exact: true }).click();
    await page.waitForFunction(() => /Robot trial passed/.test(document.querySelector('#robot-status').textContent), null, { timeout: 180000 });
    await page.waitForFunction(() => document.querySelector('#frame').complete && document.querySelector('#frame').naturalWidth > 0 && document.querySelector('#view-label').textContent.includes('Recorded'));
    assert.match(await page.locator('#robot-status').textContent(), inspectPlacement ? /Grasp passed; lift passed;.*Placement passed/ : inspectFixtures ? /Storage passed;.*open; travel.*Handle contact passed/ : inspectAssets ? /Movement passed;.*cm forward/ : /Grasp passed; lift passed/);
    assert.match(await page.locator('#frame').getAttribute('src'), /recording$/);
    const result = await (await page.request.get(base + '/api/runs/' + job.id)).json();
    assert.equal(result.summary.successes, 1);
    const catalog = await (await page.request.get(base + '/api/' + kind)).json();
    const selectedTask = catalog.robot_trials[Number(await page.locator('#robot-task').inputValue())];
    assert.equal(selectedTask.asset, job.asset);
    assert.equal(selectedTask.goal, job.goal);
    assert.equal(Number(await page.locator('#seed').inputValue()), job.seed);
    if (inspectFixtures) {
      assert.equal(result.goal, fixtureGoal);
      const trial = await (await page.request.get(`${base}/api/runs/${job.id}/files/trial.json`)).json();
      assert.equal(trial.environment.state_names.length, 74);
      assert.equal(trial.environment.action_names.length, 8);
      assert(trial.fixture_passed && trial.handle_contact_passed && trial.physics_valid);
      assert(trial.trace.at(-1).released && trial.trace.at(-1).handle_distance_m >= .08);
      assert(trial.fixture_travel > (kind === 'living-room' ? 1.2 : .8));
      assert(fixtureGoal === 'open' ? trial.fixture_fraction >= .85 : trial.fixture_fraction <= .05);
      assert(trial.trace.every(s => !s.manual_assistance));
    }
    if (inspectPlacement) {
      assert.equal(result.goal, 'basket');
      assert.equal(result.asset, placementAsset);
      const trial = await (await page.request.get(`${base}/api/runs/${job.id}/files/trial.json`)).json();
      assert.equal(trial.environment.state_names.length, 71);
      assert.equal(trial.environment.action_names.length, 7);
      assert.equal(trial.environment.task_metadata.camera_sampling_hz, 4);
      const cameraSamples = Object.values(trial.trace.at(-1).camera_sample_counts)[0];
      assert(cameraSamples > trial.steps / 6 && cameraSamples < trial.steps / 3 + 5);
      assert(trial.trace.every(s => Object.values(s.camera_frame_age_s).every(age => age >= 0 && age <= .251)));
      assert(trial.grasp_passed && trial.lift_passed && trial.placement_passed && trial.physics_valid);
      assert(trial.trace.at(-1).inside && trial.trace.at(-1).supported && trial.trace.at(-1).released);
      assert(Number.isFinite(result.robot_progress.lift_m));
      for (const field of ['inside', 'supported', 'released', 'grasped']) assert.equal(result.robot_progress[field], trial.trace.at(-1)[field]);
    }
    if (inspectAssets) {
      assert.equal(result.goal, 'move');
      const trial = await (await page.request.get(`${base}/api/runs/${job.id}/files/trial.json`)).json();
      assert.equal(trial.environment.state_names.length, 83);
      assert(trial.trace.at(-1).external_support && trial.trace.at(-1).released);
      assert(trial.move_progress_m >= .15);
    }
    for (const name of ['episode.rwepisode', 'trial.json', 'run.log']) {
      assert((await page.request.get(`${base}/api/runs/${job.id}/files/${name}`)).ok());
    }
    const wrongRoom = kind === 'bedroom' ? 'living-room' : 'bedroom';
    assert.equal((await page.request.get(`${base}/api/${wrongRoom}/robot-trials/${job.id}/recording`)).status(), 404);
    const finalFrame = await page.request.get(`${base}/api/${kind}/robot-trials/${job.id}/frame`);
    assert(finalFrame.ok());
    assert.match(finalFrame.headers()['content-type'], /image\/jpeg/);
    await writeFile(out + '/' + kind + '-robot-final.jpg', await finalFrame.body());
    await page.screenshot({ path: out + '/' + kind + '-robot.png' });
    await page.setViewportSize({ width: 390, height: 844 });
    assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
    const ratio = await page.locator('#frame').evaluate(el => el.getBoundingClientRect().width / el.getBoundingClientRect().height);
    assert(Math.abs(ratio - 1.5) < .03);
    await page.screenshot({ path: out + '/' + kind + '-robot-mobile.png' });
    await page.locator('[data-view="overview"]').click();
    await page.waitForFunction(() => !document.querySelector('#view-label').textContent.includes('Recorded'));
    assert.match(await page.locator('#frame').getAttribute('src'), /previews\/overview$/);
    assert.deepEqual(errors, []);
    report.push({ kind, job: job.id, passed: true, summary: result.summary });
    await writeFile(out + '/result.json', JSON.stringify(report, null, 2));
    await page.close();
    console.log(kind + ' scripted Panda trial, persisted recording, measurements and mobile layout passed.');
  }
} finally { await browser.close(); }
