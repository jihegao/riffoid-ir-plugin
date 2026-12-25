---
name: riffoid-ir-extract
description: Extract aircraft support requirements from multiple Word documents, natural language, or SIMLOX inputs; prepare a source-linked field review page and Business IR draft, and validate or run when requested.
---

# Riffoid IR 建模抽取与仿真执行 Skill

The model is `model/business-ir.draft.json`. New projects default to code;
`/sim ir`, `/sim code`, `/sim show` persist/query the project default. An explicit
request overrides the default, and existing model files determine their type.
Changing the default never converts a model.

When the user provides multiple Word documents and asks for a consolidated
requirements page, follow [the multi-Word review workflow](references/multiword-review.md).
Read all provided documents as evidence, extract facts across all SIMLOX fields,
show sources/conflicts/missing values in a local HTML review page, and open it
when the host permits. This review is not a Business IR and is not a simulation.
The page defaults to a navigable object tree: aircraft and equipment, bases,
missions, and unconfirmed ownership. Show installed components beneath their
documented parent and inventory under its documented station; do not conflate
installed and stocked quantities. Only connect uniquely identified objects
where the source supports the relationship. Keep unresolved/conflicting links
in the unconfirmed folder, and retain the full per-object field review, original
evidence and Business IR projection status. Do not invent a relationship solely
to fill the tree. The tree is a navigation view, not evidence of completeness.
Independently inventory the objects in each table, and check each identified
object against every field of its own table. A missing fact is not proof that
the document lacks it. Flag unidentified tables and do not claim object
completeness from field-type coverage alone; see the multi-Word workflow.
Actively ask the user to clarify missing simulation inputs, ambiguous references,
or conflicting meanings after checking all documents. Group questions by the
underlying object or issue, not by every affected field; retain traceable user
answers as distinct evidence and regenerate the review. Never infer missing
distribution types or parameters. In particular, always present explicit options
for the user to inspect and confirm when encountering:
1. **Derived PM tolerance ratios (`MaterielPM.ATIM/DTIM`)**: when the source gives
   only `interval ± tolerance` or unilateral tolerance and candidate ratios are
   computed by `tolerance / base`, present clear options to confirm adopting the
   formula (for unilateral tolerance, never assume the missing side).
2. **Multiple candidate installation parents (`ItemStructure.MID`)**: when prose
   and tables (or different documents) assign the same item to different parent
   levels (e.g., both a subsystem and the whole aircraft), list all candidate
   hierarchies and source locations and give the user explicit options (e.g.,
   3-tier via subsystem, 2-tier directly under aircraft, or keep pending).
3. **References to undeclared parent systems/objects**: when an `ItemStructure.MID`
   (or other foreign key) references a subsystem/object that has no definition row
   (ID, description, failure rate, etc.) in `System` or its definition table,
   never fabricate the definition or ignore the unresolved link; list the missing
   declarations and ask the user via options whether to supplement the definition,
   re-parent to an existing system, or keep unconfirmed.
See the workflow for details.
Before treating different statements as conflicting or mapping them to one
field, compare the documented object, business meaning, scope, lifecycle stage,
time basis and units across all sources. Preserve genuinely distinct concepts
separately. When equivalence or a relationship is unclear, summarize both
source statements and their locations in the review, label the unresolved
meaning, and do not pick, merge or project an unconfirmed candidate as a fact.
Only ask for confirmation when the ambiguity matters; do not block the rest of
the review. See the comparison procedure in the multi-Word workflow.
Use `simlox-word-facts/v2` for new multi-document reviews; its tentative
identity links are not formal identifiers or confirmed business facts. Keep
v1 inputs compatible. The page is read-only; the agent records user answers
with provenance in the facts and regenerates it.

Read [the supported fields](../../docs/model-fields.md) and inspect the
installed `sim-engine-compiler` schema and runtime capabilities before claiming
downstream execution support.

