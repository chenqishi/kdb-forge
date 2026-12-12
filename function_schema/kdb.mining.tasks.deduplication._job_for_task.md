# kdb.mining.tasks.deduplication._job_for_task

## Signature

`_job_for_task(options, script_dir, journal=None)`

## Inputs

规范化参数、运行目录和可选journal。模型配置按显式config_path、KDB_DEDUP_CONFIG、运行目录config/knowledge_dedup.json解析。

## Outputs

经唯一mining检索桥构造现有DedupJob，应用本任务候选limit/分数/主题阈值。

## SQL / ES

沿用上述边界；不新增SQL表或列。任务状态字段依据已有records/status契约；知识范围和写入复用conflict_store，业务模块只经mining检索桥调用检索域。

## Source

`src/kdb/mining/tasks/deduplication.py`


## Candidate batching update

任务candidate_batch_size默认20，覆盖本次job的llm.candidate_batch_size；不改共享配置文件。读取batch_size仍只控制内存。
