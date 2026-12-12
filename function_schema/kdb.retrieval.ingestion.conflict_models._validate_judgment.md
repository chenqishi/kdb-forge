# kdb.retrieval.ingestion.conflict_models._validate_judgment

## Signature

`_validate_judgment(verdict)`

## Inputs

单个候选判定。

## Outputs

严格校验relation、reason、evidence及冲突scope字段类型；different可省略理由/证据。非different须显式提供evidence对象；空对象/空字符串属于证据不足，由compare_candidates降uncertain，缺字段或错误类型才算格式失败。证据是否属于原文由compare_candidates验证。

## SQL / ES

无数据库访问；按调用方显式模型配置发出请求，不存取凭据。

## Source

`src/kdb/retrieval/ingestion/conflict_models.py`
