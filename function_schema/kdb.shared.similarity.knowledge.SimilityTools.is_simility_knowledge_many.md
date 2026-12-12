# kdb.shared.similarity.knowledge.SimilityTools.is_simility_knowledge_many

## Inputs

同一index同类型知识及既有快速阈值配置。

## Outputs

保留字符及向量规则，仅将待LLM候选批量发送；返回与输入顺序一致0/1列表；错误上抛。

## SQL / ES

无数据库访问；模型配置来自现有similarity配置。

## Source

`src/kdb/shared/similarity/knowledge.py`
