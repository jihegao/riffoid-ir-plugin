import test from 'node:test';
import assert from 'node:assert/strict';
import { readFile, mkdtemp } from 'node:fs/promises';
import { join } from 'node:path';
import { tmpdir } from 'node:os';
import { execFileSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import { IrProject } from '../src/project.mjs';
import { executePlan } from '../browser/runtime.js';

test('Business IR preserves a calendar clock on one instance', async () => {
  const draft = JSON.parse(await readFile(new URL('../acceptance/fused-k2/business-ir.json', import.meta.url)));
  const components = draft.payload.sections.equipment_tree.collections.components;
  const [calendar, flight] = components[0].definition.instances;
  delete calendar.failure_rate_per_hour;
  calendar.failure_distribution = { distributionType: 'exponential', mtbf: 0.01, timeUnit: 'hour', timeBasis: 'calendar_hour' };
  flight.failure_rate_per_hour = 100;
  const source = process.env.RIFFOID_TEST_COMPILER_SOURCE;
  const compiler = source ? async (action, input, output) => {
    const script = fileURLToPath(new URL('../scripts/compiler.py', import.meta.url));
    const code = "import sys,runpy; sys.path.insert(0,sys.argv[1]); script=sys.argv[2]; sys.argv=[script,*sys.argv[3:]]; runpy.run_path(script,run_name='__main__')";
    try { return JSON.parse(execFileSync(process.env.RIFFOID_IR_PYTHON || 'python3', ['-c', code, source, script, action, input, ...(output ? [output] : [])], { encoding: 'utf8' })); }
    catch (error) { return JSON.parse(error.stdout || '{}'); }
  } : undefined;
  const project = new IrProject(await mkdtemp(join(process.env.RIFFOID_TEST_TMP || tmpdir(), 'riffoid-calendar-')), { ...(compiler ? { compiler } : {}) });
  for (const basis of ['calendar_hour', 'flight_hour']) {
    calendar.failure_distribution.timeBasis = basis;
    await project.write('model/business-ir.draft.json', draft);
    const checked = await project.check({ draftRef: 'model/business-ir.draft.json' });
    assert.equal(checked.status, 'passed', JSON.stringify(checked));
    const compiled = await project.compile({ sealedRef: checked.sealedRef });
    assert.equal(compiled.status, 'succeeded', JSON.stringify(compiled));
    const { plan } = await project.read(compiled.browserArtifactRef);
    assert.equal(plan.reliability_policy, basis === 'calendar_hour' ? 'instance-redundancy/v2-calendar' : 'instance-redundancy/v1');
    if (basis === 'calendar_hour') {
      assert.deepEqual(plan.failure_clocks, { 'radar-a': 'calendar_hour' });
      const planRef = await project.write('calendar-plan.json', plan);
      const reference = await project.compiler('reference', await project.path(planRef));
      assert.equal(reference.status, 'failed');
      assert.match(reference.diagnostics[0].message, /unsupported reliability policy/);
    }
    else assert.equal(plan.failure_clocks, undefined);
    const result = executePlan(plan, { seed: 0 });
    const beforeFlight = result.events.filter(event => event.kind === 'component_failed' && event.time < 20);
    if (basis === 'calendar_hour') assert.ok(beforeFlight.some(event => event.details.instance_template_id === 'radar-a'));
    else assert.deepEqual(beforeFlight, []);
    assert.ok(!beforeFlight.some(event => event.details.instance_template_id === 'radar-b'));
  }
  // A group-level clock is inherited only by instances that do not override
  // the group failure model with an explicit per-instance rate.
  components[0].definition.failure_distribution = { distributionType: 'exponential', mtbf: 0.01, timeUnit: 'hour', timeBasis: 'calendar_hour' };
  delete calendar.failure_distribution;
  await project.write('model/business-ir.draft.json', draft);
  const checked = await project.check({ draftRef: 'model/business-ir.draft.json' });
  assert.equal(checked.status, 'passed', JSON.stringify(checked));
  const compiled = await project.compile({ sealedRef: checked.sealedRef });
  assert.equal(compiled.status, 'succeeded', JSON.stringify(compiled));
  const { plan } = await project.read(compiled.browserArtifactRef);
  assert.deepEqual(plan.failure_clocks, { 'radar-a': 'calendar_hour' });
});
