import assert from 'node:assert/strict';
import test from 'node:test';
import { readFile, mkdtemp } from 'node:fs/promises';
import { join } from 'node:path';
import { tmpdir } from 'node:os';
import { execFileSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import { IrProject } from '../src/project.mjs';
import { executePlan } from '../browser/runtime.js';

test('compiled Business IR executes PM with capacity-limited spare deliveries', async () => {
  const draft = JSON.parse(await readFile(new URL('../acceptance/fused-k2/business-ir.json', import.meta.url)));
  const sections = draft.payload.sections;
  sections.equipment_tree.collections.components[0].definition.instances.forEach(instance => { instance.failure_rate_per_hour = 0; });
  sections.aircraft.collections.assets[0].definition.preventive_cycles = [{ id: 'pm-cycle', activity_id: 'pm-check', thresholds: { calendar_days: 1 }, initial_life_state: { calendar_days: 1 } }];
  sections.support_activities.collections.activities.push({ business_id: 'pm-check', source_path: 'support_activities.activities[4]', definition: {
    id: 'pm-check', name: 'Preventive check', activity_type: 'preventive', aircraft_model: 'F35', resource_id: 'flight-line', priority: 1,
    jobs: [{ activityCode: 'PM-1', durationMinutes: 2, personnel: [{ quantity: 1 }], equipment: [{ quantity: 1 }], spare: [{ product_id: 'part', quantity: 3 }], predecessors: [] }],
  }});
  sections.support_network.collections.nodes.push({ business_id: 'depot', source_path: 'support_network.nodes[1]', definition: { id: 'depot', personnel_capacity: 1, equipment_capacity: 1, inventory: { part: 3 } } });
  sections.support_network.properties.organization_graph = { transport_policies: [{ id: 'supply', from: 'depot', to: 'flight-line', product_id: 'part', capacity: 1, transport_minutes: 3 }] };
  const source = process.env.RIFFOID_TEST_COMPILER_SOURCE;
  const compiler = source ? async (action, input, output) => {
    const script = fileURLToPath(new URL('../scripts/compiler.py', import.meta.url));
    const code = "import sys,runpy; sys.path.insert(0,sys.argv[1]); script=sys.argv[2]; sys.argv=[script,*sys.argv[3:]]; runpy.run_path(script,run_name='__main__')";
    try { return JSON.parse(execFileSync(process.env.RIFFOID_IR_PYTHON || 'python3', ['-c', code, source, script, action, input, ...(output ? [output] : [])], { encoding: 'utf8' })); }
    catch (error) { return JSON.parse(error.stdout || '{}'); }
  } : undefined;
  const project = new IrProject(await mkdtemp(join(process.env.RIFFOID_TEST_TMP || tmpdir(), 'riffoid-pm-chain-')), { ...(compiler ? { compiler } : {}) });
  await project.write('model/business-ir.draft.json', draft);
  const checked = await project.check({ draftRef: 'model/business-ir.draft.json' });
  assert.equal(checked.status, 'passed', JSON.stringify(checked));
  const compiled = await project.compile({ sealedRef: checked.sealedRef });
  assert.equal(compiled.status, 'succeeded', JSON.stringify(compiled));
  const { plan } = await project.read(compiled.browserArtifactRef);
  assert.equal(plan.preventive_cycles.length, 1);
  assert.equal(plan.supply_routes[0].capacity, 1);
  assert.deepEqual(plan.activities.at(-1).steps[0].spares, [['part', 3]]);
  const result = executePlan(plan);
  for (const kind of ['preventive_maintenance_created', 'spare_shipment_arrived', 'preventive_maintenance_completed']) {
    assert.ok(result.events.some(event => event.kind === kind), kind);
  }
  assert.deepEqual(result.events.filter(event => event.kind === 'organization_transport_dispatched').map(event => event.details.quantity), [1, 1, 1]);
  assert.equal(result.terminalState.resources[1].inventory.part, 0);
  const instance = sections.equipment_tree.collections.components[0].definition.instances[0];
  delete instance.failure_rate_per_hour;
  instance.failure_distribution = { distributionType: 'normal', parameters: 'mean=100' };
  await project.write('model/business-ir.draft.json', draft);
  const unsupportedCheck = await project.check({ draftRef: 'model/business-ir.draft.json' });
  assert.equal(unsupportedCheck.status, 'passed', JSON.stringify(unsupportedCheck));
  const unsupportedCompile = await project.compile({ sealedRef: unsupportedCheck.sealedRef });
  assert.equal(unsupportedCompile.status, 'failed', JSON.stringify(unsupportedCompile));
  assert.ok(unsupportedCompile.diagnostics.some(d => d.code === 'unsupported_browser_distribution'));
  delete instance.failure_distribution;
  instance.failure_rate_per_hour = 0;
  sections.equipment_tree.collections.components[0].definition.failure_modes = [{ id: 'critical-mode' }];
  await project.write('model/business-ir.draft.json', draft);
  const modeCheck = await project.check({ draftRef: 'model/business-ir.draft.json' });
  assert.equal(modeCheck.status, 'passed', JSON.stringify(modeCheck));
  const modeCompile = await project.compile({ sealedRef: modeCheck.sealedRef });
  assert.equal(modeCompile.status, 'failed', JSON.stringify(modeCompile));
  assert.ok(modeCompile.diagnostics.some(d => d.code === 'unsupported_browser_business_semantics' && d.path.endsWith('.failure_modes')));
});

test('compiled dispatch policies select aircraft during preparation', async () => {
  const fixture = JSON.parse(await readFile(new URL('../acceptance/fused-k2/business-ir.json', import.meta.url)));
  const source = process.env.RIFFOID_TEST_COMPILER_SOURCE;
  const compiler = source ? async (action, input, output) => {
    const script = fileURLToPath(new URL('../scripts/compiler.py', import.meta.url));
    const code = "import sys,runpy; sys.path.insert(0,sys.argv[1]); script=sys.argv[2]; sys.argv=[script,*sys.argv[3:]]; runpy.run_path(script,run_name='__main__')";
    try { return JSON.parse(execFileSync(process.env.RIFFOID_IR_PYTHON || 'python3', ['-c', code, source, script, action, input, ...(output ? [output] : [])], { encoding: 'utf8' })); }
    catch (error) { return JSON.parse(error.stdout || '{}'); }
  } : undefined;
  const project = new IrProject(await mkdtemp(join(process.env.RIFFOID_TEST_TMP || tmpdir(), 'riffoid-dispatch-chain-')), { ...(compiler ? { compiler } : {}) });
  for (const policy of ['round-robin', 'min-flight-hours']) {
    const draft = structuredClone(fixture), s = draft.payload.sections;
    s.equipment_tree.collections.components[0].definition.instances.forEach(instance => { instance.failure_rate_per_hour = 0; });
    s.aircraft.properties.fleet_count = 2;
    s.aircraft.properties.initial_ready = 2;
    const first = s.aircraft.collections.assets[0];
    first.definition.initial_life_state = { flight_hours: 100 };
    const second = structuredClone(first);
    second.business_id = 'F35-02';
    second.source_path = 'aircraft.assets[1]';
    second.definition.tail_number = 'F35-02';
    second.definition.initial_life_state.flight_hours = 10;
    s.aircraft.collections.assets.push(second);
    s.mission_profile.properties.dispatch_policy = policy;
    s.mission_profile.properties.duration_minutes = 120;
    s.time.properties.duration_minutes = 120;
    s.time.properties.requested_steps = 120;
    s.stop_policy.properties.conditions[0].duration_minutes = 120;
    const tasks = s.mission_profile.collections.composite_tasks[0].definition.taskItems;
    tasks.push({ ...tasks[0], id: 'second-sortie', firstWaveTime: '01:00' });
    await project.write('model/business-ir.draft.json', draft);
    const checked = await project.check({ draftRef: 'model/business-ir.draft.json' });
    assert.equal(checked.status, 'passed', JSON.stringify(checked));
    const compiled = await project.compile({ sealedRef: checked.sealedRef });
    if (compiled.status === 'failed') {
      assert.ok(
        compiled.diagnostics.some(
          d => d.code === 'unpreserved_dispatch_policy' && d.path === 'business.sections.mission_profile.properties.dispatch_policy',
        ),
        JSON.stringify(compiled),
      );
      continue;
    }
    assert.equal(compiled.status, 'succeeded', JSON.stringify(compiled));
    const { plan } = await project.read(compiled.browserArtifactRef);
    assert.equal(plan.dispatch_policy, policy);
    const launches = executePlan(plan).events.filter(event => event.kind === 'mission_launched');
    assert.equal(launches.length, 2);
    if (policy === 'round-robin') assert.deepEqual(launches.map(event => event.details.aircraft[0]), ['F35-01', 'F35-02']);
    else assert.deepEqual(launches.map(event => event.details.aircraft[0]), ['F35-02', 'F35-02']);
  }
});

test('compiled Business IR keeps concurrent spare reservations with their jobs', async () => {
  const draft = JSON.parse(await readFile(new URL('../acceptance/fused-k2/business-ir.json', import.meta.url)));
  const s = draft.payload.sections;
  s.equipment_tree.collections.components[0].definition.instances.forEach(instance => { instance.failure_rate_per_hour = 0; });
  s.aircraft.properties.fleet_count = 2;
  s.aircraft.properties.initial_ready = 2;
  const second = structuredClone(s.aircraft.collections.assets[0]);
  second.business_id = 'F35-02';
  second.source_path = 'aircraft.assets[1]';
  second.definition.tail_number = 'F35-02';
  s.aircraft.collections.assets.push(second);
  s.mission_profile.collections.basic_missions[0].definition.cancelMinutes = 20;
  const items = s.mission_profile.collections.composite_tasks[0].definition.taskItems;
  items.push({ ...items[0], id: 'second-sortie' });
  s.support_activities.collections.activities[0].definition.jobs[0].spare = [{ product_id: 'part', quantity: 1 }];
  s.support_network.collections.nodes.push({ business_id: 'depot', source_path: 'support_network.nodes[1]', definition: { id: 'depot', personnel_capacity: 1, equipment_capacity: 1, inventory: { part: 2 } } });
  s.support_network.properties.organization_graph = { transport_policies: [{ id: 'supply', from: 'depot', to: 'flight-line', product_id: 'part', capacity: 1, transport_minutes: 3 }] };
  const source = process.env.RIFFOID_TEST_COMPILER_SOURCE;
  const compiler = source ? async (action, input, output) => {
    const script = fileURLToPath(new URL('../scripts/compiler.py', import.meta.url));
    const code = "import sys,runpy; sys.path.insert(0,sys.argv[1]); script=sys.argv[2]; sys.argv=[script,*sys.argv[3:]]; runpy.run_path(script,run_name='__main__')";
    try { return JSON.parse(execFileSync(process.env.RIFFOID_IR_PYTHON || 'python3', ['-c', code, source, script, action, input, ...(output ? [output] : [])], { encoding: 'utf8' })); }
    catch (error) { return JSON.parse(error.stdout || '{}'); }
  } : undefined;
  const project = new IrProject(await mkdtemp(join(process.env.RIFFOID_TEST_TMP || tmpdir(), 'riffoid-reservation-chain-')), { ...(compiler ? { compiler } : {}) });
  await project.write('model/business-ir.draft.json', draft);
  const checked = await project.check({ draftRef: 'model/business-ir.draft.json' });
  assert.equal(checked.status, 'passed', JSON.stringify(checked));
  const compiled = await project.compile({ sealedRef: checked.sealedRef });
  assert.equal(compiled.status, 'succeeded', JSON.stringify(compiled));
  const { plan } = await project.read(compiled.browserArtifactRef);
  const result = executePlan(plan);
  const arrivals = result.events.filter(event => event.kind === 'spare_shipment_arrived');
  assert.equal(arrivals.length, 2);
  assert.equal(new Set(arrivals.map(event => event.details.job_id)).size, 2);
  assert.ok(arrivals.every(event => event.details.reserved));
  assert.equal(result.metrics.launched_sorties, 2);
  assert.equal(result.terminalState.resources[1].inventory.part, 0);
});