For natural-language requirements, SIMLOX tables, or canonical inputs, read
[the detailed extraction and traceability guide](references/extraction-guide.md)
before mapping. Treat that guide as extraction instructions, not evidence that
the installed compiler or browser supports every extracted semantic. When the
guide, examples, and model-fields documentation disagree, inspect the installed
schema/compiler and run the actual checks; preserve unsupported data separately.
For SIMLOX native tables, also read [the complete field rules](references/simlox-field-rules.md).
For native JSON shaped as `model.tables[].columns` and `instances[].rows`, first
run `python <this-skill>/scripts/extract_simlox.py INPUT --output REPORT` to
preserve all rows, values, unknown columns, units and source locations. The report
is a source-linked extraction intermediate, not Business IR. Interpret it using
the field rules and guide; explicitly report missing or unsupported semantics.
For a native JSON Business IR draft and per-field projection ledger, run
`python <this-skill>/scripts/simlox_to_business.py INPUT --business DRAFT --ledger LEDGER`.
For a multi-Word `word-facts.json` Business IR draft and readiness ledger, run
`python <this-skill>/scripts/word_facts_to_business.py --facts model/word-facts.json --inventory model/word-sources.json --business model/business-ir.draft.json --ledger model/business-projection-ledger.json`.
This defaults to the complete `aircraft-business-ir/v2` requirements contract:
[field mapping](references/business-ir-v2-field-mapping.json),
[JSON Schema](references/aircraft-business-ir-v2.schema.json), and
[contract and limitations](references/business-ir-v2.md). All 225 mapped fields
are formal fields of their 45 object collections; `word-facts.json` and the
projection ledger preserve original source values and units, while Business IR
v2 deterministically unifies fixed-unit fields to their catalog canonical units
(durations/times to `小时`, failure rates/frequencies to `每百万飞行小时`/`每百万日历小时`
without mixing clock bases, and utilization rate to `1/小时`). Values whose
units cannot be losslessly converted (e.g., `月`/`年` on an `小时` field) remain
in `review` for user confirmation rather than being guessed. Keep missing,
conflicting or unconfirmed values in review rather than inventing data. The v2
contract is not accepted by the existing v1 compiler.
Only on explicit request for the legacy execution projection, use `--contract
legacy-v1` and a separate output file; `[--duration-minutes N]` applies only to v1.
Read [the projection rules and limits](references/business-projection.md), review
the draft and every source-only/ambiguous item, and complete the mapping where
supported by actual evidence. This is a partial draft, not a sealed or verified
model; never present a successful script exit as full coverage or run success.
For user requests to see which extracted values reach Business IR, pass the
matching `--ledger model/business-projection-ledger.json` to the requirements
page generator. Distinguish formal mapped Business IR fields from unconfirmed
or conflicting review items, and do not claim v2 fields execute on the legacy v1
compiler. Preserve conflicts and user-selected sources in `field_selections`,
and candidate ratios as unconfirmed.

---

## 1. 文档抽取与语义映射（Document / SIMLOX → Business IR）

当用户输入需求文档、表格或 SIMLOX 2017 数据时，先按完整 v2 字段合同抽取并保留证据；以下 4 个业务域和 `/payload/sections/...` 仅描述旧版 `aircraft-business-ir/v1` 的执行投影，并非完整字段合同。

### 1.1 任务剖面（Missions & Calendar）
- **目标路径**：
  - 基础任务：`mission_profile/collections/basic_missions/*/definition`
  - 组合任务：`mission_profile/collections/composite_tasks/*/definition`
  - 任务日历：`mission_profile/collections/mission_calendar/*/definition`
  - 仿真时长：`time/properties/duration_minutes`、`mission_profile/properties/duration_minutes`
