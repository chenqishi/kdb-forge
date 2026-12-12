# tests.retrieval.test_concurrent_dedup.test_parallel_selection_change_is_skipped

## Signature

`test_parallel_selection_change_is_skipped()`

## Inputs / Outputs

模型期间修改审核，应用前跳过失效目标，不回写去重标记或删除；其他目标继续。

## SQL / ES

内存store、确定性模型及线程；无网络、子进程、生产写入。

## Source

`tests/retrieval/test_concurrent_dedup.py`
