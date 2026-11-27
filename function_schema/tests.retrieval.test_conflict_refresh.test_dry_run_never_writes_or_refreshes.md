# tests.retrieval.test_conflict_refresh.test_dry_run_never_writes_or_refreshes

## Signature

`test_dry_run_never_writes_or_refreshes(delayed_store)`

## Inputs / Outputs

真实job预览路径保持实时数据与搜索快照原样，零update/refresh调用。

## SQL / ES

仅内存ES/SQL替身及本地临时journal/任务产物；不访问外部服务。

## Source

`tests/retrieval/test_conflict_refresh.py`

