# Aircraft modelling fields

The editable envelope uses `aircraft-business-ir/v1` and
`payload.semantic_profile = legacy-minute-v1`. The compiler owns the
fingerprint. Edit the payload, then call check; stale fingerprints are
explicitly resealed.

The current standard Plan is the fused reliability Plan:

- `plan_version = aircraft-support-plan/v1alpha2`
- `reliability_policy = instance-redundancy/v1`
- `components = []`
- reliability lives in `component_groups` and `component_instances`

A complete simple fused example is
[`acceptance/fused-k2/business-ir.json`](../acceptance/fused-k2/business-ir.json).

## Scheduling and support fields

| Meaning | JSON path under `/payload/sections` | Business ID |
| --- | --- | --- |
| Aircraft and initial state | `aircraft/collections/assets/*/definition` | tail number |
| Mission duration, notice, success point | `mission_profile/collections/basic_missions/*/definition` | basic-sortie |
| Departure times | `mission_profile/collections/composite_tasks/0/definition/taskItems/*/firstWaveTime` | task item |
| Support durations and resource requirements | `support_activities/collections/activities/*/definition/jobs/*` | activity |
| Explicit per-step resource counts | `support_activities/collections/activities/*/definition/jobs/*/requiredPersonnel` and `requiredDevices` | activity step |
| Personnel/equipment capacity | `support_network/collections/nodes/*/definition` | node |
| Horizon | `time/properties/duration_minutes`, `mission_profile/properties/duration_minutes`, `stop_policy/properties/conditions` | simulation |
| Calendar days | `mission_profile/collections/mission_calendar/*/definition/day_index` | day 1–7 |
| Same-day repeats | `mission_profile/collections/composite_tasks/0/definition/taskItems/*/dailyRepeatCount` and `intervalHours` | task item |
| Seed | `$root/properties/seed` | simulation |

`jobs[].personnel` and `jobs[].equipment` list the resources a step holds, and
`jobs[].predecessors` makes the step order explicit. When a step needs none of
one kind, set the count instead of relying on an empty list:
`requiredPersonnel` or `requiredDevices` on the step (or on the activity as a
default for its steps) is authoritative, and `0` reserves nothing. An absent
count keeps the legacy behavior where an empty list still reserves one unit, so
omit the count only when that default is intended.

## Fused reliability fields

Reliability is defined under
`equipment_tree/collections/components/*/definition`.

| Meaning | JSON path | Notes |
| --- | --- | --- |
| Component group identity | `id` | Plan `group_id` |
| Component type | `component_type_id` | Required for fused reliability |
| Parent group | `parent_id` | Empty/omitted for a root group |
| Parent instance mapping | `parent_instance_id` | Required when the parent group has multiple instances |
| Instance count | `quantity` | Number of instances, not redundancy |
| Explicit instances | `instances` | Optional; when present, count must equal `quantity` |
| Instance identity | `instances[].instance_id` | Plan `instance_template_id` |
| Instance failure rate | `instances[].failure_rate_per_hour` or exponential `failure_distribution` | Hourly units |
| Group redundancy | `redundancy` | `{"kind":"series"|"k_out_of_n","k":K,"n":N}` |
| Group repair defaults | `repair_profile` | Activity index and duration |
| Instance repair override | `instances[].repair_profile` | Takes priority over group repair defaults |
| Repair activity | `repair_profile.repair_activity_index` | 0-based position in `support_activities.activities` |
| Repair duration | `repair_profile.repair_duration_minutes` | Fixed integer minutes |

Rules:

- Different component groups are in series by default.
- A `series` group requires every instance to be healthy. Do not set `k`;
  `n` must equal `quantity`.
- A `k_out_of_n` group is healthy when at least `k` of its `n` instances are
  healthy. `1 <= k <= n`, and `n` must equal `quantity`.
- `k_out_of_n` only applies inside one component group. It does not combine
  instances from different groups.
- `quantity` only expands instances. It does not create redundancy.
- If `instances` is omitted, the compiler generates `quantity` instances using
  the component-level rate and repair profile.
- Child groups use `parent_id`. When the parent group has more than one
  instance, `parent_instance_id` must identify the concrete parent instance;
  do not rely on array order.
- Do not use `failure_threshold`. The fused schema rejects it.
- Prefer explicit `failure_rate_per_hour` and `repair_profile`. Exponential
  `failure_distribution` is supported in hourly units; unsupported
  distributions and calendar-time failure clocks are not.

Example of one component with two instances and 1-out-of-2 redundancy:

```json
{
  "id": "radar-lru",
  "component_type_id": "radar-lru",
  "name": "Radar LRU",
  "aircraft_model": "F35",
  "quantity": 2,
  "redundancy": { "kind": "k_out_of_n", "k": 1, "n": 2 },
  "repair_profile": {
    "repair_activity_index": 3,
    "repair_duration_minutes": 10
  },
  "instances": [
    { "instance_id": "radar-a", "failure_rate_per_hour": 0.5 },
    { "instance_id": "radar-b", "failure_rate_per_hour": 0.5 }
  ]
}
```

## Browser Runtime scope

The browser runtime executes fused Plans for daily operations through 7 days
(10080 minutes), serial support, personnel/equipment reservations, mission
notice/dispatch/cancellation/success/return, cross-day postflight,
flight-exposure exponential failure, `series`/`k_out_of_n` health, and
per-instance fixed-duration repair.

The failure clock advances only while the aircraft is flying. There is no
per-tail assignment field: a repeated task is a fleet wave, not a guaranteed
sortie for each aircraft. Calendar-time failures, non-exponential
distributions, preventive maintenance, spares, transport, multi-aircraft waves,
`event-time-v2`, and natural completion remain unsupported.

These are current execution capabilities, not a restriction on domain-pack
development. For requested capabilities beyond this subset, use the host's
development tools and follow [domain development](domain-development.md), then
return to the model after implementing and validating the missing semantics.
