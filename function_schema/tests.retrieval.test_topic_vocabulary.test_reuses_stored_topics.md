# tests.retrieval.test_topic_vocabulary.test_reuses_stored_topics

## Signature

`test_reuses_stored_topics(field, value)`

## Inputs / Outputs

已有keywords/tags/topics/ext_info.topics直接参与筛选，兼容字符串和列表；标题正文不含该词也可复用，不请求模型生成标签。

## SQL / ES

无外部服务访问或知识写入；模型边界使用内存替身。

## Source

`tests/retrieval/test_topic_vocabulary.py`
