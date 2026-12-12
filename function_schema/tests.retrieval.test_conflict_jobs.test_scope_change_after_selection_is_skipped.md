# tests.retrieval.test_conflict_jobs.test_scope_change_after_selection_is_skipped

## Signature

`test_scope_change_after_selection_is_skipped(field, changed)`

## Inputs

选取后质量或来源变化。

## Outputs

不处理已离开目标范围的知识，报告skipped且不写入。

## SQL / ES

只替换外部边界，使用内存夹具；不访问生产SQL/ES/模型，不启动真实进程。

## Source

`tests/retrieval/test_conflict_jobs.py`

