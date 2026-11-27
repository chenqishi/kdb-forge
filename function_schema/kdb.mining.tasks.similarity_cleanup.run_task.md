# kdb.mining.tasks.similarity_cleanup.run_task

## Inputs / Outputs

经检索桥执行选择/固定计划/分批软删；复用TaskStatusUpdater发布原SQL任务状态，每30秒限频，开始/结束/失败强制发布；JSONL计划/结果/删除前日志持久化，记录实际计数及资源。新run重扫当前数据而不重复删除，旧run日志保留。

审核页的 keep_preferred 通过此任务入口执行。释放存储连接时持久化当前计数及 results_truncated。

## SQL / ES

SQL沿用rufitai.dops_task_kggen_info（task_id/task_type/task_info/task_result/task_stage/run_status/update_time），表结构依据2026-11-24 SHOW COLUMNS及现有TaskStatusUpdater契约；不新增表列。知识访问只经检索桥。
