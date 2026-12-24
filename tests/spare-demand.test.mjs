import test from 'node:test';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { executePlan } from '../browser/runtime.js';

test('duplicate spare demand cannot overdraw inventory', async () => {
  const plan = JSON.parse(await readFile(new URL('./fixtures/reliability/fused-k-out-of-n-plan.json', import.meta.url)));
  plan.duration_minutes = 30;
  plan.component_instances.forEach(instance => { instance.failure_rate_per_hour = 0; });
  plan.resource_nodes[0].inventory = [['part', 1]];
  const preflight = plan.activities.find(activity => activity.kind === 'preflight');
  preflight.steps[0].spares = [['part', 1], ['part', 1]];
  let result = executePlan(plan);
  assert.equal(result.metrics.launched_sorties, 0);
  assert.equal(result.terminalState.resources[0].inventory.part, 1);
  plan.resource_nodes[0].inventory = [['part', 2]];
  result = executePlan(plan);
  assert.equal(result.metrics.launched_sorties, 1);
  assert.equal(result.terminalState.resources[0].inventory.part, 0);
  preflight.steps[0].spares = [['part', -1]];
  assert.throws(() => executePlan(plan), /positive integer/);
});
