// Aircraft daily-support Plan interpreter. No Business JSON or expected-result
// fixtures are imported by the execution path. Failure sampling uses the same
// MT19937 sequence as CPython random.Random; the clock advances only while flying.
export const RUNTIME_VERSION = 'aircraft-support-browser/0.5.0';
// 1032 h scenario horizon (61920 minutes); the runtime enforces this upper bound.
export const MAX_HORIZON_MINUTES = 61920;
export const RELIABILITY_POLICY = 'instance-redundancy/v1';
export const CALENDAR_RELIABILITY_POLICY = 'instance-redundancy/v2-calendar';
export const DISTRIBUTION_RELIABILITY_POLICY = 'instance-redundancy/v3-distributions';
export const EXPOSURE_POLICY_STANDBY = 'flight-and-standby';
export const PHASES = ['transport_arrivals', 'mission_returns', 'job_progress_and_completions', 'failures',
  'operations_postflight_before_preparation', 'preventive_generation', 'preflight_generation', 'resource_dispatch',
  'mission_dispatch', 'operations_postflight_after_dispatch', 'mission_success', 'daily_readiness',
  'operational_availability', 'downtime', 'stop'];

function pythonRandom(seed) {
  const N = 624, M = 397, MATRIX_A = 0x9908b0df, UPPER = 0x80000000, LOWER = 0x7fffffff;
  const mt = new Uint32Array(N);
  let index = N;
  const initGenrand = s => {
    mt[0] = s >>> 0;
    for (let i = 1; i < N; i++) mt[i] = (Math.imul(1812433253, mt[i - 1] ^ (mt[i - 1] >>> 30)) + i) >>> 0;
  };
  const initByArray = key => {
    initGenrand(19650218);
    let i = 1, j = 0;
    for (let k = Math.max(N, key.length); k; k--) {
      mt[i] = ((mt[i] ^ Math.imul(mt[i - 1] ^ (mt[i - 1] >>> 30), 1664525)) + key[j] + j) >>> 0;
      if (++i >= N) { mt[0] = mt[N - 1]; i = 1; }
      if (++j >= key.length) j = 0;
    }
    for (let k = N - 1; k; k--) {
      mt[i] = ((mt[i] ^ Math.imul(mt[i - 1] ^ (mt[i - 1] >>> 30), 1566083941)) - i) >>> 0;
      if (++i >= N) { mt[0] = mt[N - 1]; i = 1; }
    }
    mt[0] = 0x80000000;
    index = N;
  };
  let value = BigInt(seed);
  const key = [];
  if (value === 0n) key.push(0);
  while (value > 0n) { key.push(Number(value & 0xffffffffn)); value >>= 32n; }
  initByArray(key);
  const nextUint32 = () => {
    if (index >= N) {
      for (let k = 0; k < N - M; k++) {
        const y = (mt[k] & UPPER) | (mt[k + 1] & LOWER);
        mt[k] = (mt[k + M] ^ (y >>> 1) ^ (y & 1 ? MATRIX_A : 0)) >>> 0;
      }
      for (let k = N - M; k < N - 1; k++) {
        const y = (mt[k] & UPPER) | (mt[k + 1] & LOWER);
        mt[k] = (mt[k + (M - N)] ^ (y >>> 1) ^ (y & 1 ? MATRIX_A : 0)) >>> 0;
      }
      const y = (mt[N - 1] & UPPER) | (mt[0] & LOWER);
      mt[N - 1] = (mt[M - 1] ^ (y >>> 1) ^ (y & 1 ? MATRIX_A : 0)) >>> 0;
      index = 0;
    }
    let y = mt[index++];
    y = (y ^ (y >>> 11)) >>> 0;
    y = (y ^ ((y << 7) & 0x9d2c5680)) >>> 0;
    y = (y ^ ((y << 15) & 0xefc60000)) >>> 0;
    return (y ^ (y >>> 18)) >>> 0;
  };
  return {
    random() {
      return ((nextUint32() >>> 5) * 67108864 + (nextUint32() >>> 6)) / 9007199254740992;
    },
    expovariate(lambda) { return -Math.log(1 - this.random()) / lambda; },
  };
}

