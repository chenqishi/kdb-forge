# kdb.shared.clients.structured_batch.batch_limits

## Signature

`batch_limits(config)`

## Inputs

模型配置。

## Outputs

返回经过验证的候选数量、输入字节、输出token限制；数量同时受每候选输出预算约束。batch_max_tokens允许512至131072；具体供应商须支持所配置的上限，实际用量由响应统计。

## SQL / ES

无数据库访问，无模型请求。

## Source

`src/kdb/shared/clients/structured_batch.py`
