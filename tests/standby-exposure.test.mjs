import assert from 'node:assert/strict';
import test from 'node:test';
import { executePlan, planDiagnostics, MAX_HORIZON_MINUTES, RUNTIME_VERSION } from '../browser/runtime.js';

// Minimal one-aircraft plan whose single series device is the only sampled
// instance, so the exponential draw order is unambiguous.
//   seed 1, rate 1.0/h -> expovariate draw 8.657 min -> first failure at minute 9
//   (computed independently with CPython: random.Random(1).expovariate(1.0) * 60)
function buildPlan({ duration = 200, policy, rate = 1.0, repairMinutes = 40 }) {
  const plan = {
    plan_version: 'aircraft-support-plan/v1alpha2',
    domain: 'aircraft-support',
    semantic_profile: 'legacy-minute-v1',
    work_policy: 'stable-topological-serial',
    rng_profile: 'legacy-sequential-v1',
    source_inputs_sha256: '0'.repeat(64),
    duration_minutes: duration,
    natural_completion_enabled: false,
    phases: ['transport_arrivals', 'mission_returns', 'job_progress_and_completions', 'failures',
      'operations_postflight_before_preparation', 'preventive_generation', 'preflight_generation', 'resource_dispatch',
      'mission_dispatch', 'operations_postflight_after_dispatch', 'mission_success', 'daily_readiness',
      'operational_availability', 'downtime', 'stop'],
    aircraft: [{ index: 0, tail_number: 'T-01', aircraft_type: 'T', model: 'T', initial_state: 'available',
      airport: '', airport_id: '', initial_calendar_days: 0, initial_flight_hours: 0.0, initial_cycles: 0 }],
    // A mission far beyond the run horizon keeps the aircraft on standby: it is
    // never prepared and never launched, so only the standby clock can fail it.
    missions: [{ index: 0, mission_id: 'late-mission', name: 'late', planned_start: 60000, preparation_start: 60000,
      duration_minutes: 60, required_aircraft: 1, min_required_aircraft: 1, priority: 1, cancel_minutes: 10,
      success_point: 1.0, required_aircraft_type: 'T', operations_plan_group_id: 'ops',
      source_path: 'mission_profile.composite_tasks[0].taskItems[0]' }],
    activities: [
      { index: 0, activity_id: 'ops-preflight', name: 'preflight', phase: 'preflight', plan_group_id: 'ops',
        aircraft_model: 'T', resource_node_index: 0, priority: 1, kind: 'preflight', equipment_component_index: -1,
        maintenance_methods: [], replacement_ratio: 0,
        steps: [{ index: 0, code: 'CHECK', duration_minutes: 1, personnel: 1, equipment: 1, predecessors: [], spares: [] }],
        source_path: 'support_activities.activities[0]' },
      { index: 1, activity_id: 'ops-relaunch', name: 'relaunch', phase: 'relaunch', plan_group_id: 'ops',
        aircraft_model: 'T', resource_node_index: 0, priority: 1, kind: 'relaunch', equipment_component_index: -1,
        maintenance_methods: [], replacement_ratio: 0,
        steps: [{ index: 0, code: 'CHECK', duration_minutes: 1, personnel: 1, equipment: 1, predecessors: [], spares: [] }],
        source_path: 'support_activities.activities[1]' },
      { index: 2, activity_id: 'ops-postflight', name: 'postflight', phase: 'postflight', plan_group_id: 'ops',
        aircraft_model: 'T', resource_node_index: 0, priority: 1, kind: 'postflight', equipment_component_index: -1,
        maintenance_methods: [], replacement_ratio: 0,
        steps: [{ index: 0, code: 'TURNAROUND', duration_minutes: 1, personnel: 1, equipment: 1, predecessors: [], spares: [] }],
        source_path: 'support_activities.activities[2]' },
      { index: 3, activity_id: 'repair-bus', name: 'repair', phase: '', plan_group_id: '', aircraft_model: 'T',
        resource_node_index: 0, priority: 1, kind: 'repair', equipment_component_index: -1,
        maintenance_methods: ['non_replacement'], replacement_ratio: 0,
        steps: [{ index: 0, code: 'REPAIR', duration_minutes: repairMinutes, personnel: 1, equipment: 1,
          predecessors: [], spares: [] }],
        source_path: 'support_activities.activities[3]' },
    ],
    resource_nodes: [{ index: 0, node_id: 'line', personnel_capacity: 2, equipment_capacity: 2, inventory: [],
      organization_node_id: 'line', source_path: 'support_network.nodes[0]' }],
    components: [],
    preventive_cycles: [],
    supply_routes: [],
    unsupported_features: [],
    reliability_policy: 'instance-redundancy/v1',
    component_groups: [{ index: 0, group_id: 'bus', component_type_id: 'bus', quantity: 1, redundancy_kind: 'series',
      redundancy_k: 0, redundancy_n: 1, parent_group_index: -1, aircraft_indexes: [0],
      repair_activity_index: 3, repair_duration_minutes: repairMinutes, source_path: 'equipment_tree.components[0]' }],
    component_instances: [{ index: 0, instance_template_id: 'bus-a', group_index: 0, parent_instance_index: -1,
      failure_rate_per_hour: rate, repair_activity_index: -1, repair_duration_minutes: 0,
      source_path: 'equipment_tree.components[0].instances[0]' }],
  };
  if (policy) plan.failure_exposure_policy = policy;
  return plan;
}

