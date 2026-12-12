# kdb.shared.clients.structured_llm.parse_response

## Signature

`parse_response(content, finish_reason=None)`

## Inputs

完整响应文本和可选 finish_reason。允许一层 JSON markdown 围栏。

## Outputs

严格返回单个JSON对象；空白、尾随内容、重复键、截断、非stop终止均显式报错。不会提取第一个对象或补造括号。

## SQL / ES

无数据库访问；按调用方显式模型配置发出请求，不存取凭据。

## Source

`src/kdb/shared/clients/structured_llm.py`
