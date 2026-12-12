# kdb.shared.similarity.knowledge._validate_fast_verdict

## Inputs

同一index同类型知识及既有快速阈值配置。

## Outputs

校验模型布尔duplicate字段和evidence对象类型；true时要求两侧字符串证据。

## SQL / ES

无数据库访问；模型配置来自现有similarity配置。

## Source

`src/kdb/shared/similarity/knowledge.py`
