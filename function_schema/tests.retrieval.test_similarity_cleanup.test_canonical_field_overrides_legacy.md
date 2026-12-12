# tests.retrieval.test_similarity_cleanup.test_canonical_field_overrides_legacy

## Inputs / Outputs
新字段为空、uncertain或结构非法时不得回退并删除历史legacy重复项；仅新字段不存在才读历史字段。

## SQL / ES
内存替身，无外部写入。
