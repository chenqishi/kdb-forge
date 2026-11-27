# tests.retrieval.test_conflict_store.test_recall_rejects_invalid_candidates_from_either_route

## Signature

`test_recall_rejects_invalid_candidates_from_either_route(route, invalid)`

## Inputs

分别在文本/向量路模拟跨index、跨类型或缺少知识ID的候选。

## Outputs

验证每路的范围隔离与有效知识身份校验，异常结果明确失败。

## SQL / ES

无SQL；替换检索外部边界，不访问生产ES。

## Source

`tests/retrieval/test_conflict_store.py`
