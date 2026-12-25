import assert from 'node:assert/strict';
import test from 'node:test';
import { readFile } from 'node:fs/promises';
import { executePlan, planDiagnostics } from '../browser/runtime.js';

const load = async path => JSON.parse(await readFile(new URL(path, import.meta.url)));
const legacy = await load('../acceptance/results/pi-web/baseline-plan.json');
const fused = await load('./fixtures/reliability/fused-k-out-of-n-plan.json');

test('legacy Plan is accepted and executed alongside fused Plans', () => {
  assert.deepEqual(planDiagnostics(legacy), []);
  const result = executePlan(legacy, { seed: 0 });
  assert.equal(result.stopReason, 'duration');
  assert.equal(result.metrics.launched_sorties, 2);
});

test('current compiler fused Plan is recognized and its repair activity format is accepted', () => {
  const repair = fused.activities.find(activity => activity.kind === 'repair');
  assert.equal(repair.phase, '');
  assert.deepEqual(repair.maintenance_methods, ['non_replacement']);
  assert.equal(fused.components.length, 0);
  assert.deepEqual(planDiagnostics(fused), []);
});

test('legacy and fused structures cannot be mixed', () => {
  const fusedWithComponents = structuredClone(fused);
  fusedWithComponents.components = structuredClone(legacy.components);
  assert.ok(planDiagnostics(fusedWithComponents).some(diagnostic => diagnostic.path === 'plan.components'));

  const legacyWithTables = structuredClone(legacy);
  legacyWithTables.reliability_policy = 'instance-redundancy/v1';
  legacyWithTables.component_groups = structuredClone(fused.component_groups);
  legacyWithTables.component_instances = structuredClone(fused.component_instances);
  assert.ok(planDiagnostics(legacyWithTables).some(diagnostic => diagnostic.path === 'plan.components'));
});

test('missing fused fields are rejected', () => {
  for (const key of ['component_groups', 'component_instances']) {
    const plan = structuredClone(fused);
    delete plan[key];
    assert.ok(planDiagnostics(plan).some(diagnostic => diagnostic.path === `plan.${key}`), key);
  }

  const withoutPolicy = structuredClone(fused);
  delete withoutPolicy.reliability_policy;
  assert.ok(planDiagnostics(withoutPolicy).some(diagnostic => diagnostic.path === 'plan.component_groups'));

  const emptyGroups = structuredClone(fused);
  emptyGroups.component_groups = [];
  assert.ok(planDiagnostics(emptyGroups).some(diagnostic => diagnostic.path === 'plan.component_groups'));

  const emptyInstances = structuredClone(fused);
  emptyInstances.component_instances = [];
  assert.ok(planDiagnostics(emptyInstances).some(diagnostic => diagnostic.path === 'plan.component_instances'));
});
