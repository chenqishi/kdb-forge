# tests.retrieval.test_conflict_store.test_online_recall_no_score_or_platform_or_audit_filter

## Signature

`test_online_recall_no_score_or_platform_or_audit_filter(kind)`

## Inputs

参数化QA/Segment；外部检索与embedding使用明确内存夹具。

## Outputs

验证两路查询各自只有文本或向量，共用一次embedding、同index/类型/未删除过滤、每路61条预算，不添加分数/platform/审核过滤且排除自身。不访问生产数据。

## SQL / ES

无SQL；测试仅替换外部边界。真实LLM服务验证仅由独立入口显式启动。

## Source

`tests/retrieval/test_conflict_store.py`
