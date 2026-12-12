# tests.retrieval.test_batched_dedup.test_malformed_batch_splits_once_and_counts_all_usage

## Inputs

离线HTTP替身、确定性知识样本及异常JSON响应。

## Outputs

校验默认整批失败拆半一次，以及retry_whole_batch=true时原批次完整重试一次；核对实际调用、重试和Token累计，不访问真实服务。

## SQL / ES

无。

## Source

`tests/retrieval/test_batched_dedup.py`
