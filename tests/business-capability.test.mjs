import test from 'node:test';
import assert from 'node:assert/strict';
import { businessBrowserDiagnostics } from '../src/business-capability.mjs';

const input = distribution => ({ payload: { sections: { equipment_tree: { collections: { components: [
  { definition: { instances: [{ failure_distribution: distribution }] } },
] } } } } });

test('browser capability rejects lossy distributions and calendar clocks', () => {
  assert.deepEqual(businessBrowserDiagnostics(input({ distributionType: 'exponential', timeBasis: 'flight_hour' })), []);
  for (const name of ['weibull', 'lognormal', 'fixed', 'normal']) {
    const diagnostics = businessBrowserDiagnostics(input({ distributionType: name }));
    assert.equal(diagnostics[0]?.code, 'unsupported_browser_distribution');
    assert.match(diagnostics[0].path, /instances\[0\]\.failure_distribution/);
  }
  assert.equal(businessBrowserDiagnostics(input({ distributionType: 'exponential', timeBasis: 'calendar_hour' }))[0]?.code, 'unsupported_browser_failure_clock');
});

test('browser rejects unsupported high-level fields instead of silently dropping them', () => {
  for (const field of ['failure_modes', 'standby_mode', 'switchover_minutes', 'no_fault_found_probability',
    'no_fault_found_turnaround', 'shift_schedule', 'alternate_resources', 'mission_system_priority']) {
    const model = input({ distributionType: 'exponential', timeBasis: 'flight_hour' });
    model.payload.sections.equipment_tree.collections.components[0].definition[field] = field === 'failure_modes' ? [{ id: 'mode' }] : 'enabled';
    const diagnostic = businessBrowserDiagnostics(model).find(item => item.code === 'unsupported_browser_business_semantics');
    assert.ok(diagnostic, field);
    assert.ok(diagnostic.path.endsWith(`.${field}`));
  }
  const model = input({});
  model.payload.sections.equipment_tree.collections.components[0].definition.failure_modes = [];
  assert.deepEqual(businessBrowserDiagnostics(model), []);
});

test('browser rejects unpreserved non-default dispatch_policy instead of falling back silently', () => {
  for (const policy of ['round-robin', 'min-flight-hours']) {
    const model = { payload: { sections: { mission_profile: { properties: { dispatch_policy: policy } } } } };
    const missing = businessBrowserDiagnostics(model, {});
    assert.equal(missing[0]?.code, 'unpreserved_dispatch_policy');
    assert.equal(missing[0]?.path, 'business.sections.mission_profile.properties.dispatch_policy');
    assert.deepEqual(businessBrowserDiagnostics(model, { dispatch_policy: policy }), []);
  }
  const defaultModel = { payload: { sections: { mission_profile: { properties: { dispatch_policy: 'default' } } } } };
  assert.deepEqual(businessBrowserDiagnostics(defaultModel, {}), []);
});
