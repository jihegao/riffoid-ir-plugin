# 云鹰一型飞机五文档抽取样例（Business IR v2）

本目录保存由 `riffoid-ir-extract` 技能（经 pi web 实测）从 5 份 Word 需求文档（任务剖面、装备结构、故障参数、保障系统与资源、保障活动与作业）抽取并结合用户确认后**原样生成**的 `aircraft-business-ir/v2` 草稿样例。

## 文件说明

- `business-ir.draft.json`：完整 `aircraft-business-ir/v2` 业务需求草稿
  - 覆盖全部 **45 个业务对象集合**、**225 个正式命名字段**（不再区分“核心字段 / 扩展资料”），共 **124 条对象记录**、`172` 条跨表引用（全部 `matched_by_value`）及 `16` 条表外补充需求（`supplementary_requirements`）。
  - 已按目录口径完成确定性单位统一：时长统一为 `小时`、故障率/频率统一为 `每百万飞行小时`、使用强度统一为 `1/小时`；依赖 `OPID` 的定检间隔（`MaterielPM.PMINT`）保留各自基准单位。
  - 已通过 [`references/aircraft-business-ir-v2.schema.json`](../../references/aircraft-business-ir-v2.schema.json) 校验。

## 边界说明

- 本文件仅作为 `aircraft-business-ir/v2` 业务需求合同的输出样例供审阅，不可直接送入旧版 v1 编译器执行。
- 样例保持 pi web 实测原样产出（如文档未提供的 3 个物项故障率 `Item.FRT`/`OPID` 保持未编造状态）。