export function planDiagnostics(plan) {
  const diagnostics = [];
  const reject = (path, message) => diagnostics.push({ code: 'unsupported_browser_plan', stage: 'browser-capability', path, message });
  if (!plan || typeof plan !== 'object') { reject('plan', 'Plan object required'); return diagnostics; }
  const isFused = plan.reliability_policy != null;
  if (isFused && ![RELIABILITY_POLICY, CALENDAR_RELIABILITY_POLICY, DISTRIBUTION_RELIABILITY_POLICY].includes(plan.reliability_policy)) {
    reject('plan.reliability_policy', 'Requires a supported fused reliability policy or omitted reliability_policy for legacy plans');
    return diagnostics;
  }
  for (const [key, expected] of Object.entries({ plan_version: 'aircraft-support-plan/v1alpha2', domain: 'aircraft-support',
    semantic_profile: 'legacy-minute-v1', rng_profile: 'legacy-sequential-v1', work_policy: 'stable-topological-serial' })) {
    if (plan[key] !== expected) reject(`plan.${key}`, `Requires ${expected}`);
  }
  if (JSON.stringify(plan.phases) !== JSON.stringify(PHASES)) reject('plan.phases', 'Exact legacy minute phase ordering required');
  if (!Number.isInteger(plan.duration_minutes) || plan.duration_minutes < 1 || plan.duration_minutes > MAX_HORIZON_MINUTES) {
    reject('plan.duration_minutes', `Bounded horizon in [1,${MAX_HORIZON_MINUTES}] required`);
  }
  if (plan.natural_completion_enabled) reject('plan.natural_completion_enabled', 'Only duration stop is supported');
  if (plan.failure_exposure_policy !== undefined && (!isFused || plan.failure_exposure_policy !== EXPOSURE_POLICY_STANDBY)) {
    reject('plan.failure_exposure_policy', isFused
      ? `Only ${EXPOSURE_POLICY_STANDBY} may be declared; omit the field for flight-only exposure`
      : 'Failure exposure policy requires a fused reliability policy');
  }
  if (plan.dispatch_policy !== undefined && plan.dispatch_policy !== null && !['default', 'round-robin', 'min-flight-hours'].includes(plan.dispatch_policy)) {
    reject('plan.dispatch_policy', 'Unsupported dispatch_policy; expected default, round-robin, or min-flight-hours');
  }
  if (!Array.isArray(plan.unsupported_features) || plan.unsupported_features.length) {
    reject('plan.unsupported_features', 'This capability is outside the supported daily-support subset');
  }
  if (plan.resource_dispatch_index) reject('plan.resource_dispatch_index', 'Indexed dispatch is unsupported');
  for (const key of ['aircraft', 'missions', 'activities', 'resource_nodes']) {
    if (!Array.isArray(plan[key]) || !plan[key].length || plan[key].length > 100) reject(`plan.${key}`, 'Requires 1–100 entries');
  }
  if (isFused) {
    if (!Array.isArray(plan.components) || plan.components.length) reject('plan.components', 'Fused reliability Plan must not carry legacy components');
    for (const key of ['component_groups', 'component_instances']) {
      if (!Array.isArray(plan[key]) || !plan[key].length) reject(`plan.${key}`, 'Fused reliability Plan requires a nonempty table');
    }
  } else {
    if (!Array.isArray(plan.components) || !plan.components.length || plan.components.length > 100) {
      reject('plan.components', 'Legacy Plan requires 1–100 components');
    }
    for (const key of ['component_groups', 'component_instances']) {
      if (Array.isArray(plan[key]) && plan[key].length) {
        reject(`plan.${key}`, 'Legacy Plan must not carry fused reliability tables without reliability_policy');
      }
    }
    if (plan.failure_clocks !== undefined) reject('plan.failure_clocks', 'Failure clocks require a fused reliability policy');
    if (plan.failure_models !== undefined) reject('plan.failure_models', 'Failure models require a fused reliability policy');
  }
  if (diagnostics.length) return diagnostics;
  plan.aircraft.forEach((item, i) => {
    if (item.index !== i || item.initial_state !== 'available') reject(`plan.aircraft[${i}]`, 'Contiguous indexes and available initial state required');
  });
  if (!isFused) {
    plan.components.forEach((item, i) => {
      if (!Number.isFinite(item.failure_rate_per_hour) || item.failure_rate_per_hour < 0) reject(`plan.components[${i}]`, 'Failure rate must be a nonnegative finite hourly rate');
      if (item.index !== i || !Number.isInteger(item.quantity) || item.quantity < 1 || !Number.isInteger(item.failure_threshold) || item.failure_threshold < 0) {
        reject(`plan.components[${i}]`, 'Contiguous indexes, positive quantity and nonnegative failure_threshold required');
      }
      const repair = item.repair_activity_index;
      if (item.failure_rate_per_hour > 0 && !(Number.isInteger(repair) && repair >= 0 && plan.activities[repair]?.kind === 'repair')) {
        reject(`plan.components[${i}]`, 'A positive failure rate requires a compiled repair activity');
      }
      if (repair !== -1 && plan.activities[repair]?.kind !== 'repair') reject(`plan.components[${i}]`, 'Repair activity index is invalid');
    });
  }
  const groups = isFused ? plan.component_groups : [], instances = isFused ? plan.component_instances : [];
  const groupIds = new Set();
  groups.forEach((group, i) => {
    const path = `plan.component_groups[${i}]`;
    if (group.index !== i || typeof group.group_id !== 'string' || !group.group_id || groupIds.has(group.group_id)) {
      reject(path, 'Contiguous indexes and unique nonempty group_id required'); return;
    }
    groupIds.add(group.group_id);
    if (typeof group.component_type_id !== 'string' || !group.component_type_id) reject(path, 'component_type_id required');
    if (!Number.isInteger(group.quantity) || group.quantity < 1) reject(path, 'Positive integer quantity required');
    if (!['series', 'k_out_of_n'].includes(group.redundancy_kind)) reject(path, 'redundancy_kind must be series or k_out_of_n');
    else {
      if (group.redundancy_n !== group.quantity) reject(path, 'redundancy_n must equal quantity');
      if (group.redundancy_kind === 'series') {
        if (!(group.redundancy_k === 0 || group.redundancy_k == null)) reject(path, 'Series groups must not define redundancy_k');
      } else if (!Number.isInteger(group.redundancy_k) || group.redundancy_k < 1 || group.redundancy_k > group.redundancy_n) {
        reject(path, 'k_out_of_n requires 1 <= redundancy_k <= redundancy_n');
      }
    }
    if (!Number.isInteger(group.parent_group_index) || group.parent_group_index < -1 || group.parent_group_index >= groups.length) reject(path, 'Valid parent_group_index required');
    if (!Array.isArray(group.aircraft_indexes) || group.aircraft_indexes.some(index => !Number.isInteger(index) || index < 0 || index >= plan.aircraft.length)) {
      reject(path, 'Valid aircraft_indexes required');
    }
    if (!Number.isInteger(group.repair_activity_index) || group.repair_activity_index < -1) reject(path, 'Repair activity index is invalid');
    if (!Number.isInteger(group.repair_duration_minutes) || group.repair_duration_minutes < 0) reject(path, 'Nonnegative integer repair duration required');
  });
  const instanceIds = new Set(), instanceCounts = new Map();
  instances.forEach((instance, i) => {
    const path = `plan.component_instances[${i}]`;
    if (instance.index !== i || typeof instance.instance_template_id !== 'string' || !instance.instance_template_id || instanceIds.has(instance.instance_template_id)) {
      reject(path, 'Contiguous indexes and unique nonempty instance_template_id required'); return;
    }
    instanceIds.add(instance.instance_template_id);
    if (!Number.isInteger(instance.group_index) || instance.group_index < 0 || instance.group_index >= groups.length) reject(path, 'Valid group_index required');
    else instanceCounts.set(instance.group_index, (instanceCounts.get(instance.group_index) ?? 0) + 1);
    if (!Number.isFinite(instance.failure_rate_per_hour) || instance.failure_rate_per_hour < 0) reject(path, 'Failure rate must be a nonnegative finite hourly rate');
    if (!Number.isInteger(instance.parent_instance_index) || instance.parent_instance_index < -1 || instance.parent_instance_index >= instances.length) {
      reject(path, 'Valid parent_instance_index required');
    }
    if (!Number.isInteger(instance.repair_activity_index) || instance.repair_activity_index < -1) reject(path, 'Repair activity index is invalid');
    if (!Number.isInteger(instance.repair_duration_minutes) || instance.repair_duration_minutes < 0) reject(path, 'Nonnegative integer repair duration required');
  });
  const clocks = plan.failure_clocks;
  if (plan.reliability_policy === CALENDAR_RELIABILITY_POLICY || (plan.reliability_policy === DISTRIBUTION_RELIABILITY_POLICY && clocks !== undefined)) {
    if (!clocks || typeof clocks !== 'object' || Array.isArray(clocks) || !Object.keys(clocks).length ||
      Object.entries(clocks).some(([id, clock]) => !instanceIds.has(id) || clock !== 'calendar_hour'))
      reject('plan.failure_clocks', 'Calendar clocks require valid instance IDs and calendar_hour values');
  } else if (clocks !== undefined) reject('plan.failure_clocks', 'Failure clocks require the calendar reliability policy');
  const models = plan.failure_models;
  if (plan.reliability_policy === DISTRIBUTION_RELIABILITY_POLICY) {
    if (!models || typeof models !== 'object' || Array.isArray(models) || !Object.keys(models).length) reject('plan.failure_models', 'Distribution models must be a nonempty object');
    else for (const [id, model] of Object.entries(models)) {
      const keys = model && typeof model === 'object' ? Object.keys(model).sort().join(',') : '';
      const common = instanceIds.has(id) && !clocks?.[id] && ['flight_hour', 'calendar_hour'].includes(model?.time_basis);
      const weibull = model?.distribution === 'weibull' && keys === 'distribution,scale_hours,shape,time_basis' && Number.isFinite(model.shape) && model.shape > 0 && Number.isFinite(model.scale_hours) && model.scale_hours > 0;
      const lognormal = model?.distribution === 'lognormal' && keys === 'distribution,mu,sigma,time_basis' && Number.isFinite(model.mu) && Number.isFinite(model.sigma) && model.sigma >= 0;
      if (!common || !(weibull || lognormal)) reject(`plan.failure_models.${id}`, 'Invalid instance failure distribution');
    }
  } else if (models !== undefined) reject('plan.failure_models', 'Failure models require the distribution reliability policy');
  groups.forEach((group, i) => {
    if ((instanceCounts.get(i) ?? 0) !== group.quantity) reject(`plan.component_groups[${i}]`, 'quantity must equal the number of instances');
  });
  instances.forEach((instance, i) => {
    const group = groups[instance.group_index];
    if (!group) return;
    if (group.parent_group_index < 0) {
      if (instance.parent_instance_index !== -1) reject(`plan.component_instances[${i}]`, 'Root group instances must not define parent_instance_index');
    } else {
      const parent = instances[instance.parent_instance_index];
      if (!parent || parent.group_index !== group.parent_group_index) reject(`plan.component_instances[${i}]`, 'Parent instance must belong to the parent group');
    }
  });
  plan.resource_nodes.forEach((item, i) => {
    if (item.index !== i || ![item.personnel_capacity, item.equipment_capacity].every(x => Number.isInteger(x) && x >= 0 && x <= 1000)) {
      reject(`plan.resource_nodes[${i}]`, 'Bounded integer capacities required');
    }
  });
  if (plan.supply_routes !== undefined && !Array.isArray(plan.supply_routes)) {
    reject('plan.supply_routes', 'Supply routes must be an array');
  } else for (const [i, route] of (plan.supply_routes ?? []).entries()) {
    if (!route || !Number.isInteger(route.source_node_index) || !plan.resource_nodes[route.source_node_index]
      || !Number.isInteger(route.destination_node_index) || !plan.resource_nodes[route.destination_node_index]
      || route.source_node_index === route.destination_node_index || !Number.isSafeInteger(route.capacity) || route.capacity < 1
      || !Number.isSafeInteger(route.transport_minutes) || route.transport_minutes < 0
      || (route.product_id !== undefined && typeof route.product_id !== 'string'))
      reject(`plan.supply_routes[${i}]`, 'Supply route requires distinct valid nodes, positive integer capacity, nonnegative integer travel minutes and a string product ID');
  }
  const matches = (a, model) => !model || [a.model, a.aircraft_type].includes(model);
  plan.missions.forEach((item, i) => {
    if (item.index !== i || !item.operations_plan_group_id
      || !Number.isInteger(item.required_aircraft) || item.required_aircraft < 1
      || !Number.isInteger(item.min_required_aircraft) || item.min_required_aircraft < 1 || item.min_required_aircraft > item.required_aircraft
      || ![item.planned_start, item.preparation_start, item.duration_minutes, item.cancel_minutes, item.priority].every(Number.isInteger)
      || item.preparation_start < 0 || item.preparation_start > item.planned_start || item.planned_start < 1 || item.planned_start >= MAX_HORIZON_MINUTES
      || item.duration_minutes < 1 || item.duration_minutes > MAX_HORIZON_MINUTES || item.cancel_minutes < 0 || item.success_point < 0 || item.success_point > 1) {
      reject(`plan.missions[${i}]`, 'Valid integer minute timing and aircraft counts required');
    }
    for (const aircraft of plan.aircraft.filter(a => matches(a, item.required_aircraft_type))) {
      for (const phase of ['preflight', 'relaunch', 'postflight']) {
        if (plan.activities.filter(a => a.plan_group_id === item.operations_plan_group_id && a.phase === phase && matches(aircraft, a.aircraft_model)).length !== 1) {
          reject(`plan.missions[${i}]`, `Exactly one compatible ${phase} activity required`);
        }
      }
    }
  });
  plan.activities.forEach((item, i) => {
    const repair = item.kind === 'repair' || item.kind === 'preventive';
    const allowed = repair
      ? item.phase === '' || item.phase === 'repair' || item.phase === 'preventive'
      : ['preflight', 'relaunch', 'postflight'].includes(item.phase) && item.kind === item.phase;
    const maintenance = repair
      ? Array.isArray(item.maintenance_methods) && item.maintenance_methods.every(method => method === 'non_replacement')
      : Array.isArray(item.maintenance_methods) && item.maintenance_methods.length === 0;
    if (item.index !== i || !allowed || !maintenance || !plan.resource_nodes[item.resource_node_index] || item.steps.length > 100) {
      reject(`plan.activities[${i}]`, 'Only bounded serial daily-support or non-replacement repair activities are supported');
    }
    item.steps.forEach((step, j) => {
      if (step.index !== j || ![step.duration_minutes, step.personnel, step.equipment].every(x => Number.isInteger(x) && x >= 0 && x <= MAX_HORIZON_MINUTES)) {
        reject(`plan.activities[${i}].steps[${j}]`, 'Nonnegative integer serial durations/resources required');
      }
    });
  });
  return diagnostics;
}

