# tests.retrieval.test_conflict_refresh.test_refresh_failure_prevents_task_success_and_can_retry

## Signature

`test_refresh_failure_prevents_task_success_and_can_retry(delayed_store, monkeypatch, tmp_path, failure)`

## Inputs / Outputs

参数化网络异常、失败分片与缺少确认；通过真实任务控制器验证失败状态及SQL上报，刷新状态保留且成功重试后可见；已有结果JSONL仍可读取。SQL和模型均为内存替身。

## SQL / ES

仅内存ES/SQL替身及本地临时journal/任务产物；不访问外部服务。

## Source

`tests/retrieval/test_conflict_refresh.py`

