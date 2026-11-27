# kdb.shared.clients.structured_llm.StructuredResponseError.__init__

## Signature

`StructuredResponseError(message, content=None, finish_reason=None)`

## Inputs

模型输出错误及原始响应。

## Outputs

ValueError 子类；保留最多512字符诊断样本、响应摘要、finish_reason，不把原文加入默认错误字符串。

## SQL / ES

无数据库访问；按调用方显式模型配置发出请求，不存取凭据。

## Source

`src/kdb/shared/clients/structured_llm.py`
