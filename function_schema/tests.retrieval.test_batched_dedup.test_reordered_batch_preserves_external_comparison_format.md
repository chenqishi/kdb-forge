# tests.retrieval.test_batched_dedup.test_reordered_batch_preserves_external_comparison_format

## Inputs

离线HTTP替身、确定性知识样本及异常JSON响应。

## Outputs

QA和Segment分别验证5及60候选、五种关系混合且乱序返回，输出保持原比较格式，60候选使用16384输出预算且单次请求。

校验批量调用次数、严格编号/格式验证、受限重试、实际用量、外部结果格式和失败安全；不访问真实服务。

## SQL / ES

无。

## Source

`tests/retrieval/test_batched_dedup.py`
