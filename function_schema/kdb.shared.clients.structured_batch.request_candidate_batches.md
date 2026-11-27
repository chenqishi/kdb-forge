# kdb.shared.clients.structured_batch.request_candidate_batches

## Signature

`request_candidate_batches(current, candidates, system, example, validate, config=None, usage=None, request=request_json)`

## Inputs

共同知识或名称、候选字典列表、业务提示词/示例/验证函数、模型配置及累计usage。candidate_batch_size默认20；batch_max_input_bytes默认48000；batch_max_tokens默认6000。retry_whole_batch默认false，显式true时任何格式错误均重试原完整批次一次，不把失败候选拆成较小批次。

## Outputs

按输入顺序返回dict或Exception列表。短编号只在模型传输使用，不改知识ID。按条数、完整输入字节和输出预算分批，不截断正文。默认保留通过项，仅失败项重试一次，整批格式错误拆半重试一次；配置retry_whole_batch=true时改为完整批次重试一次。两种模式均不递归退化成逐pair调用。usage.calls包含所有请求，retries/failed_batches记录额外次数。无效配置在请求前报错；单条超预算显式失败。

模型payload先列candidates，再列唯一共享current，减少长批次末尾候选事实被混入当前知识的风险；字段与外部结果格式不变，分类效果须真实模型验证。

格式重试的validation_errors包含具体candidate_id及其校验错误，在UTF-8字节预算内反馈，不回传模型原始输出或凭据。

## SQL / ES

无数据库访问；按调用方显式模型配置发出请求，不存取凭据。

## Source

`src/kdb/shared/clients/structured_batch.py`
