# add_quality_info_to_qa_json

输入为文档抽取的 QA 列表以及具有 `request_dify` 方法的质检客户端。按现有流程去重、评估及分组，输出含 `high` 与 `mid` 的结果，保留每条 QA 的原文、来源和短问。Wayfair 文档中，模型指向其他场景、越界或尚未评估条目的重复标记会撤回；其它质量标签保留。无 SQL。
