# tests.retrieval.test_conflict_refresh.test_metadata_becomes_searchable_once_after_batch

## Signature

`test_metadata_becomes_searchable_once_after_batch(delayed_store)`

## Inputs / Outputs

运行两条真实DedupJob，验证每条写入已确认但结果标记尚不可搜索；批次结束仅一次刷新，随后两条完成记录不再被增量选取。校验结果字段格式和原文不变。

## SQL / ES

仅内存ES/SQL替身及本地临时journal/任务产物；不访问外部服务。

## Source

`tests/retrieval/test_conflict_refresh.py`

