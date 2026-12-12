# kdb.mining.tasks.submission.dedup_batch.load_schedules

## Signature

`load_schedules(connector, clients=None)`

## Inputs / Outputs

读取MySQL定时去重配置，clients可限定客户但不是配置来源。按client合并空user的knowledge_dedup有效配置，同键取最大id；enable=1才启用。布尔/数值/nullable参数解码后复用normalize_task_info。调度默认record_only、候选批60、并发4。返回tasks/errors/disabled；单client配置错误不阻塞其他客户，SQL失败抛出。同index+类型的重复配置作为配置错误，不重复提交。

## SQL / ES

读取rufitai.rf_app_offline_task的id、client、user、item_key、item_value，条件task_type=knowledge_dedup、IFNULL(del_flag,0)=0、user为空；client非空。表结构于2026-11-24通过SHOW COLUMNS核验；无App关联、无写入。

