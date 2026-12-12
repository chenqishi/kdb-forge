# kdb.retrieval.ingestion.conflict_models.ModelGateway.judge_many

## Signature

`ModelGateway.judge_many(self, current, candidates)`

## Inputs

同一index同类型候选；模型只接收title/content。

## Outputs

默认20候选一次LLM判断，返回按输入顺序的判定或异常；短编号关联完整性和字段类型严格校验。先比较具体业务对象、问题/动作与结论，仅主题、词语、渠道或泛化步骤相同判different。duplicate须问答全部有效信息双向可替换；overlap须指出双方共同表达的具体事实及额外信息。单条和批量共用分类与证据字段规则，uncertain无引文必须显式输出evidence={}，不能把格式错误填成different。usage包含失败及重试token。显式candidate_batch_size=60配合batch_max_tokens=16384可发送60候选，仍受完整输入字节限制。

非different项的reason用一句短句说明关键判定依据，提示尽量不超过40字（不做硬截断或长度拒绝），不再要求“共同事实／当前独有／候选独有”固定栏目，也不限制理由与关系的字段顺序；分类规则、原文证据及校验保持不变。不同办事目标优先判different，不把业务对象差异当作附加信息归入overlap。证据每侧只能引用该侧title或content单一字段的连续原文，不拼接字段。批量传输将共享current放在候选列表之后，字段及外部结果schema保持不变。

非different输出增加完整JSON格式示例，明确duplicate也必须返回reason和evidence；仅指导输出格式，不新增字段或改变分类规则。

## SQL / ES

无数据库访问；按调用方显式模型配置发出请求，不存取凭据。

## Source

`src/kdb/retrieval/ingestion/conflict_models.py`
