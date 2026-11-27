# tests.retrieval.test_batched_dedup.test_missing_or_invalid_items_retry_only_failed_ids

## Inputs

离线HTTP替身、确定性知识样本及异常JSON响应。

## Outputs

校验缺项或字段无效时默认仅补失败候选；retry_whole_batch=true时完整批次重试，所有候选编号保持原值。错误反馈必须指出失败候选编号，不访问真实服务。

## SQL / ES

无。

## Source

`tests/retrieval/test_batched_dedup.py`
