# kdb.mining.tasks.deduplication._record_batches

## Signature

`_record_batches(path, batch_size)`

## Inputs

任务自身产生的选取JSONL路径和批大小。

## Outputs

有界逐行读取并分批；单行超过2MiB报错，不一次载入全部选取结果。

## SQL / ES

沿用上述边界；不新增SQL表或列。任务状态字段依据已有records/status契约；知识范围和写入复用conflict_store，业务模块只经mining检索桥调用检索域。

## Source

`src/kdb/mining/tasks/deduplication.py`

