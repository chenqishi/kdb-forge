# load_scenario_catalog

读取资源 wayfair_scenarios.json 的维度及规范标签、别名。返回按标签索引的短语列表。无 SQL。

可按维度 ID 只取该组标签，用于识别问句中所问的费用项目并保留该项目名称。
