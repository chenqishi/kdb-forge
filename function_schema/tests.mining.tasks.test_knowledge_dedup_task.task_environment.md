# tests.mining.tasks.test_knowledge_dedup_task.task_environment

## Signature

`task_environment(monkeypatch, tmp_path)`

## Inputs

显式内存ES/SQL/模型边界；真实KnowledgeStore.scan、DedupJob及任务控制器。

## Outputs

提供包含待审high ChatQA、已审、低质、其他来源/类型及已有相似结果的夹具；禁止真实外部调用。

## SQL / ES

只替换外部边界，使用内存夹具；不访问生产SQL/ES/模型，不启动真实进程。

## Source

`tests/mining/tasks/test_knowledge_dedup_task.py`

