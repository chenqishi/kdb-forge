# tests.mining.tasks.test_knowledge_dedup_task.test_invalid_options

## Signature

`test_invalid_options(value)`

## Inputs

缺失/空client、跨索引、非法日期、布尔预算、阈值/质量/未知参数，以及并发0/5/布尔非法值。

## Outputs

在访问存储前拒绝非法任务。

## SQL / ES

只替换外部边界，使用内存夹具；不访问生产SQL/ES/模型，不启动真实进程。

## Source

`tests/mining/tasks/test_knowledge_dedup_task.py`

