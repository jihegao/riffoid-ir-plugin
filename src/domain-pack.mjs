import { resolve } from 'node:path';
import { packageRoot } from './compiler.mjs';
import { RUNTIME_VERSION } from '../browser/runtime.js';

// This describes implemented execution semantics, not a limit on development.
export const domainPack = {
  id: 'aircraft-support-pack/v0.1',
  browserRuntime: RUNTIME_VERSION,
  semanticProfile: 'legacy-minute-v1',
  implemented: ['daily support through 1032 hours (43 days)', 'serial support jobs', 'personnel/equipment reservations',
    'mission notice, dispatch, cancellation, success and return', 'multi-aircraft mission waves',
    'legacy component flight-exposure exponential failure and repair (B1)',
    'fused instance reliability groups and instances (instance-redundancy/v1)',
    'series and k_out_of_n group health', 'flight-exposure exponential failure and per-instance repair',
    'basic preventive maintenance cycles', 'spare consumption and capacity-limited partial supply shipments',
    'immutable run replay'],
  notImplemented: ['arbitrary or mixed SIMLOX distributions', 'per-tail sortie assignment',
    'typed ground-equipment pools', 'complete inventory policy and multi-job fairness',
    'natural completion', 'multi-failure-mode (FailureMode/CRITF)', 'passive standby switchover (ACPA/TSWOV)',
    'no-fault-found (NFFF/NFFT)', 'resource shifts and alternates (SHIFT/ARID)',
    'aircraft type priority (mission_system_priority)',
    'compiler-lowered dispatch_policy (round-robin/min-flight-hours) when omitted from Plan'],
  bounds: { durationMinutes: [1, 61920], aircraftPerMission: [1, 100] },
};

export function domainDevelopment() {
  const root = resolve(packageRoot);
  return {
    kind: 'domain-pack-development', sourceRoot: root,
    guide: resolve(root, 'docs/domain-development.md'),
    paths: Object.fromEntries(Object.entries({
      modelFields: 'docs/model-fields.md', skill: 'skills/riffoid-ir/SKILL.md',
      compilerAdapter: 'scripts/compiler.py', browserRuntime: 'browser/runtime.js',
      capabilityDeclaration: 'src/domain-pack.mjs', project: 'src/project.mjs', tests: 'tests/conformance.test.mjs',
    }).map(([key, path]) => [key, resolve(root, path)])),
    nextStep: 'Inspect the requested semantics in the compiler SDK and browser runtime, implement the missing layers with the host development tools, then validate and return to the requested model. A capability diagnostic is not a development prohibition.',
  };
}

export function domainAgentContext() {
  const development = domainDevelopment();
  return `The installed browser runtime executes aircraft-support-plan/v1alpha2 Plans for both legacy plan.components (B1) and fused instance-redundancy/v1 (as well as v2-calendar / v3-distributions plans when compiled). Mixing legacy components with fused reliability tables is rejected. This is an execution boundary, not a prohibition on domain-pack development. A user request to add capabilities or extend the IR pack uses the host read/edit/bash tools even in IR mode. Inspect the actual gap and continue implementation and validation within the user's scope; do not refuse solely because a capability is not implemented. Read ${JSON.stringify(development.guide)}; installed plugin source: ${JSON.stringify(development.sourceRoot)}. Ask only for missing business values or actual host permission limits. Never claim new semantics work by adding ignored JSON fields or bypassing runtime checks.`;
}
