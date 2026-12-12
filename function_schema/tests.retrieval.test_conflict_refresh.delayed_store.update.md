# tests.retrieval.test_conflict_refresh.delayed_store.update

## Signature

`update(*, index, id, doc, if_seq_no, if_primary_term, refresh)`

## Inputs / Outputs

校验CAS并更新实时数据；refresh=false保留旧搜索快照，refresh=true立即发布；wait_for不允许。

## SQL / ES

仅内存ES/SQL替身及本地临时journal/任务产物；不访问外部服务。

## Source

`tests/retrieval/test_conflict_refresh.py`

