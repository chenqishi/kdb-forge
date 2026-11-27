# kdb.entrypoints.cli.knowledge_dedup_task.main

## Signature

`main(argv=None)`

## Inputs

与任务进程一致的--script-dir、--task-id、--task-info JSON参数。

## Outputs

启动去重任务控制器；完整成功退出0，失败或需重检退出1；输出汇总JSON。

## SQL / ES

沿用上述边界；不新增SQL表或列。任务状态字段依据已有records/status契约；知识范围和写入复用conflict_store，业务模块只经mining检索桥调用检索域。

## Source

`src/kdb/entrypoints/cli/knowledge_dedup_task.py`

