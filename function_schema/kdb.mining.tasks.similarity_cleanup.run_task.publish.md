# kdb.mining.tasks.similarity_cleanup.run_task.publish

## Inputs / Outputs

更新内存进度；每30秒写SQL和本地汇总，强制结束同步；不按每条知识更新SQL。

## SQL / ES

SQL沿用rufitai.dops_task_kggen_info（task_id/task_type/task_info/task_result/task_stage/run_status/update_time），表结构依据2026-11-24 SHOW COLUMNS及现有TaskStatusUpdater契约；不新增表列。知识访问只经检索桥。
