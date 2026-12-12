# kdb.mining.tasks.deduplication.select_and_estimate

## Signature

`select_and_estimate(job, options, emit=None)`

## Inputs

现有job、规范化选取参数和可选逐条接收函数。

## Outputs

流式选取未删除同类型知识；默认待审/high/chat_auto且缺少similarity_info和兼容simility_info字段；返回选中数、是否超过显式max_records、Token估算；不调用embedding/rerank/LLM。结束或异常均关闭ES扫描。

## SQL / ES

沿用上述边界；不新增SQL表或列。任务状态字段依据已有records/status契约；知识范围和写入复用conflict_store，业务模块只经mining检索桥调用检索域。

## Source

`src/kdb/mining/tasks/deduplication.py`


## Candidate batching update

估算透传有效模型批量预算与本任务candidate_batch_size；输出字段保持原格式。
