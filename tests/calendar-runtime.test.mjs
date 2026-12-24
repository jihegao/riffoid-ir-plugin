import test from 'node:test';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { executePlan, planDiagnostics } from '../browser/runtime.js';

test('calendar failure advances on ground and is paused while the failed instance is under repair', async () => {
  const plan = JSON.parse(await readFile(new URL('./fixtures/reliability/fused-k-out-of-n-plan.json', import.meta.url)));
  plan.duration_minutes = 10;
  plan.missions[0].planned_start = 60;
  plan.missions[0].preparation_start = 58;
  plan.component_groups[1].redundancy_kind = 'series';
  plan.component_groups[1].redundancy_k = 0;
  plan.component_instances.forEach(instance => { instance.failure_rate_per_hour = 0; });
  plan.component_instances[1].failure_rate_per_hour = 60000;
  plan.reliability_policy = 'instance-redundancy/v2-calendar';
  plan.failure_clocks = { [plan.component_instances[1].instance_template_id]: 'calendar_hour' };
  assert.deepEqual(planDiagnostics(plan), []);
  const result = executePlan(plan, { seed: 0 });
  const instance = result.terminalState.aircraft[0].reliability_instances.find(item => item.instance_template_id === plan.component_instances[1].instance_template_id);
  assert.equal(result.events.find(event => event.kind === 'component_failed').time, 1);
  assert.equal(instance.exposure_minutes, 1);
  assert.equal(instance.repairing, true);
  const broken = structuredClone(plan);
  broken.failure_clocks = { missing: 'calendar_hour' };
  assert.ok(planDiagnostics(broken).some(item => item.path === 'plan.failure_clocks'));
  broken.reliability_policy = 'instance-redundancy/v1';
  assert.ok(planDiagnostics(broken).some(item => item.path === 'plan.failure_clocks'));
});
