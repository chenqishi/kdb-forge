# tests.retrieval.test_conflict_check.test_judge_uses_only_knowledge_text

## Signature

`test_judge_uses_only_knowledge_text(monkeypatch, kind)`

## Inputs

参数化QA/Segment，比较相同标题正文在无元数据及附带来源对话、文件名、时间、既往判断时的模型请求。仅替换外部HTTP边界。

## Outputs

验证真实LLM适配器序列化的请求只包含两侧title/content；添加来源和管理字段不会改变发送内容，也不会修改输入知识；usage正常累计。

## SQL / ES

无SQL或ES；HTTP使用明确测试响应，不访问真实模型。

## Source

`tests/retrieval/test_conflict_check.py`
