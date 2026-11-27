# tests.retrieval.test_conflict_store.test_recall_rejects_invalid_budget

## Signature

`test_recall_rejects_invalid_budget(limit)`

## Inputs

非整数、布尔值或超出1..60范围的候选预算。

## Outputs

访问模型及ES前拒绝无效预算，保证分路召回和最终候选均有上界。

## SQL / ES

无SQL、无外部调用。

## Source

`tests/retrieval/test_conflict_store.py`
