# tests.retrieval.test_topic_vocabulary.test_vocabulary_normalizes_aliases

## Signature

`test_vocabulary_normalizes_aliases(term, alias)`

## Inputs / Outputs

多种大小写、全角、英文词组和引号别名统一为同一个词；别名不重复计数，不修改输入；英文子串不误命中bol。

## SQL / ES

无外部服务访问或知识写入；模型边界使用内存替身。

## Source

`tests/retrieval/test_topic_vocabulary.py`
