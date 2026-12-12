# kdb.retrieval.ingestion.conflict_models.ModelGateway.judge

## Signature

`ModelGateway.judge(self, current, candidate)`

## Inputs

`current` 与 `candidate` 为两条知识；LLM仅接收各自的 `title` 和 `content`。来源对话、文件名、`ext_info`、入库时间及其他元数据不参与条目关系判定，不用于补全正文缺失的主体、条件或版本。

## Outputs

直接LLM返回关系、理由及两侧标题/正文原文证据。reason用一句短句说明关键判定依据，提示尽量不超过40字（不做硬截断或长度拒绝），不要求“共同事实／当前独有／候选独有”固定栏目或先理由后关系的输出顺序；现有关系、证据字段及校验不变。元数据变化不改变模型请求中的比较文本；信息不足时保留different/uncertain的语义边界，不能依靠来源关联推断完整重复。错误不能算作无重复或完成。

与judge_many共用判定规则：先识别具体业务对象、问题/动作与结论；表面共同点不构成overlap。duplicate要求完整问答双向可替换；overlap须有同一个具体业务事实和额外信息。冲突版本确认只用于conflict。证据输出规则明确区分different与其余关系，uncertain无法引用时须给出空evidence对象。

非different输出增加完整JSON格式示例，明确duplicate也必须返回reason和evidence；仅指导输出格式，不新增字段或改变分类规则。

## SQL / ES

无SQL或ES读写；通过配置的LLM客户端发出只含知识文本的比较请求，累计供应商usage。

## Source

`src/kdb/retrieval/ingestion/conflict_models.py`

## Current behavior

显式gte重排/直接LLM；长文本按UTF8字节保守分块，累计实测usage。不能把重排分数当重复概率；政策条件不全不得自动覆盖。
