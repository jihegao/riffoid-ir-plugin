import assert from 'node:assert/strict';
import test from 'node:test';
import { readFile } from 'node:fs/promises';
import { executePlan } from '../browser/runtime.js';

const fixture = JSON.parse(await readFile(new URL('./fixtures/reliability/fused-k-out-of-n-plan.json', import.meta.url)));
const clone = () => structuredClone(fixture);
const details = event => event.details.instance_template_id ?? event.details.component_id;

test('a series instance failure makes the aircraft unhealthy and returns it early', () => {
  const plan = clone();
  plan.duration_minutes = 60;
  plan.component_groups[1].redundancy_kind = 'series';
  plan.component_groups[1].redundancy_k = 0;
  plan.component_instances[0].failure_rate_per_hour = 0;
  plan.component_instances[1].failure_rate_per_hour = 60000;
  plan.component_instances[2].failure_rate_per_hour = 0;

  const result = executePlan(plan, { seed: 0 });
  const failed = result.events.find(event => event.kind === 'aircraft_failed');
  assert.equal(result.metrics.lru_failures, 1);
  assert.equal(result.metrics.in_flight_failures, 1);
  assert.equal(result.metrics.failed_sorties, 1);
  assert.equal(failed.details.group_id, 'radar-lru');
  assert.equal(failed.details.instance_template_id, 'radar-a');
  assert.ok(result.events.some(event => event.kind === 'mission_failed_returned'));
  assert.equal(result.terminalState.aircraft[0].state, 'available');
});

test('a single k_out_of_n instance failure keeps the aircraft healthy and flying', () => {
  const plan = clone();
  plan.duration_minutes = 60;
  plan.component_instances[0].failure_rate_per_hour = 0;
  plan.component_instances[1].failure_rate_per_hour = 60000;
  plan.component_instances[2].failure_rate_per_hour = 0;

  const result = executePlan(plan, { seed: 0 });
  assert.equal(result.metrics.lru_failures, 1);
  assert.equal(result.metrics.in_flight_failures, 0);
  assert.equal(result.metrics.failed_sorties, 0);
  assert.ok(!result.events.some(event => event.kind === 'aircraft_failed'));
  assert.ok(result.events.some(event => event.kind === 'mission_success_point_succeeded'));
  assert.ok(result.events.some(event => event.kind === 'mission_returned_with_component_failure' && details(event) === 'radar-a'));
  assert.ok(result.events.some(event => event.kind === 'repair_completed' && details(event) === 'radar-a'));
  assert.equal(result.terminalState.aircraft[0].state, 'available');
});

test('repair clears only its target instance and continues with other failed instances', () => {
  const plan = clone();
  plan.duration_minutes = 80;
  plan.component_instances[0].failure_rate_per_hour = 0;
  plan.component_instances[1].failure_rate_per_hour = 60000;
  plan.component_instances[2].failure_rate_per_hour = 60000;

  const partial = structuredClone(plan);
  partial.duration_minutes = 27;
  const partialResult = executePlan(partial, { seed: 0 });
  const partialStates = Object.fromEntries(partialResult.terminalState.aircraft[0].reliability_instances
    .map(state => [state.instance_template_id, state]));
  assert.equal(partialStates['radar-b'].failed, false);
  assert.equal(partialStates['radar-a'].failed, true);
  assert.equal(partialStates['radar-a'].repairing, true);

  const result = executePlan(plan, { seed: 0 });
  const repaired = result.events.filter(event => event.kind === 'repair_completed').map(details);
  assert.deepEqual(new Set(repaired), new Set(['radar-a', 'radar-b']));
  assert.equal(repaired.length, 2);
  assert.ok(result.terminalState.aircraft[0].reliability_instances.every(state => !state.failed && !state.repairing));
  assert.equal(result.terminalState.aircraft[0].state, 'available');
});

test('instance exposure timers persist across sorties in the same run', () => {
  const single = clone();
  single.duration_minutes = 90;
  single.component_instances[0].failure_rate_per_hour = 0.0001;
  single.component_instances[1].failure_rate_per_hour = 0;
  single.component_instances[2].failure_rate_per_hour = 0;

  const double = structuredClone(single);
  double.missions.push({ ...structuredClone(single.missions[0]), index: 1, mission_id: 'sortie-failure-d2-w1',
    planned_start: 60, preparation_start: 58 });

  const one = executePlan(single, { seed: 0 });
  const two = executePlan(double, { seed: 0 });
  assert.equal(one.metrics.launched_sorties, 1);
  assert.equal(two.metrics.launched_sorties, 2);
  const oneExposure = one.terminalState.aircraft[0].reliability_instances[0].remaining_exposure;
  const twoExposure = two.terminalState.aircraft[0].reliability_instances[0].remaining_exposure;
  assert.ok(Math.abs((oneExposure - twoExposure) - 19) < 1e-6);
});
