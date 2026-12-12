# kdb.shared.clients.structured_llm._unique_object

## Signature

`_unique_object(pairs)`

## Inputs

JSON对象键值序列。

## Outputs

返回对象；重复键拒绝，禁止悄悄覆盖候选编号/关系。

## SQL / ES

无数据库访问；按调用方显式模型配置发出请求，不存取凭据。

## Source

`src/kdb/shared/clients/structured_llm.py`