test('the runtime accepts a 1032 hour horizon and rejects anything longer', () => {
  assert.equal(RUNTIME_VERSION, 'aircraft-support-browser/0.5.0');
  assert.equal(MAX_HORIZON_MINUTES, 61920);
  assert.deepEqual(planDiagnostics(buildPlan({ duration: 61920 })), []);
  const tooLong = planDiagnostics(buildPlan({ duration: 61921 }));
  assert.equal(tooLong.length, 1);
  assert.equal(tooLong[0].path, 'plan.duration_minutes');
  const badPolicy = planDiagnostics(buildPlan({ policy: 'calendar-time' }));
  assert.ok(badPolicy.some(item => item.path === 'plan.failure_exposure_policy'));
});

test('the full 1032 hour horizon executes to the duration stop', () => {
  const result = executePlan(buildPlan({ duration: 61920, rate: 0 }), { seed: 0 });
  assert.equal(result.stopReason, 'duration');
  assert.equal(result.metrics.elapsed_minutes, 61920);
  assert.equal(result.events.at(-1).kind, 'simulation_stopped');
  assert.equal(result.events.at(-1).time, 61920);
});

test('the legacy contract keeps the flight-only clock even under 1032 hours', () => {
  const result = executePlan(buildPlan({ duration: 200, rate: 1.0 }), { seed: 1 });
  assert.equal(result.failureExposurePolicy, 'flight-only');
  assert.equal(result.metrics.lru_failures, 0);
  assert.equal(result.terminalState.aircraft[0].reliability_instances[0].exposure_minutes, 0);
  assert.equal(result.terminalState.aircraft[0].state, 'available');
});

test('standby exposure fails an idle device at the independently computed minute', () => {
  const result = executePlan(buildPlan({ duration: 100, policy: 'flight-and-standby', rate: 1.0 }), { seed: 1 });
  assert.equal(result.failureExposurePolicy, 'flight-and-standby');
  const failures = result.events.filter(event => event.kind === 'component_failed');
  assert.equal(failures.length, 1);
  assert.equal(failures[0].time, 9);
  assert.equal(failures[0].rule_id, 'failure.flight-exposure-countdown');
  const instance = result.terminalState.aircraft[0].reliability_instances[0];
  assert.ok(instance.exposure_minutes > 0);
});

test('a device under repair accumulates no exposure and resumes afterwards', () => {
  const duration = 70;
  const result = executePlan(buildPlan({ duration, policy: 'flight-and-standby', rate: 1.0, repairMinutes: 40 }), { seed: 1 });
  const instance = result.terminalState.aircraft[0].reliability_instances[0];
  const completed = result.events.filter(event => event.kind === 'repair_completed');
  assert.equal(completed.length, 1);
  // failure at minute 9, repair holds the device for 40 minutes, exposure then
  // resumes: 9 + (70 - 49) = 30 exposed minutes, 40 paused minutes.
  assert.equal(instance.exposure_minutes, 30);
  assert.equal(instance.exposure_minutes + 40, duration);
  assert.equal(instance.repairing, false);
  assert.equal(instance.failed, false);
});

test('a ground failure grounds the aircraft and creates a completed work order', () => {
  const result = executePlan(buildPlan({ duration: 40, policy: 'flight-and-standby', rate: 1.0, repairMinutes: 20 }), { seed: 1 });
  const kinds = result.events.map(event => `${event.kind}:${event.rule_id}`);
  assert.ok(kinds.includes('component_failed:failure.flight-exposure-countdown'));
  assert.ok(kinds.includes('aircraft_failed:failure.ground-unavailability'));
  assert.ok(kinds.includes('aircraft_grounded_for_repair:maintenance.ground-repair-start'));
  assert.ok(kinds.includes('repair_completed:maintenance.repair-complete'));
  assert.equal(result.metrics.in_flight_failures, 0);
  assert.equal(result.metrics.failed_sorties, 0);
  const repaired = result.events.find(event => event.kind === 'repair_completed');
  assert.ok(repaired.time >= 29 && repaired.time <= 30);
  assert.equal(result.terminalState.aircraft[0].state, 'available');
});
