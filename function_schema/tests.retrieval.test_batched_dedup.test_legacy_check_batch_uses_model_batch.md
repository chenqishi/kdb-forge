# tests.retrieval.test_batched_dedup.test_legacy_check_batch_uses_model_batch

## Inputs

旧check_batch调用形式及真实ModelGateway的绑定judge方法。

## Outputs

同类型候选通过模型批量接口判断；不能意外回退成逐pair请求。

## SQL / ES

无。

## Source

`tests/retrieval/test_batched_dedup.py`
