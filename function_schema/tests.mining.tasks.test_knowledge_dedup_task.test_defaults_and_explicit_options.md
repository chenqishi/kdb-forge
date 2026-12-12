# tests.mining.tasks.test_knowledge_dedup_task.test_defaults_and_explicit_options

## Signature

`test_defaults_and_explicit_options()`

## Inputs

client-only及显式范围、策略、预算覆盖。

## Outputs

验证client/index、chatqa到chat_auto映射、默认筛选及keep_old、默认record_concurrency=4，显式参数不被覆盖。

## SQL / ES

只替换外部边界，使用内存夹具；不访问生产SQL/ES/模型，不启动真实进程。

## Source

`tests/mining/tasks/test_knowledge_dedup_task.py`

