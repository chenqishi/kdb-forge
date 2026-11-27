# tests.retrieval.test_topic_vocabulary.test_vocabulary_rejects_invalid_entries

## Signature

`test_vocabulary_rejects_invalid_entries(tmp_path, monkeypatch, invalid)`

## Inputs / Outputs

错误版本、别名冲突、空词、通用词登记为业务词均显式失败；只写临时资源并恢复进程缓存。

## SQL / ES

无外部服务访问或知识写入；模型边界使用内存替身。

## Source

`tests/retrieval/test_topic_vocabulary.py`
