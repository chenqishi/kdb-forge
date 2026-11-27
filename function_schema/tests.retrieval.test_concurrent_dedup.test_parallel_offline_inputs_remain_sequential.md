# tests.retrieval.test_concurrent_dedup.test_parallel_offline_inputs_remain_sequential

## Signature

`test_parallel_offline_inputs_remain_sequential()`

## Inputs / Outputs

存在未入库记录时明确回退串行，保留同批离线前后依赖。

## SQL / ES

内存store、确定性模型及线程；无网络、子进程、生产写入。

## Source

`tests/retrieval/test_concurrent_dedup.py`
