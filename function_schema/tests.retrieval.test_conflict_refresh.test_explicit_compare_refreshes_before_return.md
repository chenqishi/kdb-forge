# tests.retrieval.test_conflict_refresh.test_explicit_compare_refreshes_before_return

## Signature

`test_explicit_compare_refreshes_before_return(delayed_store, dry_run)`

## Inputs / Outputs

参数化leader工具显式比较预览及写入；实际写入在返回前可搜索，预览零写入/刷新，结果schema保持一致。

## SQL / ES

仅内存ES/SQL替身及本地临时journal/任务产物；不访问外部服务。

## Source

`tests/retrieval/test_conflict_refresh.py`

