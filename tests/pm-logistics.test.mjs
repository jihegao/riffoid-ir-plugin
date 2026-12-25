import assert from 'node:assert/strict';
import test from 'node:test';
import { readFile } from 'node:fs/promises';
import { executePlan } from '../browser/runtime.js';

const fixture = JSON.parse(await readFile(new URL('./fixtures/reliability/fused-k-out-of-n-plan.json', import.meta.url)));
const clone = () => structuredClone(fixture);

function addPreventiveActivity(plan) {
  const index = plan.activities.length;
  plan.activities.push({
    index,
    activity_id: 'PM-CHECK',
    kind: 'preventive',
    phase: 'preventive',
    priority: 1,
    resource_node_index: 0,
    operations_plan_group_id: '',
    aircraft_model: plan.aircraft[0].model,
    maintenance_methods: [],
    steps: [{ index: 0, code: 'PM-STEP', duration_minutes: 5, personnel: 1, equipment: 1, spares: [] }],
  });
  return index;
}

test('early return accumulates only actual flight minutes without triggering premature PM', () => {
  const plan = clone();
  plan.duration_minutes = 180;
  plan.missions[0].duration_minutes = 60;
  const pmIdx = addPreventiveActivity(plan);
  // Make radar-a series so the sortie returns early well before 48 minutes of flight time.
  plan.component_groups[1].redundancy_kind = 'series';
  plan.component_groups[1].redundancy_k = 0;
  plan.component_instances[0].failure_rate_per_hour = 0;
  plan.component_instances[1].failure_rate_per_hour = 60000;
  plan.component_instances[2].failure_rate_per_hour = 0;
  // Require 0.8 flight hours (48 min) for PM; single planned mission is 60 min but returns early.
  plan.preventive_cycles = [{
    index: 0,
    aircraft_index: 0,
    activity_index: pmIdx,
    flight_hours: 0.8,
    calendar_days: 0,
    landing_cycles: 0,
    initial_flight_hours: 0,
    initial_calendar_days: 0,
    initial_landing_cycles: 0,
  }];

  const result = executePlan(plan, { seed: 0 });
  const launched = result.events.find(e => e.kind === 'mission_launched');
  const returned = result.events.find(e => e.kind === 'mission_failed_returned');
  assert.ok(launched && returned);
  assert.ok(returned.time - launched.time < 48, 'actual flight must be shorter than the PM threshold');
  assert.equal(result.events.filter(e => e.kind === 'preventive_maintenance_created').length, 0);
});

test('non-zero supply_route arrival emits spare_shipment_arrived in transport_arrivals phase', () => {
  const plan = clone();
  plan.duration_minutes = 120;
  plan.component_instances.forEach(i => { i.failure_rate_per_hour = 0; });
  plan.resource_nodes.push({
    index: 1,
    node_id: 'DEPOT',
    personnel_capacity: 5,
    equipment_capacity: 5,
    inventory: [['SP-1', 2]],
  });
  plan.supply_routes = [{
    route_id: 'DEPOT-TO-BASE',
    source_node_index: 1,
    destination_node_index: 0,
    capacity: 1,
    transport_minutes: 5,
  }];
  const preflight = plan.activities.find(a => a.kind === 'preflight');
  preflight.steps[0].spares = [['SP-1', 1]];

  const result = executePlan(plan, { seed: 0 });
  const arrived = result.events.find(e => e.kind === 'spare_shipment_arrived');
  assert.ok(arrived, 'expected spare_shipment_arrived event');
  assert.equal(arrived.phase, 'transport_arrivals');
  assert.equal(result.metrics.launched_sorties, 1);
  assert.equal(result.terminalState.resources[1].inventory['SP-1'], 1);
  assert.equal(result.terminalState.resources[0].inventory['SP-1'], 0);
});

test('PM cycle triggers on landing_cycles, completes, and triggers again on next cycle', () => {
  const plan = clone();
  plan.duration_minutes = 180;
  plan.component_instances.forEach(i => { i.failure_rate_per_hour = 0; });
  const pmIdx = addPreventiveActivity(plan);
  plan.missions.push({
    ...plan.missions[0],
    index: 1,
    mission_id: 'M-2',
    planned_start: 110,
    preparation_start: 90,
  });
  plan.preventive_cycles = [{
    index: 0,
    aircraft_index: 0,
    activity_index: pmIdx,
    flight_hours: 0,
    calendar_days: 0,
    landing_cycles: 1,
    initial_flight_hours: 0,
    initial_calendar_days: 0,
    initial_landing_cycles: 0,
  }];

  const result = executePlan(plan, { seed: 0 });
  assert.equal(result.events.filter(e => e.kind === 'preventive_maintenance_created').length, 2);
  assert.equal(result.events.filter(e => e.kind === 'preventive_maintenance_completed').length, 2);
});

test('zero-minute supply_route dispatches the waiting job in the same minute', () => {
  const plan = clone();
  plan.duration_minutes = 120;
  plan.component_instances.forEach(i => { i.failure_rate_per_hour = 0; });
  plan.resource_nodes.push({
    index: 1,
    node_id: 'DEPOT',
    personnel_capacity: 5,
    equipment_capacity: 5,
    inventory: [['SP-1', 2]],
  });
  plan.supply_routes = [{
    route_id: 'DEPOT-TO-BASE-INSTANT',
    source_node_index: 1,
    destination_node_index: 0,
    capacity: 1,
    transport_minutes: 0,
  }];
  const preflight = plan.activities.find(a => a.kind === 'preflight');
  preflight.steps[0].spares = [['SP-1', 1]];

  const result = executePlan(plan, { seed: 0 });
  const arrived = result.events.find(e => e.kind === 'spare_shipment_arrived');
  const started = result.events.find(e => e.kind === 'operations_step_started' && e.details.activity_code === preflight.steps[0].code);
  assert.ok(arrived && started);
  assert.equal(started.time, arrived.time, 'waiting job should start in the same minute as 0-minute shipment arrival');
});
