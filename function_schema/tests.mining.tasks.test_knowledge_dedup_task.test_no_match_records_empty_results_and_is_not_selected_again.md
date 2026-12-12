# tests.mining.tasks.test_knowledge_dedup_task.test_no_match_records_empty_results_and_is_not_selected_again

## Signature

`test_no_match_records_empty_results_and_is_not_selected_again(task_environment, tmp_path)`

## Inputs

模型返回different后重跑。

## Outputs

写空similarity_info与完成状态，下次默认选取为0，不重复消耗模型。

## SQL / ES

只替换外部边界，使用内存夹具；不访问生产SQL/ES/模型，不启动真实进程。

## Source

`tests/mining/tasks/test_knowledge_dedup_task.py`

