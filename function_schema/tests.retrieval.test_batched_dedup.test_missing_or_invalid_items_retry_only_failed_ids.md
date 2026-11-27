# tests.retrieval.test_batched_dedup.test_missing_or_invalid_items_retry_only_failed_ids

## Inputs

离线HTTP替身、确定性知识样本及异常JSON响应。

## Outputs

校验批量调用次数、严格编号/格式验证、受限重试、实际用量、外部结果格式和失败安全；不访问真实服务。

## SQL / ES

无。

## Source

`tests/retrieval/test_batched_dedup.py`
