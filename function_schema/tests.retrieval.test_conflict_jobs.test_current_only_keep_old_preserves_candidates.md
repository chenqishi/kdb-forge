# tests.retrieval.test_conflict_jobs.test_current_only_keep_old_preserves_candidates

## Signature

`test_current_only_keep_old_preserves_candidates(relation)`

## Inputs

多个较旧候选与当前新记录，关系为完整重复或冲突。

## Outputs

current_only模式只丢弃当前较新完整重复项；候选不变、冲突仅记录；默认原策略行为另有回归。

## SQL / ES

只替换外部边界，使用内存夹具；不访问生产SQL/ES/模型，不启动真实进程。

## Source

`tests/retrieval/test_conflict_jobs.py`

