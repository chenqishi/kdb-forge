# tests.retrieval.test_conflict_check.test_local_filter_precedes_rerank_and_preserves_scores

## Signature

`test_local_filter_precedes_rerank_and_preserves_scores()`

## Inputs / Outputs

混合主题不相关、同主题低分、高分候选。验证重排只看到主题初筛通过项，分数仍匹配原候选ID；LLM仅收到通过全部过滤的候选；计数、null预筛分数和关系分数语义准确。

## SQL / ES

无，使用内存模型替身。

## Source

`tests/retrieval/test_conflict_check.py`
