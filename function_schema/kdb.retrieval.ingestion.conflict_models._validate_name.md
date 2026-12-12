# kdb.retrieval.ingestion.conflict_models._validate_name

## Signature

`_validate_name(verdict)`

## Inputs

单个文档名判定。

## Outputs

same_document必须为bool，reason为str；不得将字符串false当布尔值。

## SQL / ES

无数据库访问；按调用方显式模型配置发出请求，不存取凭据。

## Source

`src/kdb/retrieval/ingestion/conflict_models.py`
