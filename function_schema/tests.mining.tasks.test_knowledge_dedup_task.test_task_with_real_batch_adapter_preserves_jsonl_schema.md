# tests.mining.tasks.test_knowledge_dedup_task.test_task_with_real_batch_adapter_preserves_jsonl_schema

## Inputs

离线确定性数据、HTTP/数据库/进程替身。

## Outputs

验证候选批量、格式兼容、失败不写知识、SQL限频或停止状态一致；不得访问实际服务。

## SQL / ES

仅验证替身调用；无真实写入。

## Source

`tests/mining/tasks/test_knowledge_dedup_task.py`
