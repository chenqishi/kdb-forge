# kdb.shared.clients.structured_llm.request_json

## Signature

`request_json(system, payload, config=None, usage=None)`

## Inputs

系统指令、JSON业务数据、显式模型endpoint/api_key/model或现有LLM插件配置；usage为调用方持有累计用量。直接HTTP调用可显式配置enable_thinking，原样传给供应商；不配置时不发送该字段，本地插件继续使用其自身模型参数。

## Outputs

返回JSON对象；无模型、调用失败、非法JSON显式异常；累计实际tokens，未知用量单独计数。

## SQL / ES

无数据库访问；模型访问仅按显式配置执行。

## Source

`src/kdb/shared/clients/structured_llm.py`

## Current behavior

直接JSON模型调用或显式本地LLM插件，校验输出对象；成功失败均统计usage，未返回用量记unknown_usage_calls。

## Candidate batching update

直接请求JSON模式或已有本地适配器；统一parse_response校验完整单对象、重复键、非标准常量、空白与finish_reason。JSON/格式异常为StructuredResponseError，保留有限诊断摘要；本函数不重试，成功和失败均累计实际usage。
