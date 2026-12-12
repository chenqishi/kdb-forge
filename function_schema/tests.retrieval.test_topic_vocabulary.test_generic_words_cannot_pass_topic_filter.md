# tests.retrieval.test_topic_vocabulary.test_generic_words_cannot_pass_topic_filter

## Signature

`test_generic_words_cannot_pass_topic_filter()`

## Inputs / Outputs

仅共享条约、要求、平台等通用词的候选在模型请求前排除；重排与LLM均不调用，过滤记录的relevance_score为null。

## SQL / ES

无外部服务访问或知识写入；模型边界使用内存替身。

## Source

`tests/retrieval/test_topic_vocabulary.py`
