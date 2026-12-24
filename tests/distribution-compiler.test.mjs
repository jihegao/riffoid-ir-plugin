import test from 'node:test';
import assert from 'node:assert/strict';
import { readFile, mkdtemp } from 'node:fs/promises';
import { join } from 'node:path';
import { tmpdir } from 'node:os';
import { execFileSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import { IrProject } from '../src/project.mjs';
import { executePlan } from '../browser/runtime.js';

test('Weibull and lognormal Business distributions survive compilation and execute with their own clocks', async () => {
  const fixture = JSON.parse(await readFile(new URL('../acceptance/fused-k2/business-ir.json', import.meta.url)));
  const source = process.env.RIFFOID_TEST_COMPILER_SOURCE;
  const compiler = source ? async (action, input, output) => {
    const script = fileURLToPath(new URL('../scripts/compiler.py', import.meta.url));
    const code = "import sys,runpy; sys.path.insert(0,sys.argv[1]); script=sys.argv[2]; sys.argv=[script,*sys.argv[3:]]; runpy.run_path(script,run_name='__main__')";
    try { return JSON.parse(execFileSync(process.env.RIFFOID_IR_PYTHON || 'python3', ['-c', code, source, script, action, input, ...(output ? [output] : [])], { encoding: 'utf8' })); }
    catch (error) { return JSON.parse(error.stdout || '{}'); }
  } : undefined;
  const project = new IrProject(await mkdtemp(join(process.env.RIFFOID_TEST_TMP || tmpdir(), 'riffoid-dist-')), { ...(compiler ? { compiler } : {}) });
  const cases = [
    { distributionType: 'weibull', timeUnit: 'hour', timeBasis: 'calendar_hour', parameters: { shape: 1, scale: 0.01 }, expectedTime: 2 },
    { distributionType: 'lognormal', timeUnit: 'hour', timeBasis: 'calendar_hour', parameters: { mu: 0, sigma: 0 }, expectedTime: 60 },
    // CPython Random(0), Box-Muller cosine branch: 23.16240178757631 minutes.
    { distributionType: 'lognormal', timeUnit: 'hour', timeBasis: 'calendar_hour', parameters: { mu: -1, sigma: 0.5 }, expectedTime: 24 },
    { distributionType: 'lognormal', timeUnit: 'hour', timeBasis: 'flight_hour', parameters: { mu: 0, sigma: 0 }, expectedTime: null },
  ];
  for (const { expectedTime, ...distribution } of cases) {
    const draft = structuredClone(fixture), s = draft.payload.sections;
    s.time.properties.duration_minutes = 120;
    s.mission_profile.properties.duration_minutes = 120;
    s.stop_policy.properties.conditions[0].duration_minutes = 120;
    s.$root.properties.failure_exposure_policy = 'flight-and-standby';
    const [sampled, other] = s.equipment_tree.collections.components[0].definition.instances;
    delete sampled.failure_rate_per_hour;
    sampled.failure_distribution = distribution;
    other.failure_rate_per_hour = 0;
    await project.write('model/business-ir.draft.json', draft);
    const checked = await project.check({ draftRef: 'model/business-ir.draft.json' });
    assert.equal(checked.status, 'passed', JSON.stringify(checked));
    const compiled = await project.compile({ sealedRef: checked.sealedRef });
    assert.equal(compiled.status, 'succeeded', JSON.stringify(compiled));
    const { plan } = await project.read(compiled.browserArtifactRef);
    assert.equal(plan.reliability_policy, 'instance-redundancy/v3-distributions');
    assert.equal(plan.failure_models['radar-a'].distribution, distribution.distributionType);
    assert.equal(plan.failure_models['radar-a'].time_basis, distribution.timeBasis);
    const invalidPlan = structuredClone(plan);
    invalidPlan.failure_models['radar-a'] = { distribution: 'weibull', time_basis: 'flight_hour', shape: 0, scale_hours: 1 };
    assert.throws(() => executePlan(invalidPlan), /Invalid instance failure distribution/);
    const planRef = await project.write('distribution-plan.json', plan);
    const reference = await project.compiler('reference', await project.path(planRef));
    assert.equal(reference.status, 'failed');
    assert.match(reference.diagnostics[0].message, /unsupported reliability policy/);
    const failed = executePlan(plan, { seed: 0 }).events.find(event => event.kind === 'component_failed');
    if (expectedTime === null) assert.equal(failed, undefined);
    else assert.equal(failed?.time, expectedTime);
  }
  const invalid = structuredClone(fixture);
  const sampled = invalid.payload.sections.equipment_tree.collections.components[0].definition.instances[0];
  delete sampled.failure_rate_per_hour;
  sampled.failure_distribution = { distributionType: 'weibull', timeUnit: 'hour', timeBasis: 'flight_hour', parameters: { shape: 0, scale: 2 } };
  await project.write('model/business-ir.draft.json', invalid);
  const rejected = await project.check({ draftRef: 'model/business-ir.draft.json' });
  assert.equal(rejected.status, 'failed');
  assert.ok(rejected.diagnostics.some(diagnostic => diagnostic.code === 'invalid_failure_distribution'));
});
