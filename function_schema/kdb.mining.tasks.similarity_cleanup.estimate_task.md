# kdb.mining.tasks.similarity_cleanup.estimate_task

## Inputs / Outputs

经唯一检索桥生成只读处理计划和零Token估算，不建SQL任务或写知识。

## SQL / ES

SQL沿用rufitai.dops_task_kggen_info（task_id/task_type/task_info/task_result/task_stage/run_status/update_time），表结构依据2026-11-24 SHOW COLUMNS及现有TaskStatusUpdater契约；不新增表列。知识访问只经检索桥。
