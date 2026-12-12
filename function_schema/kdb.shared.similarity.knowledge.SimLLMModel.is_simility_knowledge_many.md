# kdb.shared.similarity.knowledge.SimLLMModel.is_simility_knowledge_many

## Inputs

同一index同类型知识及既有快速阈值配置。

## Outputs

多个候选只发送title/content，经共享批量客户端判断并返回对齐0/1列表；任何格式失败均抛出，不跳过失败项。

## SQL / ES

无数据库访问；模型配置来自现有similarity配置。

## Source

`src/kdb/shared/similarity/knowledge.py`
