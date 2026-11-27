# kdb.shared.similarity.knowledge.SimilityTools._rule_verdict

## Inputs

同一index同类型知识及既有快速阈值配置。

## Outputs

原字符/向量规则；返回0/1或None表示需要LLM，不访问模型。

## SQL / ES

无数据库访问；模型配置来自现有similarity配置。

## Source

`src/kdb/shared/similarity/knowledge.py`
