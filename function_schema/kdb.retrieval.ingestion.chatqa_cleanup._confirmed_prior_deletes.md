# kdb.retrieval.ingestion.chatqa_cleanup._confirmed_prior_deletes

## Inputs

索引存储、任务 ID 和任务软删除日志。

## Outputs

流式读取写前日志，以实时记录的 del_flag 与精确 del_reason 核实上次已执行数量。

## SQL / ES

ES mget，只读。
