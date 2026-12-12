# tests.retrieval.test_conflict_refresh.test_destructive_changes_are_visible_to_next_recall

## Signature

`test_destructive_changes_are_visible_to_next_recall(delayed_store, fields)`

## Inputs / Outputs

参数化正文修改和软删除，验证下一次召回立即看到修订正文或排除已删除知识；不等待周期刷新，也不产生多余批次刷新。

## SQL / ES

仅内存ES/SQL替身及本地临时journal/任务产物；不访问外部服务。

## Source

`tests/retrieval/test_conflict_refresh.py`

