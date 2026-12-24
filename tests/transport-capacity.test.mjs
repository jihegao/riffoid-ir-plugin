import test from 'node:test';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { executePlan } from '../browser/runtime.js';

test('spares are supplied in capacity-limited partial shipments without creating inventory', async () => {
  const plan = JSON.parse(await readFile(new URL('./fixtures/reliability/fused-k-out-of-n-plan.json', import.meta.url)));
  plan.duration_minutes = 45;
  plan.component_instances.forEach(instance => { instance.failure_rate_per_hour = 0; });
  plan.missions[0].cancel_minutes = 20;
  plan.resource_nodes[0].inventory = [['part', 1]];
  plan.resource_nodes.push({ ...plan.resource_nodes[0], index: 1, node_id: 'depot', inventory: [['part', 2]] });
  plan.supply_routes = [{ route_id: 'r', source_node_index: 1, destination_node_index: 0,
    product_id: 'part', capacity: 1, transport_minutes: 2 }];
  plan.activities.find(a => a.kind === 'preflight').steps[0].spares = [['part', 3]];
  const result = executePlan(plan);
  const shipped = result.events.filter(event => event.kind === 'organization_transport_dispatched');
  const arrived = result.events.filter(event => event.kind === 'spare_shipment_arrived');
  assert.deepEqual(shipped.map(event => event.details.quantity), [1, 1]);
  assert.deepEqual(arrived.map(event => event.details.quantity), [1, 1]);
  assert.ok(arrived.every(event => event.phase === 'transport_arrivals'));
  assert.ok(shipped[1].time >= arrived[0].time);
  assert.equal(result.metrics.launched_sorties, 1);
  assert.equal(result.terminalState.resources[0].inventory.part, 0);
  assert.equal(result.terminalState.resources[1].inventory.part, 0);
});
