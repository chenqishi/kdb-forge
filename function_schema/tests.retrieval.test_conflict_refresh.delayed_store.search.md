# tests.retrieval.test_conflict_refresh.delayed_store.search

## Signature

`search(query, **kwargs)`

## Inputs / Outputs

按查询attribute过滤搜索快照并返回副本，支持dict的AND、list分组的OR及列表值的terms；同时支持召回与scan，不读取实时数据以掩盖未刷新的状态。

## SQL / ES

仅内存ES/SQL替身及本地临时journal/任务产物；不访问外部服务。

## Source

`tests/retrieval/test_conflict_refresh.py`