export function executePlan(plan, { seed = 0 } = {}) {
  const diagnostics = planDiagnostics(plan);
  if (!Number.isSafeInteger(seed) || seed < 0) diagnostics.push({ code: 'invalid_seed', stage: 'run', message: 'seed must be a nonnegative safe integer' });
  if (diagnostics.length) throw Object.assign(new Error(diagnostics[0].message), { diagnostics });
  const rng = pythonRandom(seed);
  const isFused = plan.reliability_policy != null;
  const standbyExposure = isFused && plan.failure_exposure_policy === EXPOSURE_POLICY_STANDBY;
  const aircraft = plan.aircraft.map(a => ({ ...a, state: a.initial_state, prepared: new Set(), current: null,
    returnTime: null, operationsDay: null, dailyTakeoffs: 0, totalLandings: 0, group: '', lastMission: null, postflightRequired: false, postflightDue: false,
    failureRemaining: new Map(), componentFailures: new Map(), failedComponent: null,
    inFlightFailure: false, reliabilityStates: new Map(), failedReliabilityInstance: null }));
  const missions = plan.missions.map(() => ({ status: 'scheduled', assigned: [], failed: new Set(), actualStart: null, delay: 0, successEvaluated: false, succeeded: false }));
  const resources = plan.resource_nodes.map(node => {
    const inv = new Map();
    if (Array.isArray(node.inventory)) {
      for (const item of node.inventory) {
        if (Array.isArray(item) && item.length >= 2) inv.set(item[0], Number(item[1]) || 0);
        else if (item && typeof item === 'object' && (item.product_id || item.spare_id)) {
          inv.set(item.product_id || item.spare_id, Number(item.quantity ?? item.initial_quantity ?? 0));
        }
      }
    } else if (node.inventory && typeof node.inventory === 'object') {
      for (const [k, v] of Object.entries(node.inventory)) inv.set(k, Number(v) || 0);
    }
    return { personnel: 0, equipment: 0, downEquipment: 0, equipmentDownTimers: [], inventory: inv };
  });
  const inTransitShipments = [];
  const jobs = [];
  const events = [];
  const delayed = new Set();
  let minute = 0, phase = 'initialize', launched = 0, completed = 0, cancelled = 0, lruFailures = 0, inFlightFailures = 0, failedSorties = 0, roundRobinCursor = 0;
  aircraft.forEach(a => { a.flightMinutes = 0; });
  const dispatchPolicy = plan.dispatch_policy || 'default';
  const matchesMission = (a, m) => {
    if (m.base_node_index != null && (a.node_index ?? 0) !== m.base_node_index) return false;
    if (Array.isArray(m.required_aircraft_types) && m.required_aircraft_types.length) {
      return m.required_aircraft_types.some(t => matches(a, typeof t === 'string' ? t : t.type));
    }
    return matches(a, m.required_aircraft_type);
  };
  const missionTypePriority = (a, m) => {
    if (!Array.isArray(m.required_aircraft_types) || !m.required_aircraft_types.length) return 0;
    const idx = m.required_aircraft_types.findIndex(t => matches(a, typeof t === 'string' ? t : t.type));
    return idx >= 0 ? (typeof m.required_aircraft_types[idx] === 'object' ? (m.required_aircraft_types[idx].priority ?? idx) : idx) : 9999;
  };
  const selectAircraft = (m, mi, excluded = []) => {
    const isEligible = (a, idx) => !excluded.includes(idx) && ready(a, mi) && matchesMission(a, m);
    if (dispatchPolicy === 'round-robin') {
      for (let offset = 0; offset < aircraft.length; offset++) {
        const idx = (roundRobinCursor + offset) % aircraft.length;
        if (isEligible(aircraft[idx], idx)) {
          roundRobinCursor = (idx + 1) % aircraft.length;
          return idx;
        }
      }
      return -1;
    }
    if (dispatchPolicy === 'min-flight-hours') {
      let bestIdx = -1;
      const totalFlightMinutes = a => a.flightMinutes + 60 * (a.initial_flight_hours || 0);
      for (let idx = 0; idx < aircraft.length; idx++) {
        if (!isEligible(aircraft[idx], idx)) continue;
        if (bestIdx < 0 || missionTypePriority(aircraft[idx], m) < missionTypePriority(aircraft[bestIdx], m)
          || (missionTypePriority(aircraft[idx], m) === missionTypePriority(aircraft[bestIdx], m) && totalFlightMinutes(aircraft[idx]) < totalFlightMinutes(aircraft[bestIdx]))) {
          bestIdx = idx;
        }
      }
      return bestIdx;
    }
    let bestIdx = -1;
    for (let idx = 0; idx < aircraft.length; idx++) {
      if (!isEligible(aircraft[idx], idx)) continue;
      if (bestIdx < 0 || missionTypePriority(aircraft[idx], m) < missionTypePriority(aircraft[bestIdx], m)) bestIdx = idx;
    }
    return bestIdx;
  };
  const matches = (a, model) => !model || [a.model, a.aircraft_type].includes(model);
  const missionId = i => i === null ? null : plan.missions[i].mission_id;
  const legacyChildren = new Map();
  if (!isFused) {
    for (const component of plan.components) {
      const list = legacyChildren.get(component.parent_index) ?? [];
      list.push(component.index);
      legacyChildren.set(component.parent_index, list);
    }
  }
  const legacyFailureComponents = isFused
    ? []
    : aircraft.map((_, ai) => plan.components.filter(c => c.failure_rate_per_hour > 0 && c.aircraft_indexes.includes(ai)).map(c => c.index));
  const sampleLegacyFailure = component => {
    let best = Infinity;
    for (let quantity = 0; quantity < component.quantity; quantity++) best = Math.min(best, rng.expovariate(component.failure_rate_per_hour) * 60);
    return best;
  };
  if (!isFused) {
    for (let ai = 0; ai < aircraft.length; ai++) {
      for (const component of plan.components) {
        if (!(component.failure_rate_per_hour > 0)) continue;
        const sampled = sampleLegacyFailure(component);
        if (component.aircraft_indexes.includes(ai)) aircraft[ai].failureRemaining.set(component.index, sampled);
      }
    }
  }
  const reliabilityGroupMembers = isFused ? plan.component_groups.map(() => []) : [];
  const reliabilityLocalIndexes = new Map();
  const reliabilityInstancesByAircraft = aircraft.map(() => []);
  const reliabilityChildren = new Map();
  if (isFused) {
    for (const instance of plan.component_instances) {
      const members = reliabilityGroupMembers[instance.group_index];
      reliabilityLocalIndexes.set(instance.index, members.length);
      members.push(instance.index);
    }
    for (const group of plan.component_groups) {
      if (group.parent_group_index < 0) continue;
      const parent = plan.component_instances[reliabilityGroupMembers[group.index][0]]?.parent_instance_index;
      if (parent >= 0) {
        const list = reliabilityChildren.get(parent) ?? [];
        if (!list.includes(group.index)) list.push(group.index);
        reliabilityChildren.set(parent, list);
      }
    }
    reliabilityInstancesByAircraft.forEach((list, ai) => {
      for (const instance of plan.component_instances) {
        if (plan.component_groups[instance.group_index].aircraft_indexes.includes(ai)) list.push(instance.index);
      }
    });
  }
  aircraft.forEach((a, ai) => {
    const states = new Map();
    for (const instanceIndex of reliabilityInstancesByAircraft[ai]) {
      const instance = plan.component_instances[instanceIndex], group = plan.component_groups[instance.group_index];
      const localIdx = reliabilityLocalIndexes.get(instanceIndex);
      const isPassiveCold = group.standby_mode === 'passive' && group.redundancy_kind === 'k_out_of_n';
      const standbyActive = !isPassiveCold || localIdx < (group.redundancy_k ?? 1);
      const modeStates = Array.isArray(instance.failure_modes) && instance.failure_modes.length
        ? instance.failure_modes.map(m => ({
            mode_id: m.mode_id,
            criticality_factor: m.criticality_factor ?? 1.0,
            failure_rate_per_hour: Number(m.failure_rate_per_hour || 0),
            time_basis: m.time_basis,
            remainingExposure: Number(m.failure_rate_per_hour || 0) > 0 ? rng.expovariate(Number(m.failure_rate_per_hour)) * 60 : Infinity,
          }))
        : null;
      states.set(instanceIndex, { remainingExposure: Infinity, failed: false, failedAt: null, repairing: false, repairRemaining: 0,
        exposurePaused: false, exposureMinutes: 0, resumeExposureAt: 0, standbyActive, switchoverRemaining: 0, modeStates, failedMode: null });
    }
    a.reliabilityStates = states;
  });
  const sampleReliability = instanceIndex => {
    const instance = plan.component_instances[instanceIndex];
    const model = plan.failure_models?.[instance.instance_template_id];
    if (model) {
      let hours;
      if (model.distribution === 'weibull') {
        hours = model.scale_hours * Math.pow(-Math.log(1 - rng.random()), 1 / model.shape);
      } else {
        // Versioned v3 contract: two uniforms, Box-Muller cosine branch, no cache.
        const radius = Math.sqrt(-2 * Math.log(1 - rng.random()));
        const normal = radius * Math.cos(2 * Math.PI * rng.random());
        hours = Math.exp(model.mu + model.sigma * normal);
      }
      if (!Number.isFinite(hours) || hours < 0 || !Number.isFinite(hours * 60)) throw new Error(`Failure distribution sample out of range for ${instance.instance_template_id}`);
      return hours * 60;
    }
    return instance.failure_rate_per_hour > 0 ? rng.expovariate(instance.failure_rate_per_hour) * 60 : Infinity;
  };
  const reliabilityDetails = instanceIndex => {
    const instance = plan.component_instances[instanceIndex], group = plan.component_groups[instance.group_index];
    return { component_id: group.group_id, group_id: group.group_id, component_type_id: group.component_type_id,
      instance_template_id: instance.instance_template_id, quantity_index: reliabilityLocalIndexes.get(instanceIndex), instance_index: instanceIndex };
  };
  function nextReliabilityFailure(ai) {
    const candidates = [];
    for (const [instanceIndex, state] of aircraft[ai].reliabilityStates) {
      if (!state.failed || state.repairing) continue;
      candidates.push([state.failedAt ?? Number.MAX_SAFE_INTEGER, plan.component_instances[instanceIndex].group_index, instanceIndex]);
    }
    candidates.sort((x, y) => x[0] - y[0] || x[1] - y[1] || x[2] - y[2]);
    return candidates.length ? candidates[0][2] : null;
  }
  function instanceHealthy(ai, instanceIndex, memo) {
    const key = `instance:${instanceIndex}`;
    if (memo.has(key)) return memo.get(key);
    const state = aircraft[ai].reliabilityStates.get(instanceIndex);
    let healthy = Boolean(state) && !state.failed && !state.repairing;
    if (healthy) {
      for (const groupIndex of reliabilityChildren.get(instanceIndex) ?? []) {
        if (!plan.component_groups[groupIndex].aircraft_indexes.includes(ai)) continue;
        if (!groupHealthy(ai, groupIndex, memo)) { healthy = false; break; }
      }
    }
    memo.set(key, healthy);
    return healthy;
  }
  function groupHealthy(ai, groupIndex, memo) {
    const key = `group:${groupIndex}`;
    if (memo.has(key)) return memo.get(key);
    const group = plan.component_groups[groupIndex], members = reliabilityGroupMembers[groupIndex];
    const isPassive = group.standby_mode === 'passive' && group.redundancy_kind === 'k_out_of_n';
    const healthy = group.redundancy_kind === 'series'
      ? members.every(instanceIndex => instanceHealthy(ai, instanceIndex, memo))
      : members.filter(instanceIndex => {
          if (!instanceHealthy(ai, instanceIndex, memo)) return false;
          if (!isPassive) return true;
          const st = aircraft[ai].reliabilityStates.get(instanceIndex);
          return Boolean(st?.standbyActive) && (st?.switchoverRemaining ?? 0) === 0;
        }).length >= (group.redundancy_k ?? 0);
    memo.set(key, healthy);
    return healthy;
  }
  function aircraftHealthy(ai) {
    if (!isFused) return true;
    const memo = new Map();
    return plan.component_groups.every(group => group.parent_group_index !== -1 || !group.aircraft_indexes.includes(ai)
      || groupHealthy(ai, group.index, memo));
  }
  function legacyReachesRoot(ai, failed) {
    let changed = true;
    while (changed) {
      changed = false;
      for (let i = plan.components.length - 1; i >= 0; i--) {
        const component = plan.components[i];
        if (failed.has(component.index) || !component.aircraft_indexes.includes(ai)) continue;
        const failedChildren = (legacyChildren.get(component.index) ?? []).filter(child => failed.has(child)).length;
        if (failedChildren >= component.failure_threshold && failedChildren) { failed.add(component.index); changed = true; }
      }
    }
    return plan.components.some(component => failed.has(component.index) && component.parent_index < 0 && component.aircraft_indexes.includes(ai));
  }
  const hasFailureProcess = instance => Boolean(plan.failure_models && Object.hasOwn(plan.failure_models, instance.instance_template_id)) || instance.failure_rate_per_hour > 0;
  const repairActivityFor = instanceIndex => {
    const instance = plan.component_instances[instanceIndex], group = plan.component_groups[instance.group_index];
    const activityIndex = instance.repair_activity_index >= 0 ? instance.repair_activity_index : group.repair_activity_index;
    if (activityIndex < 0) throw new Error(`no repair activity for reliability group ${group.group_id} instance ${instance.instance_template_id}`);
    return plan.activities[activityIndex];
  };
  const repairDurationFor = instanceIndex => {
    const instance = plan.component_instances[instanceIndex], group = plan.component_groups[instance.group_index];
    return Number.isInteger(instance.repair_duration_minutes) ? instance.repair_duration_minutes : group.repair_duration_minutes;
  };
  for (let ai = 0; ai < aircraft.length; ai++) {
    for (const instanceIndex of reliabilityInstancesByAircraft[ai]) {
      const instance = plan.component_instances[instanceIndex];
      if (!hasFailureProcess(instance)) continue;
      aircraft[ai].reliabilityStates.get(instanceIndex).remainingExposure = sampleReliability(instanceIndex);
    }
  }
  const emit = (kind, rule_id, entity, details = {}, source_path = null) => {
    const mappedMission = plan.missions.find(m => m.mission_id === (details.mission_id || entity));
    const mappedActivity = plan.activities.find(a => a.activity_id === details.activity_id);
    events.push({ sequence: events.length + 1, time: minute, phase, kind, rule_id, entity,
      source_path: source_path || mappedActivity?.source_path || mappedMission?.source_path || null, details });
  };
  const activityFor = (a, group, kind) => plan.activities.find(x => x.plan_group_id === group && x.phase === kind && matches(a, x.aircraft_model));
  function completeJob(job) {
    const a = aircraft[job.aircraft], activity = plan.activities[job.activity];
    job.state = 'completed';
    emit('operations_phase_completed', 'daily-v1.complete-operation', job.id, { tail_number: a.tail_number,
      mission_id: missionId(job.mission), activity_id: activity.activity_id, operations_phase: activity.phase });
    if (job.kind === 'preflight') {
      a.prepared.add(job.mission); a.current = job.mission; a.state = 'mission_ready';
      emit('preflight_completed', 'mission.preflight-complete', a.tail_number, { mission_id: missionId(job.mission) });
    } else if (job.kind === 'repair') {
      if (!isFused) {
        a.state = 'available';
        if (job.component != null) a.failureRemaining.set(job.component, sampleLegacyFailure(plan.components[job.component]));
        a.failedComponent = null; a.componentFailures.clear(); a.inFlightFailure = false;
        emit('repair_completed', 'maintenance.repair-complete', a.tail_number, {
          component_id: job.component == null ? null : plan.components[job.component].component_id });
      } else {
        const instanceIndex = job.reliabilityInstance;
        const state = a.reliabilityStates.get(instanceIndex);
        if (!state) throw new Error(`repair job ${job.id} targets unknown reliability instance ${instanceIndex}`);
        state.remainingExposure = sampleReliability(instanceIndex);
        if (state.modeStates && state.failedMode) {
          const m = state.modeStates.find(item => item.mode_id === state.failedMode.mode_id);
          if (m) m.remainingExposure = m.failure_rate_per_hour > 0 ? rng.expovariate(m.failure_rate_per_hour) * 60 : Infinity;
        }
        state.failed = false; state.failedAt = null; state.failedMode = null; state.repairing = false; state.repairRemaining = 0; state.exposurePaused = false;
        state.resumeExposureAt = minute + 1;
        const next = nextReliabilityFailure(job.aircraft);
        a.failedReliabilityInstance = next;
        a.inFlightFailure = next != null;
        if (next != null) {
          a.state = 'maintenance';
          createReliabilityRepairJob(job.aircraft, job.mission, next);
        } else {
          a.state = 'available';
        }
        emit('repair_completed', 'maintenance.repair-complete', a.tail_number, reliabilityDetails(instanceIndex));
      }
    } else if (job.kind === 'preventive') {
      const cycle = plan.preventive_cycles[job.preventiveCycle];
      const next = pmNextState[job.preventiveCycle];
      const flightHours = (cycle.flight_hours ?? cycle.interval_hours) || 0;
      const calendarDays = (cycle.calendar_days ?? cycle.interval_days) || 0;
      const landingCycles = (cycle.landing_cycles ?? cycle.takeoff_landings) || 0;
      if (flightHours > 0) next.flightMinutes = a.flightMinutes + flightHours * 60;
      if (calendarDays > 0) next.calendarMinutes = minute + calendarDays * 1440;
      if (landingCycles > 0) next.landings = a.totalLandings + landingCycles;
      a.state = 'available';
      emit('preventive_maintenance_completed', 'maintenance.preventive-complete', a.tail_number, { activity_id: activity.activity_id });
    } else {
      a.state = 'available'; a.postflightRequired = false; a.postflightDue = false;
      emit('postflight_completed', 'daily-v1.postflight-complete', a.tail_number);
    }
  }
  function createJob(ai, activity, kind, mi, reliabilityInstance = null, preventiveCycle = null, extra = {}) {
    const job = { id: `job-${String(jobs.length + 1).padStart(4, '0')}`, aircraft: ai, activity: activity.index, kind,
      mission: mi, reliabilityInstance, preventiveCycle, spareReservations: new Map(), state: 'waiting', step: 0, remaining: 0, started: null, ...extra };
    jobs.push(job);
    emit('operations_phase_created', 'daily-v1.create-operation', job.id, { tail_number: aircraft[ai].tail_number,
      mission_id: missionId(mi), activity_id: activity.activity_id, operations_phase: activity.phase });
    if (!activity.steps.length) { job.started = minute; completeJob(job); }
    return job;
  }
  function createReliabilityRepairJob(ai, mi, instanceIndex) {
    const state = aircraft[ai].reliabilityStates.get(instanceIndex);
    const instance = plan.component_instances[instanceIndex], group = plan.component_groups[instance.group_index];
    state.repairing = true; state.exposurePaused = true;
    const nffProb = Number(instance.no_fault_found_probability ?? group.no_fault_found_probability ?? 0);
    const nff = nffProb > 0 && rng.random() < nffProb;
    const nffTurnaround = Number(instance.no_fault_found_turnaround ?? group.no_fault_found_turnaround ?? 0);
    const scrapReplace = instance.repairable === false || group.repairable === false;
    if (nff) {
      emit('no_fault_found_detected', 'maintenance.nff-detected', aircraft[ai].tail_number, reliabilityDetails(instanceIndex));
    } else if (scrapReplace) {
      emit('component_scrapped', 'maintenance.unrepairable-scrap', aircraft[ai].tail_number, reliabilityDetails(instanceIndex));
    }
    createJob(ai, repairActivityFor(instanceIndex), 'repair', mi, instanceIndex, null, { nff, nffTurnaround, scrapReplace });
  }
  const ready = (a, mi) => a.prepared.has(mi) && aircraftHealthy(a.index) && ((a.state === 'mission_ready' && a.current === mi)
    || (a.state === 'available' && (a.current === null || a.current === mi)));
  const commissioned = mi => new Set([
    ...jobs.filter(j => j.kind === 'preflight' && j.mission === mi && ['waiting', 'running'].includes(j.state)).map(j => j.aircraft),
    ...aircraft.flatMap((a, ai) => ready(a, mi) && matches(a, plan.missions[mi].required_aircraft_type) ? [ai] : []),
  ]).size;
  const release = job => {
    const activity = plan.activities[job.activity], step = activity.steps[job.step], r = resources[activity.resource_node_index];
    r.personnel -= (job.usedPersonnel ?? step.personnel);
    r.equipment -= (job.usedEquipment ?? step.equipment);
  };
  function returnAircraft(ai, early) {
    const a = aircraft[ai], mi = a.current;
    a.totalLandings += 1;
    if (!isFused) {
      const failed = a.inFlightFailure || a.componentFailures.size;
      a.postflightRequired = true;
      if (failed) {
        a.state = 'maintenance';
        if (a.inFlightFailure) failedSorties++;
        const componentIndex = a.failedComponent ?? [...a.componentFailures.entries()].sort((x, y) => x[1] - y[1] || x[0] - y[0])[0][0];
        const component = plan.components[componentIndex];
        if (component.repair_activity_index < 0) throw new Error(`no repair activity for component ${component.component_id}`);
        createJob(ai, plan.activities[component.repair_activity_index], 'repair', mi, null, null, { component: componentIndex });
        if (mi != null && a.inFlightFailure) {
          const state = missions[mi];
          state.failed.add(ai);
          if (state.assigned.filter(index => !state.failed.has(index)).length < plan.missions[mi].min_required_aircraft) state.status = 'failed';
        }
        emit(early ? 'mission_failed_returned' : 'mission_returned_with_component_failure', 'failure.return-and-create-repair', a.tail_number,
          { mission_id: missionId(mi), component_id: component.component_id }, component.source_path);
      } else {
        a.state = 'available'; completed++;
      }
      a.current = null; a.returnTime = null;
      if (mi != null && missions[mi].status === 'launched' && aircraft.every(item => item.state !== 'flying' || item.current !== mi)) missions[mi].status = 'completed';
      if (!failed) emit('mission_returned', 'mission.return', a.tail_number, { mission_id: missionId(mi) });
      return;
    }
    const failedStates = [...a.reliabilityStates].filter(([, state]) => state.failed).map(([instanceIndex]) => instanceIndex);
    const failed = a.inFlightFailure || failedStates.length;
    a.postflightRequired = true;
    if (failed) {
      a.state = 'maintenance';
      if (a.inFlightFailure) failedSorties++;
      let instanceIndex = a.failedReliabilityInstance;
      const selected = instanceIndex == null ? undefined : a.reliabilityStates.get(instanceIndex);
      if (instanceIndex == null || !selected?.failed) instanceIndex = nextReliabilityFailure(ai);
      if (instanceIndex == null) throw new Error(`aircraft ${a.tail_number} has no failed reliability instance`);
      createReliabilityRepairJob(ai, mi, instanceIndex);
      if (mi != null && a.inFlightFailure) {
        const state = missions[mi];
        state.failed.add(ai);
        if (state.assigned.filter(index => !state.failed.has(index)).length < plan.missions[mi].min_required_aircraft) state.status = 'failed';
      }
      emit(early ? 'mission_failed_returned' : 'mission_returned_with_component_failure', 'failure.return-and-create-repair', a.tail_number,
        { ...reliabilityDetails(instanceIndex), mission_id: missionId(mi) });
    } else {
      a.state = 'available'; completed++;
    }
    a.current = null; a.returnTime = null;
    if (mi != null && missions[mi].status === 'launched' && aircraft.every(item => item.state !== 'flying' || item.current !== mi)) missions[mi].status = 'completed';
    if (!failed) emit('mission_returned', 'mission.normal-return', a.tail_number, { mission_id: missionId(mi) });
  }
  function postflight(cutoff = false) {
    const day = Math.floor(minute / 1440);
    aircraft.forEach((a, ai) => {
      if (a.operationsDay === null || !a.dailyTakeoffs) return;
      if ((day > a.operationsDay || cutoff) && (a.postflightRequired || a.state === 'flying')) a.postflightDue = true;
      if (!a.postflightRequired) return;
      const remaining = plan.missions.some((m, mi) => ['scheduled', 'delayed'].includes(missions[mi].status)
        && Math.floor(Math.max(minute, m.planned_start) / 1440) === a.operationsDay
        && minute <= m.planned_start + m.cancel_minutes && matches(a, m.required_aircraft_type)
        && (a.current === mi || commissioned(mi) < m.required_aircraft));
      if (!remaining) a.postflightDue = true;
      if (a.postflightDue && !['flying', 'maintenance', 'post_support'].includes(a.state)) {
        a.state = 'post_support'; createJob(ai, activityFor(a, a.group, 'postflight'), 'postflight', a.lastMission);
      }
    });
  }
  // Exposure clock of one physical instance. Legacy plans advance it only while
  // flying; the standby contract advances it whenever the device is not stopped
  // for repair (flight, standby and ground support all count). A device under
  // repair - including while its work order waits for resources - is paused.
  function exposureAdvances(a, state, instanceIndex) {
    if (state.failed || state.repairing || state.exposurePaused) return false;
    if (!state.standbyActive || state.switchoverRemaining > 0) return false;
    if (minute < state.resumeExposureAt) return false;
    const instance = plan.component_instances[instanceIndex];
    const clock = plan.failure_models?.[instance.instance_template_id]?.time_basis ?? plan.failure_clocks?.[instance.instance_template_id];
    if (clock === 'calendar_hour') return true;
    if (clock === 'flight_hour') return a.state === 'flying';
    return standbyExposure || a.state === 'flying';
  }
  function activatePassiveStandbyIfNeeded(ai, groupIndex) {
    const group = plan.component_groups[groupIndex];
    if (group.standby_mode !== 'passive' || group.redundancy_kind !== 'k_out_of_n') return;
    const members = reliabilityGroupMembers[groupIndex];
    const activeHealthy = members.filter(idx => {
      const st = aircraft[ai].reliabilityStates.get(idx);
      return st && !st.failed && !st.repairing && (st.standbyActive || st.switchoverRemaining > 0);
    }).length;
    if (activeHealthy >= (group.redundancy_k ?? 1)) return;
    const candidateIdx = members.find(idx => {
      const st = aircraft[ai].reliabilityStates.get(idx);
      return st && !st.failed && !st.repairing && !st.standbyActive && st.switchoverRemaining === 0;
    });
    if (candidateIdx == null) return;
    const candState = aircraft[ai].reliabilityStates.get(candidateIdx);
    const swMinutes = Number(group.switchover_minutes ?? 0);
    if (swMinutes <= 0) {
      candState.standbyActive = true;
      emit('standby_switchover_completed', 'reliability.standby-switchover', aircraft[ai].tail_number, reliabilityDetails(candidateIdx));
    } else {
      candState.switchoverRemaining = swMinutes;
    }
  }
  function reliabilityFailures() {
    aircraft.forEach((a, ai) => {
      for (const instanceIndex of reliabilityInstancesByAircraft[ai]) {
        const state = a.reliabilityStates.get(instanceIndex);
        if (state.switchoverRemaining > 0) {
          state.switchoverRemaining -= 1;
          if (state.switchoverRemaining <= 0) {
            state.switchoverRemaining = 0;
            state.standbyActive = true;
            emit('standby_switchover_completed', 'reliability.standby-switchover', a.tail_number, reliabilityDetails(instanceIndex));
          }
        }
        if (!exposureAdvances(a, state, instanceIndex)) continue;
        const instance = plan.component_instances[instanceIndex];
        let triggeredMode = null;
        if (state.modeStates) {
          state.exposureMinutes += 1;
          for (const m of state.modeStates) {
            if (!Number.isFinite(m.remainingExposure)) continue;
            m.remainingExposure -= 1;
            if (m.remainingExposure <= 0 && !triggeredMode) triggeredMode = m;
          }
          if (!triggeredMode) continue;
        } else {
          let remaining = state.remainingExposure;
          if (!Number.isFinite(remaining)) {
            if (!hasFailureProcess(instance)) continue;
            remaining = sampleReliability(instanceIndex);
          }
          remaining -= 1;
          state.remainingExposure = remaining;
          state.exposureMinutes += 1;
          if (remaining > 0) continue;
        }
        state.failed = true; state.failedAt = minute; state.failedMode = triggeredMode; lruFailures++;
        const failDetails = triggeredMode
          ? { ...reliabilityDetails(instanceIndex), mode_id: triggeredMode.mode_id, criticality_factor: triggeredMode.criticality_factor }
          : reliabilityDetails(instanceIndex);
        emit('component_failed', 'failure.flight-exposure-countdown', a.tail_number, failDetails, instance.source_path);
        activatePassiveStandbyIfNeeded(ai, instance.group_index);
        if (aircraftHealthy(ai)) continue;
        a.failedReliabilityInstance = instanceIndex;
        if (a.state === 'flying') {
          a.inFlightFailure = true; inFlightFailures++;
          emit('aircraft_failed', 'failure.tree-root-propagation', a.tail_number, reliabilityDetails(instanceIndex), instance.source_path);
          returnAircraft(ai, true);
          return;
        }
        // Ground failure: the aircraft is not available, but repair starts from
        // the failures phase as soon as it is idle instead of inventing a return.
        emit('aircraft_failed', 'failure.ground-unavailability', a.tail_number, reliabilityDetails(instanceIndex), instance.source_path);
        return;
      }
    });
  }
  // A failed device grounds the aircraft. Repair jobs are created only when the
  // aircraft is idle, so a running ground-support job is never corrupted.
  function startGroundRepairs() {
    for (let ai = 0; ai < aircraft.length; ai++) {
      const a = aircraft[ai];
      if (!['available', 'mission_ready'].includes(a.state)) continue;
      if (aircraftHealthy(ai)) continue;
      const next = nextReliabilityFailure(ai);
      if (next == null) continue;
      if (a.current != null) a.prepared.delete(a.current);
      a.state = 'maintenance';
      createReliabilityRepairJob(ai, a.current, next);
      emit('aircraft_grounded_for_repair', 'maintenance.ground-repair-start', a.tail_number, reliabilityDetails(next));
    }
  }
  const pmNextState = (plan.preventive_cycles || []).map(c => ({
    flightMinutes: ((c.flight_hours ?? c.interval_hours) || 0) * 60 - (c.initial_flight_hours || 0) * 60,
    calendarMinutes: ((c.calendar_days ?? c.interval_days) || 0) * 1440 - (c.initial_calendar_days || 0) * 1440,
    landings: ((c.landing_cycles ?? c.takeoff_landings) || 0) - ((c.initial_landing_cycles ?? c.initial_takeoff_landings) || 0),
  }));
  const handlers = {
    transport_arrivals() {
      for (const job of jobs) {
        if (job.state !== 'cancelled' || !job.spareReservations.size) continue;
        const nodeIndex = plan.activities[job.activity].resource_node_index;
        const inventory = resources[nodeIndex].inventory;
        const products = [];
        for (const [product_id, quantity] of job.spareReservations) {
          inventory.set(product_id, (inventory.get(product_id) ?? 0) + quantity);
          products.push({ product_id, quantity });
        }
        job.spareReservations.clear();
        emit('organization_spare_reservation_returned', 'inventory.return-cancelled-reservation', job.id, { products, node_index: nodeIndex });
      }
      for (let i = inTransitShipments.length - 1; i >= 0; i--) {
        const s = inTransitShipments[i];
        if (s.arrivalMinute <= minute) {
          const inv = resources[s.destination]?.inventory;
          const job = jobs.find(item => item.id === s.jobId);
          const reserved = job?.state === 'waiting' && job.step === s.step;
          if (reserved) {
            job.spareReservations.set(s.spareId, (job.spareReservations.get(s.spareId) ?? 0) + s.quantity);
            if (inv && !inv.has(s.spareId)) inv.set(s.spareId, 0);
          } else if (inv) inv.set(s.spareId, (inv.get(s.spareId) ?? 0) + s.quantity);
          emit('spare_shipment_arrived', 'logistics.shipment-arrived', s.spareId, { destination: s.destination, quantity: s.quantity, job_id: s.jobId, reserved });
          inTransitShipments.splice(i, 1);
        }
      }
    },
    preventive_generation() {
      (plan.preventive_cycles || []).forEach((cycle, ci) => {
        const a = aircraft[cycle.aircraft_index];
        if (!a || a.state !== 'available') return;
        const next = pmNextState[ci];
        const fhThreshold = (cycle.flight_hours ?? cycle.interval_hours) || 0;
        const dayThreshold = (cycle.calendar_days ?? cycle.interval_days) || 0;
        const toThreshold = (cycle.landing_cycles ?? cycle.takeoff_landings) || 0;
        const fhHit = fhThreshold > 0 && a.flightMinutes >= next.flightMinutes;
        const dayHit = dayThreshold > 0 && minute >= next.calendarMinutes;
        const toHit = toThreshold > 0 && a.totalLandings >= next.landings;
        if (!fhHit && !dayHit && !toHit) return;
        a.state = 'maintenance';
        createJob(cycle.aircraft_index, plan.activities[cycle.activity_index], 'preventive', null, null, ci);
        emit('preventive_maintenance_created', 'maintenance.preventive-trigger', a.tail_number, { cycle_id: cycle.cycle_id ?? cycle.index ?? ci });
      });
    },
    mission_returns() {
      aircraft.forEach((a, ai) => {
        if (a.state !== 'flying') return;
        a.flightMinutes += 1;
        const mi = a.current, m = mi != null ? plan.missions[mi] : null;
        if (m && Array.isArray(m.mission_phases) && m.mission_phases.length && missions[mi]?.actualStart != null) {
          const elapsed = minute - missions[mi].actualStart;
          let acc = 0;
          for (const ph of m.mission_phases) {
            const planned = Math.round(m.duration_minutes * (ph.ratio ?? 0));
            if (ph.limit_minutes > 0 && elapsed === acc + ph.limit_minutes + 1 && planned > ph.limit_minutes) {
              emit('mission_phase_overrun', 'mission.phase-limit-overrun', m.mission_id, { phase_name: ph.name, tail_number: a.tail_number });
            }
            acc += planned;
          }
        }
        if (a.returnTime > minute) return;
        returnAircraft(ai, false);
      });
    },
    job_progress_and_completions() {
      for (const job of jobs) {
        if (job.state !== 'running') continue;
        job.remaining -= 1;
        if (job.kind === 'repair') {
          const state = aircraft[job.aircraft].reliabilityStates.get(job.reliabilityInstance);
          if (state) state.repairRemaining = Math.max(0, job.remaining);
        }
        if (job.remaining > 0) continue;
        const step = plan.activities[job.activity].steps[job.step];
        release(job);
        emit('operations_step_completed', 'work.serial-step-complete', job.id, { step_index: step.index, activity_code: step.code });
        if (++job.step === plan.activities[job.activity].steps.length) completeJob(job);
        else job.state = 'waiting';
      }
    },
    failures() {
      plan.resource_nodes.forEach((spec, ni) => {
        const r = resources[ni];
        for (let i = r.equipmentDownTimers.length - 1; i >= 0; i--) {
          r.equipmentDownTimers[i] -= 1;
          if (r.equipmentDownTimers[i] <= 0) {
            r.equipmentDownTimers.splice(i, 1);
            r.downEquipment = Math.max(0, r.downEquipment - 1);
            emit('support_equipment_restored', 'resource.equipment-restored', spec.node_id, { node_index: ni });
          }
        }
        if (spec.equipment_mtbf_hours > 0 && r.downEquipment < spec.equipment_capacity) {
          const idleOrActive = spec.equipment_capacity - r.downEquipment;
          const p = (idleOrActive / (spec.equipment_mtbf_hours * 60));
          if (rng.random() < p) {
            r.downEquipment += 1;
            r.equipmentDownTimers.push(Math.max(1, Number(spec.equipment_mdt_minutes ?? 60)));
            emit('support_equipment_failed', 'resource.equipment-failed', spec.node_id, { node_index: ni });
          }
        }
      });
      if (!isFused) {
        aircraft.forEach((a, ai) => {
          if (a.state !== 'flying' || a.inFlightFailure) return;
          for (const componentIndex of legacyFailureComponents[ai]) {
            if (a.componentFailures.has(componentIndex)) continue;
            const component = plan.components[componentIndex];
            let remaining = a.failureRemaining.get(componentIndex);
            if (remaining == null) remaining = sampleLegacyFailure(component);
            remaining -= 1;
            a.failureRemaining.set(componentIndex, remaining);
            if (remaining > 0) continue;
            a.componentFailures.set(componentIndex, minute); lruFailures++;
            emit('component_failed', 'failure.flight-exposure-countdown', a.tail_number, { component_id: component.component_id }, component.source_path);
            if (!legacyReachesRoot(ai, new Set(a.componentFailures.keys()))) continue;
            a.failedComponent = componentIndex; a.inFlightFailure = true; inFlightFailures++;
            emit('aircraft_failed', 'failure.tree-root-propagation', a.tail_number, { component_id: component.component_id }, component.source_path);
            returnAircraft(ai, true);
            break;
          }
        });
      } else {
        reliabilityFailures();
        startGroundRepairs();
      }
    },
    operations_postflight_before_preparation: () => postflight(),
    operations_postflight_after_dispatch: () => postflight(),
    preflight_generation() {
      plan.missions.forEach((m, mi) => {
        if (!['scheduled', 'delayed'].includes(missions[mi].status) || minute < m.preparation_start || commissioned(mi) >= m.required_aircraft) return;
        let created = 0;
        const order = aircraft.map((_, index) => index);
        if (dispatchPolicy === 'round-robin') {
          order.sort((a, b) => (a - roundRobinCursor + aircraft.length) % aircraft.length - (b - roundRobinCursor + aircraft.length) % aircraft.length);
        } else if (dispatchPolicy === 'min-flight-hours') {
          order.sort((a, b) => (aircraft[a].flightMinutes + 60 * (aircraft[a].initial_flight_hours || 0)) - (aircraft[b].flightMinutes + 60 * (aircraft[b].initial_flight_hours || 0)) || a - b);
        }
        for (const ai of order) {
          if (commissioned(mi) >= m.required_aircraft) break;
          const a = aircraft[ai];
          if (a.state !== 'available' || a.postflightDue || a.prepared.size || !matchesMission(a, m)) continue;
          if (aircraftHealthy(ai) === false) continue;
          a.state = 'pre_support'; a.current = mi;
          const kind = a.operationsDay === Math.floor(Math.max(minute, m.planned_start) / 1440) && a.dailyTakeoffs ? 'relaunch' : 'preflight';
          createJob(ai, activityFor(a, m.operations_plan_group_id, kind), 'preflight', mi); created++;
        }
        if (created) emit('preflight_created', 'mission.commission-preflight', m.mission_id, { created });
      });
    },
    resource_dispatch() {
      const waiting = jobs.filter(j => j.state === 'waiting').sort((a, b) => plan.activities[a.activity].priority - plan.activities[b.activity].priority
        || (a.started ?? minute) - (b.started ?? minute) || a.id.localeCompare(b.id));
      for (const job of waiting) {
        const activity = plan.activities[job.activity], step = activity.steps[job.step];
        const spec = plan.resource_nodes[activity.resource_node_index], r = resources[activity.resource_node_index];
        const spareTotals = new Map();
        if (!job.nff) {
          for (const sp of Array.isArray(step.spares) ? step.spares : []) {
            const sid = sp.product_id || sp.spare_id || sp[0];
            const qty = Number(sp.quantity ?? sp[1] ?? 1);
            if (typeof sid !== 'string' || !sid || !Number.isSafeInteger(qty) || qty <= 0) {
              throw new Error('Spare demand requires a product ID and a positive integer quantity');
            }
            const total = (spareTotals.get(sid) ?? 0) + qty;
            if (!Number.isSafeInteger(total)) throw new Error('Spare demand quantity exceeds safe integer range');
            spareTotals.set(sid, total);
          }
          if (job.scrapReplace && job.step === activity.steps.length - 1 && job.reliabilityInstance != null) {
            const grp = plan.component_groups[plan.component_instances[job.reliabilityInstance].group_index];
            if (grp?.component_type_id && !spareTotals.has(grp.component_type_id)) spareTotals.set(grp.component_type_id, 1);
          }
        }
        const spares = [...spareTotals.entries()];
        let sparesOk = true;
        for (const sp of spares) {
          const sid = sp.product_id || sp.spare_id || sp[0];
          const qty = Number(sp.quantity ?? sp[1] ?? 1);
          const available = () => (r.inventory.get(sid) ?? 0) + (job.spareReservations.get(sid) ?? 0);
          if (available() < qty) {
            if (!inTransitShipments.some(s => s.jobId === job.id && s.step === job.step && s.spareId === sid)) {
              const routes = (plan.supply_routes || []).filter(rt => rt.destination_node_index === activity.resource_node_index && (!rt.product_id || rt.product_id === sid));
              for (const route of routes) {
                const srcInv = resources[route.source_node_index]?.inventory;
                const moved = Math.min(qty - available(), route.capacity ?? qty, srcInv?.get(sid) ?? 0);
                if (Number.isSafeInteger(moved) && moved > 0) {
                  srcInv.set(sid, srcInv.get(sid) - moved);
                  const arrivalMinute = minute + (route.transport_minutes ?? 60);
                  emit('organization_transport_dispatched', 'organization.dispatch-transport', job.id,
                    { product_id: sid, quantity: moved, source_node_index: route.source_node_index, destination_node_index: activity.resource_node_index, arrival_minute: arrivalMinute, route_id: route.route_id }, route.source_path);
                  if (arrivalMinute <= minute) {
                    job.spareReservations.set(sid, (job.spareReservations.get(sid) ?? 0) + moved);
                    if (!r.inventory.has(sid)) r.inventory.set(sid, 0);
                    emit('spare_shipment_arrived', 'logistics.shipment-arrived', sid, { destination: activity.resource_node_index, quantity: moved, job_id: job.id, reserved: true });
                  } else {
                    inTransitShipments.push({ spareId: sid, quantity: moved, destination: activity.resource_node_index, arrivalMinute, jobId: job.id, step: job.step });
                  }
                  break;
                }
              }
            }
            if (available() < qty) {
              sparesOk = false;
              break;
            }
          }
        }
        if (!sparesOk) continue;
        let pCap = spec.personnel_capacity;
        if (spec.shift_schedule && job.kind !== 'repair') {
          const modMin = minute % 1440;
          const start = spec.shift_schedule.active_start_minute ?? 0;
          const end = spec.shift_schedule.active_end_minute ?? 1440;
          const onShift = start <= end ? (modMin >= start && modMin < end) : (modMin >= start || modMin < end);
          if (!onShift) pCap = Math.min(pCap, Number(spec.shift_schedule.off_shift_capacity ?? 0));
        }
        const eCap = Math.max(0, spec.equipment_capacity - r.downEquipment);
        let reqP = step.personnel, reqE = step.equipment;
        if (r.personnel + reqP > pCap || r.equipment + reqE > eCap) {
          const alt = (Array.isArray(step.alternate_resources) ? step.alternate_resources : []).find(opt =>
            r.personnel + Number(opt.personnel ?? reqP) <= pCap && r.equipment + Number(opt.equipment ?? reqE) <= eCap
          );
          if (!alt) continue;
          reqP = Number(alt.personnel ?? reqP);
          reqE = Number(alt.equipment ?? reqE);
        }
        for (const sp of spares) {
          const sid = sp.product_id || sp.spare_id || sp[0];
          const qty = Number(sp.quantity ?? sp[1] ?? 1);
          const reserved = Math.min(job.spareReservations.get(sid) ?? 0, qty);
          if (reserved) {
            const remaining = job.spareReservations.get(sid) - reserved;
            if (remaining) job.spareReservations.set(sid, remaining);
            else job.spareReservations.delete(sid);
          }
          const shared = qty - reserved;
          if (shared) r.inventory.set(sid, (r.inventory.get(sid) ?? 0) - shared);
        }
        r.personnel += reqP; r.equipment += reqE;
        job.usedPersonnel = reqP; job.usedEquipment = reqE;
        job.state = 'running'; job.remaining = step.duration_minutes; job.started ??= minute;
        if (job.kind === 'repair' && job.step === activity.steps.length - 1) {
          if (!isFused) {
            if (job.component != null && plan.components[job.component].repair_duration_minutes > 0) {
              job.remaining = plan.components[job.component].repair_duration_minutes;
            }
          } else {
            const duration = job.nff && job.nffTurnaround > 0 ? job.nffTurnaround : repairDurationFor(job.reliabilityInstance);
            if (duration > 0) job.remaining = duration;
            const state = aircraft[job.aircraft].reliabilityStates.get(job.reliabilityInstance);
            if (state) state.repairRemaining = Math.max(0, job.remaining);
          }
        }
        emit('operations_step_started', 'work.serial-step-start', job.id, { step_index: step.index, activity_code: step.code });
      }
    },
    mission_dispatch() {
      plan.missions.forEach((m, mi) => {
        const state = missions[mi];
        if (!['scheduled', 'delayed'].includes(state.status) || minute < m.planned_start) return;
        const selected = [];
        for (let k = 0; k < m.required_aircraft; k++) {
          const ai = selectAircraft(m, mi, selected);
          if (ai >= 0) selected.push(ai);
          else break;
        }
        if (selected.length >= m.required_aircraft || (selected.length >= m.min_required_aircraft && minute - m.planned_start >= m.cancel_minutes)) {
          const day = Math.floor(minute / 1440);
          selected.forEach(ai => {
            const a = aircraft[ai];
            a.state = 'flying'; a.current = mi; a.prepared.delete(mi); a.returnTime = minute + m.duration_minutes;
            if (a.operationsDay !== day) { a.operationsDay = day; a.dailyTakeoffs = 0; }
            a.dailyTakeoffs++; a.group = m.operations_plan_group_id; a.lastMission = mi;
            launched++;
          });
          state.status = 'launched'; state.actualStart = minute; state.assigned = selected; state.delay = minute - m.planned_start;
          if (state.delay) delayed.add(mi);
          emit('mission_launched', 'mission.dispatch-ready-aircraft', m.mission_id, { aircraft: selected.map(ai => aircraft[ai].tail_number) });
        } else if (minute - m.planned_start >= m.cancel_minutes) {
          state.status = 'cancelled'; cancelled++;
          jobs.filter(j => j.kind === 'preflight' && j.mission === mi && ['waiting', 'running'].includes(j.state)).forEach(j => {
            if (j.state === 'running') release(j); j.state = 'cancelled';
          });
          aircraft.forEach(a => { if (a.current === mi && ['pre_support', 'mission_ready'].includes(a.state)) { a.state = 'available'; a.current = null; } a.prepared.delete(mi); });
          emit('mission_cancelled', 'mission.cancel-insufficient-ready-aircraft', m.mission_id);
        } else { state.status = 'delayed'; delayed.add(mi); }
      });
    },
    mission_success() {
      plan.missions.forEach((m, mi) => {
        const state = missions[mi];
        if (state.successEvaluated || (state.actualStart ?? m.planned_start) + Math.ceil(m.duration_minutes * m.success_point) > minute) return;
        state.successEvaluated = true;
        const members = state.assigned.filter(ai => !state.failed.has(ai)).length;
        state.succeeded = members >= m.min_required_aircraft;
        emit(state.succeeded ? 'mission_success_point_succeeded' : 'mission_success_point_failed', 'mission.evaluate-success-point', m.mission_id, { members });
      });
    },
    stop() { if (minute === plan.duration_minutes) { postflight(true); emit('simulation_stopped', 'stop.duration', 'simulation'); } },
  };
  for (minute = 1; minute <= plan.duration_minutes; minute++) {
    for (phase of plan.phases) handlers[phase]?.();
  }
  const executable = plan.missions.filter(m => m.planned_start <= plan.duration_minutes);
  const terminalAircraft = a => {
    const failureMinutes = {}, instances = [];
    for (const [instanceIndex, state] of a.reliabilityStates) {
      const instance = plan.component_instances[instanceIndex], group = plan.component_groups[instance.group_index];
      if (state.failedAt != null && (failureMinutes[group.group_id] == null || state.failedAt < failureMinutes[group.group_id])) failureMinutes[group.group_id] = state.failedAt;
      instances.push({ group_id: group.group_id, component_type_id: group.component_type_id, instance_template_id: instance.instance_template_id,
        instance_index: instanceIndex, quantity_index: reliabilityLocalIndexes.get(instanceIndex),
        parent_instance_index: instance.parent_instance_index >= 0 ? instance.parent_instance_index : null,
        remaining_exposure: Number.isFinite(state.remainingExposure) ? state.remainingExposure : null,
        failed: state.failed, failed_at: state.failedAt, repairing: state.repairing, repair_remaining: state.repairRemaining, exposure_paused: state.exposurePaused,
        exposure_minutes: state.exposureMinutes });
    }
    const failedInstance = a.failedReliabilityInstance == null ? null : plan.component_instances[a.failedReliabilityInstance];
    return { tail_number: a.tail_number, state: a.state, daily_takeoffs: a.dailyTakeoffs, completed_landing_cycles: a.totalLandings, postflight_required: a.postflightRequired,
      in_flight_failure: a.inFlightFailure,
      failed_component_id: failedInstance ? plan.component_groups[failedInstance.group_index].group_id : null,
      failed_reliability_instance_id: failedInstance?.instance_template_id ?? null,
      component_failure_minutes: failureMinutes, reliability_instances: instances };
  };
  return { runtimeVersion: RUNTIME_VERSION, planFingerprint: plan.fingerprint, seed, stopReason: 'duration',
    failureExposurePolicy: standbyExposure ? EXPOSURE_POLICY_STANDBY : 'flight-only',
    metrics: { planned_sorties: executable.reduce((n, m) => n + m.required_aircraft, 0), launched_sorties: launched,
      completed_sorties: completed, successful_mission_waves: missions.filter((s, i) => s.succeeded && plan.missions[i].planned_start <= plan.duration_minutes).length,
      cancelled_sorties: cancelled, delayed_sorties: delayed.size, elapsed_minutes: plan.duration_minutes,
      lru_failures: lruFailures, in_flight_failures: inFlightFailures, failed_sorties: failedSorties },
    events, terminalState: { aircraft: aircraft.map(terminalAircraft), resources: resources.map((r, i) => ({ node_id: plan.resource_nodes[i].node_id,
      personnel_in_use: r.personnel, equipment_in_use: r.equipment, inventory: Object.fromEntries(r.inventory) })) } };
}
