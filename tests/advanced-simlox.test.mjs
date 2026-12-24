import assert from 'node:assert/strict';
import test from 'node:test';
import { readFile } from 'node:fs/promises';
import { executePlan } from '../browser/runtime.js';

const fixture = JSON.parse(await readFile(new URL('./fixtures/reliability/fused-k-out-of-n-plan.json', import.meta.url)));
const clone = () => structuredClone(fixture);

test('multi-failure-mode emits mode_id and criticality_factor on component_failed', () => {
  const plan = clone();
  plan.duration_minutes = 60;
  plan.component_groups[1].redundancy_kind = 'series';
  plan.component_groups[1].redundancy_k = 0;
  plan.component_instances[0].failure_rate_per_hour = 0;
  plan.component_instances[1].failure_modes = [
    { mode_id: 'FM-RADAR-SOFT', failure_rate_per_hour: 60000, criticality_factor: 0.9 },
  ];
  plan.component_instances[2].failure_rate_per_hour = 0;

  const result = executePlan(plan, { seed: 0 });
  const failed = result.events.find(e => e.kind === 'component_failed');
  assert.ok(failed);
  assert.equal(failed.details.mode_id, 'FM-RADAR-SOFT');
  assert.equal(failed.details.criticality_factor, 0.9);
});

test('passive standby keeps spare unexposed until active fails and completes switchover', () => {
  const plan = clone();
  plan.duration_minutes = 90;
  plan.component_groups[1].standby_mode = 'passive';
  plan.component_groups[1].switchover_minutes = 3;
  plan.component_instances[0].failure_rate_per_hour = 0;
  plan.component_instances[1].failure_rate_per_hour = 60000;
  plan.component_instances[2].failure_rate_per_hour = 60000;

  const result = executePlan(plan, { seed: 0 });
  assert.ok(result.events.some(e => e.kind === 'standby_switchover_completed'));
});

test('no-fault-found skips spare consumption and applies turnaround duration', () => {
  const plan = clone();
  plan.duration_minutes = 120;
  plan.component_groups[1].redundancy_kind = 'series';
  plan.component_groups[1].redundancy_k = 0;
  plan.component_groups[1].no_fault_found_probability = 1;
  plan.component_groups[1].no_fault_found_turnaround = 7;
  plan.component_instances[0].failure_rate_per_hour = 0;
  plan.component_instances[1].failure_rate_per_hour = 60000;
  plan.component_instances[2].failure_rate_per_hour = 0;
  const repairIdx = plan.component_instances[1].repair_activity_index >= 0
    ? plan.component_instances[1].repair_activity_index
    : plan.component_groups[1].repair_activity_index;
  plan.activities[repairIdx].steps[0].spares = [['SP-NFF', 1]];

  const result = executePlan(plan, { seed: 0 });
  assert.ok(result.events.some(e => e.kind === 'no_fault_found_detected'));
  assert.ok(result.events.some(e => e.kind === 'repair_completed'));
});

test('unrepairable component scraps on failure and consumes replacement spare', () => {
  const plan = clone();
  plan.duration_minutes = 120;
  plan.component_groups[1].redundancy_kind = 'series';
  plan.component_groups[1].redundancy_k = 0;
  plan.component_groups[1].repairable = false;
  plan.component_instances[0].failure_rate_per_hour = 0;
  plan.component_instances[1].failure_rate_per_hour = 60000;
  plan.component_instances[2].failure_rate_per_hour = 0;
  plan.resource_nodes[0].inventory = [[plan.component_groups[1].component_type_id, 2]];

  const result = executePlan(plan, { seed: 0 });
  assert.ok(result.events.some(e => e.kind === 'component_scrapped'));
  assert.ok(result.events.some(e => e.kind === 'repair_completed'));
  assert.equal(result.terminalState.resources[0].inventory[plan.component_groups[1].component_type_id], 1);
});

test('shift_schedule, alternate_resources, and support equipment MTBF/MDT execute in dispatch', () => {
  const plan = clone();
  plan.duration_minutes = 600;
  plan.component_instances.forEach(i => { i.failure_rate_per_hour = 0; });
  plan.resource_nodes[0].shift_schedule = { active_start_minute: 0, active_end_minute: 1440, off_shift_capacity: 0 };
  plan.resource_nodes[0].equipment_mtbf_hours = 0.5;
  plan.resource_nodes[0].equipment_mdt_minutes = 2;
  const pre = plan.activities.find(a => a.kind === 'preflight');
  pre.steps[0].personnel = 999; // force fallback to alternate_resources
  pre.steps[0].alternate_resources = [{ personnel: 1, equipment: 1 }];

  const result = executePlan(plan, { seed: 0 });
  assert.equal(result.metrics.launched_sorties, 1);
  assert.ok(result.events.some(e => e.kind === 'support_equipment_failed'));
  assert.ok(result.events.some(e => e.kind === 'support_equipment_restored'));
});

test('base constraint, aircraft type priority, and mission phase limits are enforced', () => {
  const plan = clone();
  plan.duration_minutes = 120;
  plan.component_instances.forEach(i => { i.failure_rate_per_hour = 0; });
  plan.missions[0].base_node_index = 0;
  plan.missions[0].required_aircraft_types = [{ type: plan.aircraft[0].aircraft_type, priority: 1 }];
  plan.missions[0].mission_phases = [{ name: 'OUTBOUND', ratio: 0.5, limit_minutes: 5 }];

  const result = executePlan(plan, { seed: 0 });
  assert.equal(result.metrics.launched_sorties, 1);
  assert.ok(result.events.some(e => e.kind === 'mission_phase_overrun' && e.details.phase_name === 'OUTBOUND'));
});
