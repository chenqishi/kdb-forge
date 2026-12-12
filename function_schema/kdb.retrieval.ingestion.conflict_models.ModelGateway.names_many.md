# kdb.retrieval.ingestion.conflict_models.ModelGateway.names_many

## Signature

`ModelGateway.names_many(self, current, candidates)`

## Inputs

当前文件名、候选文件名列表。

## Outputs

批量返回同一文档判定或异常，完整校验编号和布尔类型，复用受限重试。

## SQL / ES

无数据库访问；按调用方显式模型配置发出请求，不存取凭据。

## Source

`src/kdb/retrieval/ingestion/conflict_models.py`
