# kdb.mining.tasks.processes.start_mining_task

## Signature

`start_mining_task(task_type, task_info, task_id)`

## Inputs


Existing arguments, existing task_info/task_id/task_type shapes and script_base_dir.

## Outputs


Preserve existing task-type mapping, task JSON, task-id, --script-dir, cwd, logging, PID/error handling and Popen timing. Add knowledge_dedup -> kdb.entrypoints.cli.knowledge_dedup_task using the same task queue, log directory, interpreter and child environment. Existing mining types keep their module commands; child env is subprocess_env() retaining inherited variables and adding only project/src.

## SQL


No SQL changes. Existing task state queries and updates remain verbatim. No subprocess executed during static/offline validation.

## Source

`src/kdb/mining/tasks/processes.py`。SQL 字段依据保留在上面的 SQL 契约中；没有真实 DDL 的部分不宣称完整表结构已核验。

## 审核相似项处理扩展

knowledge_similarity_cleanup以原队列、日志、环境启动kdb.entrypoints.cli.knowledge_similarity_cleanup_task；其他任务分支保持原语义。
