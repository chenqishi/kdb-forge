# kdb.mining.tasks.similarity_cleanup.normalize_task_info

## Inputs / Outputs

通过与检索端共用的 CleanupScope 验证范围。保留任务使用独立的可选服务端配置路径参数，严格验证client必填、index默认client、单index、类型qa/segment、quality_level默认high、relations仅duplicate/overlap/conflict且非空，keep_rule仅approved_then_newest，dry_run默认false，batch_size默认200范围1..500；不接收审核状态或自动审核开关。

## SQL / ES

SQL沿用rufitai.dops_task_kggen_info（task_id/task_type/task_info/task_result/task_stage/run_status/update_time），表结构依据2026-11-24 SHOW COLUMNS及现有TaskStatusUpdater契约；不新增表列。知识访问只经检索桥。
