# tests.retrieval.test_conflict_store.test_online_recall_reviewed_or_high_quality

## Signature

`test_online_recall_reviewed_or_high_quality(kind)`

## Inputs

参数化QA/Segment；外部检索与embedding使用明确内存夹具。

## Outputs

验证两路查询各自只有文本或向量，共用一次embedding、同index/类型/未删除过滤、每路61条预算，且都要求已审核0/1/2或高质量，并传score_filters=False禁止资格条件参与排序分数；source_excludes仅排除返回向量。不添加分数/platform/行业过滤且排除自身。不访问生产数据。

## SQL / ES

无SQL；测试仅替换外部边界。真实LLM服务验证仅由独立入口显式启动。

## Source

`tests/retrieval/test_conflict_store.py`
