# kdb.retrieval.ingestion.similarity_cleanup.plan_cleanup

## Inputs / Outputs

默认扫描待审范围。显式 source_rows 只以这批记录为起点，空迭代器生成空计划。读取直接关联目标，构建直接无向关系，排除已删/驳回/异类型/不在待审质量范围的目标；优先保留已审核，再按时间选待审，每条删除都直接关联最终保留项，不做连通分量强制合并。返回actions、紧凑快照、统计及跳过明细；不写ES、不调用模型。

## SQL / ES

不直接读写SQL。知识限定同index及同data_type；只改变待审核目标的del_flag和del_reason，使用ES8实时版本及批量CAS；配置及路径复用项目资源。
