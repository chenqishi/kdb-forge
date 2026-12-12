# tests.retrieval.test_conflict_refresh.delayed_store.get

## Signature

`get(*, index, id)`

## Inputs / Outputs

仅接受测试索引kb；实时读取正文及递增的_seq_no/_primary_term。

## SQL / ES

仅内存ES/SQL替身及本地临时journal/任务产物；不访问外部服务。

## Source

`tests/retrieval/test_conflict_refresh.py`

