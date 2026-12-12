# kdb.retrieval.ingestion.similarity_cleanup.apply_cleanup

## Inputs / Outputs

执行固定plan；最终保留ID不得出现在删除集合。分批调用store.apply_batch，产出每条结果；dry_run只输出计划。每批进度回调并刷新索引，失败明确上抛；不重新改变保留决策。

## SQL / ES

不直接读写SQL。知识限定同index及同data_type；只改变待审核目标的del_flag和del_reason，使用ES8实时版本及批量CAS；配置及路径复用项目资源。
