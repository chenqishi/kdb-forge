# tests.retrieval.test_concurrent_dedup.CoordinatedModels.__init__

## Signature

`CoordinatedModels.__init__(self, relation='different', paired=True)`

## Inputs / Outputs

建立可复制的模型替身；每个分析独立usage，锁/屏障用于确定性证明同窗口并发。

## SQL / ES

内存store、确定性模型及线程；无网络、子进程、生产写入。

## Source

`tests/retrieval/test_concurrent_dedup.py`
