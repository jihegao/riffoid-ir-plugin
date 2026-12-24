import test from 'node:test';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { executePlan } from '../browser/runtime.js';

test('landing cycles are credited on return, not at takeoff', async () => {
  const plan = JSON.parse(await readFile(new URL('./fixtures/reliability/fused-k-out-of-n-plan.json', import.meta.url)));
  plan.component_instances.forEach(instance => { instance.failure_rate_per_hour = 0; });
  plan.duration_minutes = 10;
  let result = executePlan(plan);
  assert.equal(result.metrics.launched_sorties, 1);
  assert.equal(result.terminalState.aircraft[0].completed_landing_cycles, 0);
  plan.duration_minutes = 30;
  result = executePlan(plan);
  assert.equal(result.metrics.completed_sorties, 1);
  assert.equal(result.terminalState.aircraft[0].completed_landing_cycles, 1);
});
