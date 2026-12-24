import test from 'node:test';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { executePlan } from '../browser/runtime.js';

const path = new URL('./fixtures/reliability/fused-k-out-of-n-plan.json', import.meta.url);
async function setup(policy) {
  const plan = JSON.parse(await readFile(path));
  plan.duration_minutes = 120;
  plan.dispatch_policy = policy;
  plan.aircraft.push({ ...plan.aircraft[0], index: 1, tail_number: 'TWO' });
  plan.component_groups.forEach(group => { group.aircraft_indexes = [0, 1]; });
  plan.component_instances.forEach(instance => { instance.failure_rate_per_hour = 0; });
  plan.missions.push({ ...plan.missions[0], index: 1, mission_id: 'second', planned_start: 60, preparation_start: 58 });
  return plan;
}
test('round robin prepares and launches different aircraft on successive missions', async () => {
  const plan = await setup('round-robin');
  const launched = executePlan(plan).events.filter(event => event.kind === 'mission_launched');
  assert.equal(launched.length, 2);
  assert.notEqual(launched[0].details.aircraft[0], launched[1].details.aircraft[0]);
});
test('minimum flight hours considers the initial hours while preparing', async () => {
  const plan = await setup('min-flight-hours');
  plan.aircraft[0].initial_flight_hours = 100;
  plan.aircraft[1].initial_flight_hours = 10;
  const launched = executePlan(plan).events.find(event => event.kind === 'mission_launched');
  assert.deepEqual(launched.details.aircraft, ['TWO']);
});
