# tests.retrieval.test_conflict_store.test_recall_preserves_semantic_candidates_despite_text_score_scale

## Signature

`test_recall_preserves_semantic_candidates_despite_text_score_scale()`

## Inputs

内存夹具模拟文本分数远高于向量分数，两路各60个不重合候选。

## Outputs

验证最终60个候选仍包含向量路第3/26条，候选总量不扩大，原始知识内容不被修改。

## SQL / ES

无SQL；替换检索外部边界，不访问生产ES。

## Source

`tests/retrieval/test_conflict_store.py`
