# tests.retrieval.test_conflict_store.test_recall_allows_successful_empty_routes

## Signature

`test_recall_allows_successful_empty_routes(empty_route)`

## Inputs

分别模拟文本路、向量路或两路正常返回空列表。

## Outputs

有结果的一路仍返回候选；两路正常为空返回空列表，区别于检索失败。

## SQL / ES

无SQL；替换检索外部边界，不访问生产ES。

## Source

`tests/retrieval/test_conflict_store.py`
