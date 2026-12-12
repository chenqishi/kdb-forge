# tests.retrieval.test_conflict_store.test_recall_failures_do_not_return_partial_candidates

## Signature

`test_recall_failures_do_not_return_partial_candidates(failure)`

## Inputs

分别模拟embedding不可用、文本路失败或向量路失败。

## Outputs

确认明确抛错，不能将不完整召回返回成成功或无重复。

## SQL / ES

无SQL；替换检索外部边界，不访问生产ES。

## Source

`tests/retrieval/test_conflict_store.py`
