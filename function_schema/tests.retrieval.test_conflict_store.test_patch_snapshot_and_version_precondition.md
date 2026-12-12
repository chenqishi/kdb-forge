# tests.retrieval.test_conflict_store.test_patch_snapshot_and_version_precondition

## Signature

`test_patch_snapshot_and_version_precondition(tmp_path, field, initial, changed)`

## Inputs

参数化审核、质量和来源字段的初始值与并发变更值；使用内存ES响应及临时journal。

## Outputs

验证正常更新写journal且携带CAS版本；任何审核/质量/来源变化均拒绝再次写入，不访问生产数据。

## SQL / ES

无SQL；测试仅替换外部边界。真实LLM服务验证仅由独立入口显式启动。

## Source

`tests/retrieval/test_conflict_store.py`
