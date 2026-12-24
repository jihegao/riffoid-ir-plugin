---
name: riffoid-ir
description: Build and revise Business IR models, extend IR domain packs and their compiler/browser support, and run supported models in the user's browser. Use for IR simulation, existing aircraft IR models, or requests to develop missing domain capabilities.
---

The model is `model/business-ir.draft.json`. New projects default to code;
`/sim ir`, `/sim code`, `/sim show` persist/query the project default. An explicit
request overrides the default, and existing model files determine their type.
Changing the default never converts a model.

Read the fused reliability example
[`acceptance/fused-k2/business-ir.json`](../../acceptance/fused-k2/business-ir.json)
and [the supported fields](../../docs/model-fields.md). The current compiler is
`sim-engine-compiler 0.1.0`; the current browser runtime is fused-only.

## Business IR reliability schema

The current standard execution-plan path is the fused reliability Plan:

- Plan `reliability_policy = "instance-redundancy/v1"`
- Plan `components = []`
- Plan `component_groups` and `component_instances` contain the reliability data

When creating or editing `equipment_tree.components`, write the new schema.
Do not copy the old legacy component-only failure model.

Each reliability component/group supports:

```json
{
  "id": "radar-lru",
  "component_type_id": "radar-lru",
  "name": "Radar LRU",
  "aircraft_model": "F35",
  "parent_id": "",
  "quantity": 2,
  "redundancy": { "kind": "k_out_of_n", "k": 1, "n": 2 },
  "repair_profile": {
    "repair_activity_index": 3,
    "repair_duration_minutes": 10
  },
  "instances": [
    {
      "instance_id": "radar-a",
      "failure_rate_per_hour": 0.5
    },
    {
      "instance_id": "radar-b",
      "failure_rate_per_hour": 0.5
    }
  ]
}
```

Important rules:

- `component_type_id` is required for the fused reliability path.
- `quantity` is only the number of instances. It does not imply redundancy.
- If `instances` is present, `quantity` must equal the number of instances.
- If `instances` is omitted, the compiler creates `quantity` instances from the
  component-level rate and repair profile.
- Different component groups are in series by default.
- `redundancy.kind` can be `series` or `k_out_of_n`.
- For `series`, do not set `k`; `n` must equal `quantity`.
- For `k_out_of_n`, `k` must be between 1 and `n`, and `n` must equal `quantity`.
- `k_out_of_n` applies only to instances inside the same component group.
- Child groups use `parent_id` to identify their parent group.
- If the parent group has more than one instance, set `parent_instance_id` on
  the child component explicitly. Do not rely on array order.
- `repair_profile` can be set at component/group level and overridden in each
  `instances[]` entry.
- `repair_activity_index` is the 0-based position of a repair activity in
  `payload.sections.support_activities.collections.activities`.
- Do not write `failure_threshold`; the fused schema rejects it.
- Prefer `repair_profile` and explicit `failure_rate_per_hour`. The compiler
  still accepts an exponential `failure_distribution` in hourly units, but do
  not invent unsupported distributions or calendar-time semantics.

For a natural-language request such as "one aircraft, one mission, one
component with two identical instances and 1-of-2 redundancy", model it as one
component group with `quantity: 2`, two explicit instances, and
`redundancy: {"kind":"k_out_of_n","k":1,"n":2}`. Do not create two separate
components and do not use `failure_threshold`.

After editing, never trust the old fingerprint; call the real check tool.

## Workflow

For B1 scheduling fields, read the fused example and
[the supported fields](../../docs/model-fields.md). Copy and edit the JSON with
the host file tools. Show the current objects, tasks, resources, parameters,
rules and assumptions with file paths/Business IDs. Do not run when asked only
to generate or review. Do not treat the saved fingerprint as valid after editing.

Use these actual tools in order when execution is requested:

1. `project_ir_check({draftRef:"model/business-ir.draft.json"})` seals and validates.
2. `project_ir_compile({sealedRef})` compiles and inspects the saved sealed model.
3. `project_ir_run({browserArtifactRef})` creates a run for the connected browser.
4. `project_ir_result({runId})` reads its persisted state, metrics and events.

Use the returned references. `accepted`, `pending`, `running` are not success.
The user must open the IR Model panel or its local browser page; missing browser,
unsupported Plan and interrupted execution have explicit diagnostics. A normal
authorized workflow continues through readback without repeated confirmations.

Explain observations using the actual runId and event sequence/time/Business
source mapping. Separate inference from observed events. Browser results are
local/unverified, not a Verified Experiment.

Business edits (including the second mission's firstWaveTime) go into the draft,
followed by check and compile and a new run. `runOptions` permits only `seed`;
it cannot override business parameters. Compare two saved runIds. Old records
retain their models, Plans, runtime and inputs. To replay an old run, call
`project_ir_run({sourceRunId})`; do not recompile the current draft for a replay.

The installed browser runtime executes fused instance-redundancy Plans:
daily support through 7 days, flight-exposure exponential failure, series and
`k_out_of_n` groups, and per-instance repair. It does not assign sorties to
specific tails, and it does not execute calendar-time failures, non-exponential
distributions, multi-aircraft waves, preventive maintenance, spares, transport,
event-time-v2, or natural completion. Unsupported semantics must be diagnosed
before execution, never silently discarded. The independent expected fixture is
test evidence only; never use it to supply simulation output.

When the user asks to extend the IR pack or add unsupported behavior (for
example MTBF/MTTR or multi-day missions), continue with domain-pack development
using the host's read/edit/bash tools, including in IR mode. Read
[the development guide](../../docs/domain-development.md). Inspect the actual
model, compiler and runtime; implement the missing layers, validate them and
return to the requested model. The initial B1 acceptance scope is not a ban on
later user-requested work. A request phrased as a question, such as "can the IR
pack be extended?", should lead to inspection and useful progress, not a blanket
refusal or a switch to unrelated code simulation.

Ask for missing business parameters that affect results, such as MTBF/MTTR
values, units and failure-clock assumptions, while progressing independent
development. A proposal-only request stays a proposal. If the host actually
denies source access or cannot load an updated package, identify that concrete
limit and prepare the patch or handoff within the accessible workspace. Adding
unconsumed JSON fields or disabling a capability check does not implement a
feature.
