import test from 'node:test';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { executePlan } from '../browser/runtime.js';

test('calendar PM interval restarts at completion, including maintenance time', async () => {
  const plan = JSON.parse(await readFile(new URL('./fixtures/reliability/fused-k-out-of-n-plan.json', import.meta.url)));
  plan.duration_minutes = 1500;
  plan.component_instances.forEach(instance => { instance.failure_rate_per_hour = 0; });
  const activity = structuredClone(plan.activities[0]);
  Object.assign(activity, { index: plan.activities.length, activity_id: 'pm', kind: 'preventive', phase: 'preventive', maintenance_methods: [] });
  activity.steps = [{ index: 0, code: 'PM', duration_minutes: 5, personnel: 1, equipment: 1, spares: [], predecessors: [] }];
  plan.activities.push(activity);
  plan.preventive_cycles = [{ index: 0, aircraft_index: 0, activity_index: activity.index, calendar_days: 1,
    flight_hours: 0, landing_cycles: 0, initial_calendar_days: 1, initial_flight_hours: 0, initial_landing_cycles: 0 }];
  const events = executePlan(plan).events;
  const created = events.filter(event => event.kind === 'preventive_maintenance_created');
  const completed = events.filter(event => event.kind === 'preventive_maintenance_completed');
  assert.ok(created.length >= 2 && completed.length >= 1);
  assert.equal(created[1].time, completed[0].time + 1440);
});
