# kdb.mining.tasks.deduplication._write_result

## Signature

`_write_result(handle, result, summary)`

## Inputs

逐条执行结果、报告句柄、汇总。

## Outputs

写出不含候选向量的逐条报告并flush，累加动作/关系计数；不执行知识写入。

## SQL / ES

沿用上述边界；不新增SQL表或列。任务状态字段依据已有records/status契约；知识范围和写入复用conflict_store，业务模块只经mining检索桥调用检索域。

## Source

`src/kdb/mining/tasks/deduplication.py`

