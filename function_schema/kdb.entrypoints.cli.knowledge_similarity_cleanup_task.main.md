# kdb.entrypoints.cli.knowledge_similarity_cleanup_task.main

## Inputs / Outputs

沿用任务子进程参数script-dir/task-id/task-info，调用run_task并输出JSON；complete退出0，失败退出1。

## SQL / ES

不直接读写SQL。知识限定同index及同data_type；只改变待审核目标的del_flag和del_reason，使用ES8实时版本及批量CAS；配置及路径复用项目资源。
