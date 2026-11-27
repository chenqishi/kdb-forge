# kdb.shared.similarity.knowledge._confirmed_duplicate

## Inputs

同一index同类型知识及既有快速阈值配置。

## Outputs

仅duplicate=true且两侧证据在原文逐字出现返回1，否则0。

## SQL / ES

无数据库访问；模型配置来自现有similarity配置。

## Source

`src/kdb/shared/similarity/knowledge.py`
