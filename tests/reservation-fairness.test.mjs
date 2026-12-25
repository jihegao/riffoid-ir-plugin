import test from 'node:test';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { executePlan } from '../browser/runtime.js';

async function fixture() {
  const plan = JSON.parse(await readFile(new URL('./fixtures/reliability/fused-k-out-of-n-plan.json', import.meta.url)));
  plan.duration_minutes = 40;
  plan.component_instances.forEach(instance => { instance.failure_rate_per_hour = 0; });
  plan.resource_nodes[0].inventory = [];
  plan.resource_nodes.push({ ...plan.resource_nodes[0], index: 1, node_id: 'depot', inventory: [['part', 2]] });
  plan.supply_routes = [{ route_id: 'r', source_node_index: 1, destination_node_index: 0, product_id: 'part', capacity: 1, transport_minutes: 5 }];
  plan.activities.find(activity => activity.kind === 'preflight').steps[0].spares = [['part', 1]];
  return plan;
}

test('arrivals reserve the spare for the requesting waiting job', async () => {
  const plan = await fixture();
  plan.aircraft.push({ ...plan.aircraft[0], index: 1, tail_number: 'TWO' });
  plan.component_groups.forEach(group => { group.aircraft_indexes = [0, 1]; });
  plan.missions[0].cancel_minutes = 20;
  plan.missions.push({ ...plan.missions[0], index: 1, mission_id: 'second' });
  const result = executePlan(plan);
  const shipments = result.events.filter(event => event.kind === 'organization_transport_dispatched');
  const arrivals = result.events.filter(event => event.kind === 'spare_shipment_arrived');
  assert.equal(shipments.length, 2);
  assert.equal(new Set(arrivals.map(event => event.details.job_id)).size, 2);
  assert.ok(arrivals.every(event => event.details.reserved));
  assert.equal(result.metrics.launched_sorties, 2);
  assert.equal(result.terminalState.resources[1].inventory.part, 0);
});

test('a shipment arriving after its job is cancelled enters shared inventory', async () => {
  const plan = await fixture();
  plan.missions[0].cancel_minutes = 0;
  const result = executePlan(plan);
  const arrival = result.events.find(event => event.kind === 'spare_shipment_arrived');
  assert.equal(result.metrics.cancelled_sorties, 1);
  assert.equal(arrival.details.reserved, false);
  assert.equal(result.terminalState.resources[0].inventory.part, 1);
  assert.equal(result.terminalState.resources[1].inventory.part, 1);
});

test('cancelling a job returns delivered reservations to shared inventory', async () => {
  const plan = await fixture();
  plan.resource_nodes[0].personnel_capacity = 0;
  plan.missions[0].cancel_minutes = 6;
  const result = executePlan(plan);
  assert.equal(result.metrics.cancelled_sorties, 1);
  assert.ok(result.events.some(event => event.kind === 'organization_spare_reservation_returned'));
  assert.equal(result.terminalState.resources[0].inventory.part, 1);
  assert.equal(result.terminalState.resources[1].inventory.part, 1);
});
