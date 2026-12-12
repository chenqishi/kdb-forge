# tests.retrieval.test_conflict_refresh.delayed_store.publish

## Signature

`publish(**kwargs)`

## Inputs / Outputs

将实时数据复制到搜索快照，返回ES refresh成功分片结构；用于显式索引刷新和refresh=true更新的可见性模拟。

## SQL / ES

仅内存ES/SQL替身及本地临时journal/任务产物；不访问外部服务。

## Source

`tests/retrieval/test_conflict_refresh.py`

