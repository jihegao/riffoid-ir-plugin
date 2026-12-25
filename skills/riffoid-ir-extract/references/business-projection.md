# SIMLOX 原生 JSON 到 Business IR 草稿

多 Word 事实默认使用 [Business IR v2 完整合同](business-ir-v2.md)，以下 `simlox_to_business.py` 说明仅适用于旧版 v1 投影，不代表 225 字段完整支持。

执行 `python <skill>/scripts/simlox_to_business.py INPUT --business DRAFT --ledger LEDGER`。输入为 `model.tables[].columns`、`instances[].rows`，输出两份独立文件。草稿使用 `aircraft-business-ir/v1` 的分区及实体封装，按当前草稿内容计算摘要和 fingerprint；不声称已通过校验。`source.canonical_sha256` 是已投影的 canonical 草稿摘要，不是原始 SIMLOX 文件摘要。台账逐个保留全部来源字段、空值、原值、JSON 来源坐标、目标指针、状态及原因；`source_only` 需要阅读后按证据继续建模或报告缺口。空值不是 0；不属于 HTML 核心清单的表/列也保留。审查实际内容，不要将“目标指针存在”当作语义等价证明。

## 自动投影范围

1. 单条 Control.SIMPE（小时）→ time 和 mission_profile 的 duration_minutes（乘60）。缺失、多条或非数值时保留源值。
2. 唯一 MissionType.MTID → 基础任务 ID；DESCR、DURN、NOPER、NOS、MSUCPT 分别投影名称、分钟工期、分钟预告、标准数量和成功点。仅有一条 MissionSystem 时，SID 投影 equipmentType；多机型及 PRI 不压成单值。MNOS 的最低装备数不自动等同最低架次。分布、阶段及未覆盖属性保留台账。
3. 每个 PRID 只有一条 OperationProfile、SPRID 明确指向任务、ITYPE=SCHEDULED、IQTY=1、IPER 为零或空、IQTYD 为空、STIM 为可精确表示的非负整数分钟时，将其投影成单次 taskItems 与按 24 小时划分的 day_index（从1开始）。其他重复、随机、再生或嵌套触发均保留台账；Operations 的单位、组与站点约束没有被此投影表达，需复核。
4. Station 的唯一 STID/DESCR → nodes 的 id/name；对于每个站点和物料只有唯一一条 StockAllocation 且 ISTOH 为非负数时，投影 in-hand inventory。重复配置点不会擅自相加，STSIZ/ROSIZ 等仍需另行处理。
5. SystemDeployment 的 SID/QTYPS 在数量是可接受非负整数时展开 assets，并通过唯一 Unit.STID 或直接站点关联 airport_id。ID 明确记录为合成，未推定初始状态；数量、单位、机型和来源均可追溯。不自动把累计寿命当成上次 PM 以来的使用量。
6. 对父项是唯一 System、子项是唯一 Item、数量为正整数且同一父子关系唯一的 ItemStructure，投影一个组件组的 id、产品、机型及数量。只有 Item.FRT 明确以每百万飞行小时为基准、且没有该物项的独立故障率记录或故障模式时，才除以百万投影为小时故障率。其他时钟、多故障模式、层级、位置和重复安装关系不擅自合并或拍平。
7. MissionPreparation 的任务、机型、站点完整时投影基础活动，DURN 转分钟；关联 TID 下 SEQ 唯一的 TaskBreakDown，按照 SEQ 生成步骤及前置顺序，工时转分钟。任务适用关系、工时分布和资源需按 HTML 与用户数据复核；MissionTurnround 的目标阶段待确认，保留台账。自动生成的 ID 不是原生 ID。

表中其余字段仍记录在台账；依据 [字段字典](simlox-field-rules.md)、[抽取指南](extraction-guide.md) 和当前 Business IR 的真实定义，逐项识别能否安全映射。多故障模式、NFFF/NFFT、RBD 工作模式与切换、多个计时基准、分布参数、班次、替代资源、库存策略、复杂 PM/运输等不得通过静默简化伪装成完成。若用户只要求抽取，给出草稿、台账、待确认问题和覆盖边界，不执行下游。
