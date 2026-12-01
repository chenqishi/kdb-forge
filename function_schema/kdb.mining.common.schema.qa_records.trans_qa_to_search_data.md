# trans_qa_to_search_data

## Inputs

接受 QA 候选、可选平台、来源类型、类目、任务 ID 和多模态映射。

## Outputs

返回单条搜索记录，保留问答、质量与审核信息、类目、来源和多模态内容。Wayfair 有文件和引文的文档问答在生成端确认 scope_free_question_verified 后保留一个与主问不同的短同义问，写入 ext_info.scope_free_question 和 indexes。通用 QA 也将短问写入 synonyms_title。有场景的 QA（包括本体尚未收录、原文有明确条件的条目，标记 scope_qualified）让短问参加候选召回，保持完整主问参与最终相似度计算。原文条件保存在 ext_info.wayfair_source_conditions，用于相似条目的场景比较。scenario_tags、source_quote、from_file_name、from_page 随同一条记录保存。旧候选可不提供短问。

## SQL

无直接 SQL 读写。
