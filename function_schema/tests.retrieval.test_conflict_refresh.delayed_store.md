# tests.retrieval.test_conflict_refresh.delayed_store

## Signature

`delayed_store(tmp_path)`

## Inputs / Outputs

构建三个独立QA的临时ES夹具，实时GET与搜索快照分离，索引定时刷新不自动发生。返回真实KnowledgeStore及可检查的client、实时数据、搜索快照。无网络、SQL或模型服务。

## SQL / ES

仅内存ES/SQL替身及本地临时journal/任务产物；不访问外部服务。

## Source

`tests/retrieval/test_conflict_refresh.py`

