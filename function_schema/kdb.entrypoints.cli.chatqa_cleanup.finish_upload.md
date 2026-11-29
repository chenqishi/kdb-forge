# kdb.entrypoints.cli.chatqa_cleanup.finish_upload

## Inputs

ChatQA 入库统计文件、目标索引和来源任务 ID。统计文件需确认本任务本索引上传完毕，包含入库时使用的检索配置路径。

## Outputs

在统计文件写入 similarity_cleanup 摘要，返回是否完成；同一任务重试复用成功结果。异常记录失败原因。

## SQL / ES

无直接 SQL。使用同一索引连接，按需加载知识去重模型，委托 cleanup_chatqa_batch 按本批关系软删除。
