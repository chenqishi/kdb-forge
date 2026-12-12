# kdb.shared.clients.structured_batch.validate_batch

## Signature

`validate_batch(body, expected_ids, validate)`

## Inputs

对象results数组、预期短编号、业务字段验证器。

## Outputs

返回已通过验证的编号到结果映射及单项错误；编号缺失/重复/越界使整批失败，漏项/业务字段异常只使相应项失败；支持乱序。

## SQL / ES

无数据库访问；按调用方显式模型配置发出请求，不存取凭据。

## Source

`src/kdb/shared/clients/structured_batch.py`
