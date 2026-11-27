# tests.retrieval.test_batched_dedup.test_invalid_batch_configuration_fails_before_requests

## Inputs

离线模型响应、无证据/转义原文/错误预算/网络异常样本。

## Outputs

验证不确定性、JSON往返保持原文、预算与失败Token统计，不访问网络或真实数据。

## SQL / ES

无。

## Source

`tests/retrieval/test_batched_dedup.py`
