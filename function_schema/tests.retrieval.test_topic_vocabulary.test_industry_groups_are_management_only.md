# tests.retrieval.test_topic_vocabulary.test_industry_groups_are_management_only

## Signature

`test_industry_groups_are_management_only()`

## Inputs / Outputs

读取初始词表验证两级行业归属，并验证同一知识无论client/行业标注均可使用所有行业词，分类名称不自动加入主题词。

## SQL / ES

无外部服务访问或知识写入；模型边界使用内存替身。

## Source

`tests/retrieval/test_topic_vocabulary.py`
