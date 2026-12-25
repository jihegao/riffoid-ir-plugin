# Business IR v2 业务需求合同

本合同依据 `simlox-field-catalog.json` 描述 45 张表的记录粒度、字段及关系，将 225 个字段一一映射为 `objects` 中 45 种正式业务对象集合的命名字段。完整映射为 [business-ir-v2-field-mapping.json](business-ir-v2-field-mapping.json)，字段类型合同为 [aircraft-business-ir-v2.schema.json](aircraft-business-ir-v2.schema.json)。映射文档是字段与关系依据，不是 Word 中具体数据的标准答案；合同覆盖不代表每个实例都有值。

每条记录的 `record_id` 是生成器内部定位符，`source_label` 是抽取时的对象名称，均不冒充来源中的正式编号。`fields` 保存已按目录口径统一单位后的正式字段值，`units` 保存对应的统一单位（原始数值与原始单位保留在 `word-facts.json` 与投影台账中）：
- 目录声明为 `小时` 的 20 个时长/时刻字段统一换算为 `小时`（分钟 `÷60`、秒 `÷3600`、天 `×24`；带 `飞行`/`日历` 前缀时保留前缀如 `飞行小时`/`日历小时`，不混换计时基准）；
- 目录声明为 `每百万 OPID` 的 6 个故障率/频率字段统一换算为 `每百万飞行小时`/`每百万日历小时`（`每飞行小时`/`每日历小时` 自动 `×1,000,000`，保留原计时基准）；
- `SystemDeployment.UTIL`（`1/Hour`）统一换算为 `1/小时`；
- 依赖 `OPID` 或分布类型的字段（如 `MaterielPM.PMINT`、`PrelifeData.AGE`、`TimeDistributions.PARAM1/2/3`）保留其规范化后的原单位，不擅自改写计时基准；
- 若固定单位字段的来源单位无法无损换算（如 `小时` 字段给出 `个月`/`年`），不写入 `fields`，直接转入 `review` 等待用户确认。

`references` 保存根据来源值精确相等找到的候选关联；`matched_by_value` 仅表示值匹配，不证明两个名称确为同一对象，多个匹配标为 `ambiguous`，没有匹配标为 `unresolved`。表内记录粒度取自目录，不自动合并同名记录。`supplementary_requirements` 仅保存未属于 225 个字段的独立需求，不用于存放这 225 个字段。逐条来源、原值与单位换算记录放在台账，未确认值和冲突保留在 `review`。

字段未出现、适用性不明、数值证据不足或出现冲突时，不造默认值；引文和人工确认必须通过来源校验。Schema 用于检查结构及类型，不表示字段语义、对象关系或完整性已经核实。分布的各参数及跨表关系仍须结合来源与人工判断。旧编译器只接受 v1，本合同不能直接编译运行；如需 v1 必须显式生成单独的 legacy 投影并报告信息损失。
