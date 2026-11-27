# tests.retrieval.test_conflict_jobs.Store.__init__

## Signature

`Store.__init__(self, rows)`

## Inputs

参数以签名为准。

## Outputs

离线行为验证/明确的测试夹具，不访问生产数据。内存写入立即可见，refresh_pending使用无副作用Mock以满足store接口；延迟搜索可见性由test_conflict_refresh单独验证。

## SQL / ES

无SQL；测试仅替换外部边界。真实LLM服务验证仅由独立入口显式启动。

## Source

`tests/retrieval/test_conflict_jobs.py`
