// Browser plans currently contain rates, not the original distribution/clock.
// Check the sealed Business input before a lossy lowering can be dispatched.
export function businessBrowserDiagnostics(business, plan) {
  const diagnostics = [];
  const unsupportedFields = new Map([
    ['failure_modes', 'multiple failure modes'],
    ['standby_mode', 'active/passive standby'],
    ['switchover_minutes', 'standby switchover time'],
    ['no_fault_found_probability', 'no-fault-found probability'],
    ['no_fault_found_turnaround', 'no-fault-found turnaround'],
    ['shift_schedule', 'resource shift schedules'],
    ['alternate_resources', 'alternate resources'],
    ['mission_system_priority', 'aircraft type priority'],
  ]);
  function visit(value, path) {
    if (!value || typeof value !== 'object') return;
    if (Array.isArray(value)) { value.forEach((item, index) => visit(item, `${path}[${index}]`)); return; }
    for (const [key, child] of Object.entries(value)) {
      const childPath = `${path}.${key}`;
      const populated = child !== null && child !== undefined && child !== '' &&
        (typeof child !== 'object' || Object.keys(child).length > 0);
      if (unsupportedFields.has(key) && populated) {
        diagnostics.push({ code: 'unsupported_browser_business_semantics', stage: 'browser-capability', path: childPath,
          message: `Browser runtime cannot execute ${unsupportedFields.get(key)}; preserve the source data and do not run this model as equivalent.` });
      }
      if (key === 'failure_distribution' && child && typeof child === 'object' && !Array.isArray(child)) {
        const distribution = child.distributionType ?? child.distribution_type;
        const clock = child.timeBasis ?? child.time_basis;
        const kind = typeof distribution === 'string' ? distribution.trim().toLowerCase() : '';
        const supportedExact = plan?.reliability_policy === 'instance-redundancy/v3-distributions' && ['weibull', '威布尔', '威布尔分布', 'lognormal', '对数正态', '对数正态分布'].includes(kind);
        if (kind && !supportedExact && !['exponential', '指数分布', '指数'].includes(kind)) {
          diagnostics.push({ code: 'unsupported_browser_distribution', stage: 'browser-capability', path: childPath,
            message: `Browser runtime cannot execute ${distribution} failure sampling; an equivalent exponential rate is not the same distribution.` });
        }
        if (typeof clock === 'string' && ['calendar', 'calendar_hour'].includes(clock.trim().toLowerCase()) && !['instance-redundancy/v2-calendar', 'instance-redundancy/v3-distributions'].includes(plan?.reliability_policy)) {
          diagnostics.push({ code: 'unsupported_browser_failure_clock', stage: 'browser-capability', path: `${childPath}.timeBasis`,
            message: 'Browser runtime cannot execute an independent calendar-hour failure clock.' });
        }
      }
      visit(child, childPath);
    }
  }
  const sections = business?.payload?.sections ?? {};
  for (const [name, section] of Object.entries(sections)) {
    visit(section, `business.sections.${name}`);
  }
  const requestedDispatch = sections?.mission_profile?.properties?.dispatch_policy;
  if (typeof requestedDispatch === 'string') {
    const trimmed = requestedDispatch.trim();
    if (trimmed && trimmed !== 'default' && plan?.dispatch_policy !== trimmed) {
      diagnostics.push({
        code: 'unpreserved_dispatch_policy',
        stage: 'browser-capability',
        path: 'business.sections.mission_profile.properties.dispatch_policy',
        message: `Compiler did not preserve mission_profile.properties.dispatch_policy (${trimmed}) in the compiled Plan; refusing to fall back to default dispatch.`,
      });
    }
  }
  return diagnostics;
}
