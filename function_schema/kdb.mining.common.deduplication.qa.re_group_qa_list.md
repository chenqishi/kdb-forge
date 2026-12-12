# re_group_qa_list

按文字相似度或已有组号对 QA 重分组，返回组号到 QA 列表的映射，并在 QA 写入 `re_gorup_index`。本次 Wayfair 文档 QA 的原文条件或场景标签不一致时，分到不同组。未使用此抽取规则的 QA 沿用原分组行为。无 SQL。