- **SIMLOX / 通用字段映射**：
  - `MissionType.MTID / DESCR` → `basic_missions[].id / missionId / name`
  - `MissionType.DURN / NOPER`（小时）→ `taskDurationMinutes / advanceNoticeMinutes`（**× 60 换算为分钟**）
  - `MissionType.NOS / MNOS` + `MissionSystem.SID` → `equipmentType / equipmentQuantity / minRequiredSorties`
  - `OperationProfile` + `Operations` → `composite_tasks[].taskItems[]`（`basicMissionId`、`firstWaveTime`、`dailyRepeatCount`、`intervalHours`）与 `mission_calendar[].day_index`；不要假定日历长度限制，依据当前编译器及实际检查结果判断。
- **注意**：若文档包含随机任务时长分布（`DURND`）、剖面嵌套、任务阶段（`TFOUT` / `TFRET` / `mission_phases[]`）或派机策略（`dispatch_policy`: `round-robin` / `min-flight-hours`），应尽量抽取到对应可选字段并在诊断中说明运行时支持状态。

### 1.2 装备与装用树（Aircraft & Equipment Tree）
- **目标路径**：
  - 装备实例：`aircraft/collections/assets/*/definition`（以 `tail_number` 为实例键）
  - 装用节点：`equipment_tree/collections/components/*/definition`
- **SIMLOX / 通用字段映射**：
  - `System.SID` + `SystemDeployment.QTYPS` → 展开为 `assets[]`（`tail_number`、`aircraft_type`、`model`、`airport_id`、`initial_state`）
  - `Item.IID / DESCR / TYPE` + `ItemStructure / SystemStructure` → 展开为 `components[]`（`id`、`parent_id`、`quantity`、`product_id`、`product_name`、`product_type`、`aircraft_model`）
  - `Item.FRT / OPID`（每百万 OPID 故障率）→ **必须先核对计时基准**；fused 浏览器 Plan 支持显式指数、Weibull（正 shape 和小时 scale）和 lognormal（对数小时的 mu、非负 sigma）故障分布，以及实例级 `flight_hour` / `calendar_hour`。Weibull/lognormal 必须提供 `timeUnit: hour`、`timeBasis` 和明确参数。日历时钟在正常运行、待命和地面保障时推进，故障及维修期间暂停，修复后重新抽样。混合分布与其他分布仍需诊断，不得以等效指数率宣称保留原分布。此能力尚未通过 SIMLOX 等价验证。
  - 高阶可靠性可选字段：多故障模式（`FailureMode` / `failure_modes[]`）、冷备主被动（`ACPA` / `standby_mode`）、切换时间（`TSWOV` / `switchover_minutes`）、无故障发现（`NFFF` / `no_fault_found_probability`）。

### 1.3 保障系统与网络（Support Network）
- **目标路径**：`support_network/collections/nodes/*/definition`
- **SIMLOX / 通用字段映射**：
  - `Station.STID / DESCR` → `nodes[].id / name`
  - `ResourceAllocation.RQTY`（按人员/设备类型汇总）→ `nodes[].personnel_capacity / equipment_capacity`
  - `StockAllocation` → `nodes[].inventory`（`product_id`、`quantity` / `ISTOH`、`STSIZ`、`ROSIZ`）
  - `StationStructure` → `organization_graph.parent_edges[]` 与 `transport_policies[]`（`TFRMS` / `TTOMS`）
  - `ResourceStationData` / `TaskResource` → 班次（`SHIFT` / `shift_schedule`）、设备自身 `MTBF/MDT`、替代资源（`ARID` / `alternate_resources`）

