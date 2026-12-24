import test from 'node:test';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { planDiagnostics } from '../browser/runtime.js';

test('invalid supply routes are rejected before running', async () => {
  const plan = JSON.parse(await readFile(new URL('./fixtures/reliability/fused-k-out-of-n-plan.json', import.meta.url)));
  plan.resource_nodes.push({ ...plan.resource_nodes[0], index: 1, node_id: 'depot' });
  const route = { route_id: 'r', source_node_index: 1, destination_node_index: 0, product_id: 'part', capacity: 1, transport_minutes: 0 };
  plan.supply_routes = [route];
  assert.deepEqual(planDiagnostics(plan), []);
  for (const changes of [{ capacity: 0 }, { capacity: 1.5 }, { transport_minutes: -1 },
    { source_node_index: 99 }, { source_node_index: 0 }, { product_id: 7 }]) {
    plan.supply_routes = [{ ...route, ...changes }];
    assert.ok(planDiagnostics(plan).some(d => d.path === 'plan.supply_routes[0]'), JSON.stringify(changes));
  }
  plan.supply_routes = {};
  assert.ok(planDiagnostics(plan).some(d => d.path === 'plan.supply_routes'));
});
