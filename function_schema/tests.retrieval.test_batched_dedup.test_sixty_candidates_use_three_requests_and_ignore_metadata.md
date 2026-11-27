# tests.retrieval.test_batched_dedup.test_sixty_candidates_use_three_requests_and_ignore_metadata

## Inputs

离线HTTP替身、确定性知识样本及异常JSON响应。

## Outputs

覆盖20候选/6000输出预算的3次请求、60候选/16384或131072输出预算的1次请求，以及60候选/6000预算被限制到22/22/16；验证元数据隔离、完整文本和实际用量。验证enable_thinking显式true/false的HTTP透传，以及未配置时不发送该字段。

校验批量调用次数、严格编号/格式验证、受限重试、实际用量、外部结果格式和失败安全；不访问真实服务。

## SQL / ES

无。

## Source

`tests/retrieval/test_batched_dedup.py`
