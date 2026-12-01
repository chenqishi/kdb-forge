# annotate_scenarios

给本页组经核实的 QA 添加 scenario_tags、wayfair_source_conditions、有适用范围时的 scope_qualified 和至多一个 synonyms_title。由原抽取模型补回缺失的元数据，同题不同来源不在同一复核批次。失败时尝试从问句改写短问并保留已知适用条件。原始问答、文件、页码和引文保留。无 SQL。
