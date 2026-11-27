# tests.retrieval.test_batched_dedup.test_progress_failure_does_not_reclassify_skipped_knowledge

## Inputs

选取后发生改变的知识、内存Store和失败进度回调。

## Outputs

回调异常上抛，已跳过知识不被补写失败标记；无自动动作。

## SQL / ES

无真实写入。

## Source

`tests/retrieval/test_batched_dedup.py`