### 1.4 保障活动与作业（Support Activities & Jobs）
- **目标路径**：`support_activities/collections/activities/*/definition`（及嵌套 `jobs[]`）
- **SIMLOX / 通用字段映射**：
  - `MissionPreparation / MissionTurnround / SystemRepair / ItemRepair / CMLocation` → `activities[]`（`id`、`name`、`activity_type`、`operations_phase`、`equipment_id`、`resource_id`、`duration_minutes`）
  - `MaterielPM.ATIM / DTIM`：若原文以“间隔±容差”表述（如 `每（100±10）飞行小时`、`每1年±1个月`），可按 `容差 / 基准` 提出候选比例并标为待确认（等待用户确认换算口径）；单侧容差（如 `每（100+10）发动机工作小时`）仅允许推导明确给出的一侧，严禁假设另一侧。
  - `Tasks` + `TaskBreakDown`（`SEQ`、`DURN` 小时）→ `jobs[]`（`activityCode`、`workName`、`durationMinutes` 换算为分钟、`predecessors[]`）
  - `TaskResource / SubTaskResource` → `jobs[].personnel[] / equipment[] / spare[]`

---

## 2. Business IR 可靠性 Schema 与硬性约束

The current standard execution-plan path is the fused reliability Plan:

- Plan `reliability_policy` depends on the selected compiler/runtime and model
  (for example v1, v2-calendar or v3-distributions); verify the actual plan.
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
- Use `repair_profile` and an explicit rate or distribution matching the source.
  Preserve distribution and clock; do not replace either with an equivalent rate
  without explicit authorization. Verify support in the installed toolchain.

For a natural-language request such as "one aircraft, one mission, one
component with two identical instances and 1-of-2 redundancy", model it as one
component group with `quantity: 2`, two explicit instances, and
`redundancy: {"kind":"k_out_of_n","k":1,"n":2}`. Do not create two separate
components and do not use `failure_threshold`.

---

## 3. 抽取校验与执行工作流（Workflow）

1. **缺失参数与边界诊断**：
   - 逐项按参考指南建立来源、转换、目标路径和支持状态记录；不支持、待确认或无法无损表达的内容保存在单独的抽取记录中，不得静默删除或伪造 Business IR 字段。
   - 抽取过程中若缺少影响仿真的关键参数（如 MTBF/MTTR 数值、单位、故障计时基准），**必须向用户追问**，严禁自行编造。
   - 浏览器支持受限的多机波次、PM 周期、备件库存、按路线容量分批运输及实例级指数／Weibull／lognormal 故障；必须逐项验证其约束和实际语义。其他与混合分布、完整库存策略、event-time-v2、自然结束等仍不支持，执行前必须明确诊断并告知，不可静默丢弃。
2. **生成/更新草稿**：
   - 将抽取结果写入 `model/business-ir.draft.json`，并向用户展示当前抽取的对象、任务、资源、参数、规则与假设（含文件路径与 Business ID）。
   - v2 不可直接送入现有 v1 check/compile；只有显式生成并核对 legacy-v1 投影后才可使用旧工具。After editing a v1 draft, never trust the old fingerprint; call the real check tool.
   - Do not run when asked only to generate or review.
3. **编译与执行（当用户要求运行时）**：
   Use these actual tools in order:
   1. `project_ir_check({draftRef:"model/business-ir.draft.json"})` seals and validates.
   2. `project_ir_compile({sealedRef})` compiles and inspects the saved sealed model.
   3. `project_ir_run({browserArtifactRef})` creates a run for the connected browser.
   4. `project_ir_result({runId})` reads its persisted state, metrics and events.

   - `accepted`, `pending`, `running` are not success.
   - Explain observations using the actual `runId` and event sequence/time/Business source mapping. Separate inference from observed events. Browser results are local/unverified, not a Verified Experiment.
   - `runOptions` permits only `seed`; business edits go into the draft followed by check/compile/run. To replay an old run, call `project_ir_run({sourceRunId})`.

---

## 4. 能力扩展（Domain-Pack Development）

When the user asks to extend the IR pack or add unsupported behavior (for example MTBF/MTTR or multi-day missions), continue with domain-pack development using the host's read/edit/bash tools, including in IR mode. Read [the development guide](../../docs/domain-development.md). Inspect the actual model, compiler and runtime; implement the missing layers, validate them and return to the requested model.
