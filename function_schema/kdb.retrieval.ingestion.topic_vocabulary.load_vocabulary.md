# kdb.retrieval.ingestion.topic_vocabulary.load_vocabulary

## Signature

`load_vocabulary()`

## Inputs

通过shared.config.paths.resource_path读取版本化资源knowledge_dedup/topic_vocabulary.json。结构为version、generic_terms及industries；各行业含level1、level2、terms，每词含term、aliases。行业字段只用于管理，不接收客户/行业筛选。

## Outputs

合并所有行业，返回规范别名映射、长别名优先的正则匹配器和通用词frozenset。英文/数字词边界避免把bol匹配到bolus；同一别名指向不同标准词、空词、通用词冒充标准词或未知版本明确报错。进程内缓存一份只读使用的数据；资源修改在新进程生效，不发网络请求。

## SQL / ES

无；只读静态JSON，不创建业务本体、行业限制或知识字段。

## Source

`src/kdb/retrieval/ingestion/topic_vocabulary.py`
