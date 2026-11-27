# tests.retrieval.test_topic_vocabulary.test_unlisted_industry_terms_are_retained

## Signature

`test_unlisted_industry_terms_are_retained()`

## Inputs / Outputs

初始词表未覆盖的其他行业业务词仍可通过共享主题筛选，避免静态词表成为全行业白名单。

## SQL / ES

无外部服务访问或知识写入；模型边界使用内存替身。

## Source

`tests/retrieval/test_topic_vocabulary.py`
