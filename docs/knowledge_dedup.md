# 知识去重与冲突检查

实现分为快速检查、离线增量检查、文档检查和 Agent 工具四层。所有知识比较限定一个明确 index，QA 与 QA 比、Segment 与 Segment 比；不限制 platform，也不以消息 ID 作为内容判重标准。

## 四层入口

| 层级 | 已实现入口 | 行为 |
|---|---|---|
| 快速 | 原 `find_duplicates` / 单条与批量入库调用链 | 保留少量候选及原向量阈值；补充归一化文本相等；可选判断直接请求 LLM，不再请求 Dify |
| 离线 | `task_type=knowledge_dedup`；独立CLI `python -m kdb.entrypoints.cli.knowledge_dedup knowledge` | 指定增量范围 → 文本/向量各召回60条 → RRF融合保留Top60 → 本地主题预筛 → gte重排及分数过滤 → 批量LLM及证据校验 → 顺序记录/处理 |
| 文档 | 同一 CLI 的 `document`；文档 QA、QA+Segment 管道的可选参数 | 主体名称 LLM 判断，或450字抽样的同文档 Segment 覆盖率>=70%；任一命中即可 |
| Agent harness | 原检索服务 `/knowledge_dedup/mcp`，默认不挂载 | 六个工具及 [skill](../resources/skills/knowledge-dedup/SKILL.md)，供既有 sell_agents skill_agent 组织多轮检索、处理与交互；没有新增 Agent |

原有单条/ChatQA/批量调用的 `is_update_data` 默认值不在本次修改范围内。快速层只有配置为需要 LLM 的调用才请求模型；原 Dify 配置的 key 不再用作 LLM key，需配置下述直接模型或既有显式 LLM 插件。

离线召回复用原 `search_data`，以同一份标题与正文分别发起纯文本、纯向量查询，embedding只计算一次。每路保留最多 `limit` 个有效候选（默认60，查询多取1条以排除自身），同一知识合并后按等权RRF `Σ 1/(60+rank)` 排序，同分按知识ID排序，最终最多 `limit` 条进入重排。两路原始分数尺度不同，不直接相加，也不作为重复判定依据。ES候选限同index、同类型、未删除，且满足“已审核（audit_result为0/1/2，包含不通过）或高质量（quality_level=high）”；条件在文本和KNN取TopN前生效，不限platform、来源或行业。两路通过内部选项 `score_filters=False` 将资格条件放入bool.filter，只限制可选范围，不因同时已审核且高质量而加分；其他检索调用的默认行为不变。任一路失败均明确报错，不能将部分召回标为检查完成。

文档内容检查与leader召回工具共用这一召回入口；文档仍只比较Segment。快速在线查重保留原策略。召回方式与知识来源无关，不要求来自对话。已完成记录需要通过 `--include-checked` 显式选择范围重跑，以使用新的召回策略。

候选响应通过ES的source_excludes省略title_embedding、content_embedding、indexes.embedding及image_indexes.embedding；仅减少返回字段，ES内部仍使用向量计算，文本/KNN查询和RRF排序不变。正文、标签、审核等元数据继续返回。当前知识的“标题+正文”查询向量仍按原方式生成，不改用标题或正文的独立向量。

## 模型及结果

模型配置模板：[knowledge_dedup.json.example](../config/knowledge_dedup.json.example)。填好独立有效配置后，用 `--config` 或 `KDB_DEDUP_CONFIG` 指定。密钥可由 `api_key_env` 引用环境变量。`llm` 不配置 endpoint 时使用项目已有 `KDB_LLM_CLIENT_PATH` / `KDB_LLM_CONFIG` 插件；缺配置时明确失败，不返回“无重复”。快速层的原 similarity 配置新增 `llm: {endpoint, api_key, model}`，或使用同一显式插件。

当前模板使用阿里兼容接口的`deepseek-v4.1-flash`，显式`enable_thinking=false`。直接HTTP请求原样传递该开关，未配置时不发送；通过sell_agents插件调用时，渠道别名为`aliyun/deepseek-v4.1-flash`，思考参数由插件配置管理。模型切换及理由文案精简不改变知识结果字段名，`similarity_info`、`dedup_check`及关系中的`reason`、`evidence`继续保留。

候选判断统一使用批量请求。默认 `llm.candidate_batch_size=20`，60个通过过滤的候选通常需要3次请求；`batch_max_input_bytes=48000` 限制完整提示词和输入的UTF-8字节，`batch_max_tokens=6000` 是独立的批量输出预算，保留 `max_tokens=1500` 供单条兼容接口和冲突修订使用。长输入或较小输出预算会拆成更小批次，不截断知识；单条超过输入预算明确失败。在线快速层先跑原字符/向量规则，只将需要LLM的候选合并发送；文档名比较也按同一机制分批。重排本来就按输入预算分批；冲突正文修订继续按已确认关系分别执行，以保留各自的写入前置检查。

试运行60候选整批时，任务参数设置`candidate_batch_size=60`，对应模型配置设置`llm.batch_max_tokens=16384`（供应商须支持）；仅改条数而保留6000输出预算，实际上每批最多22条。输入超过48000字节仍会拆批，不以截断知识换取单次请求。读取批大小`batch_size`保持独立。

阿里非思考配置模板使用60候选、`batch_max_input_bytes=1000000`、`batch_max_tokens=131072`及`retry_whole_batch=true`，放宽单次预算并在格式错误时完整重试原批次一次，不把失败项拆成较小批次。输出预算上限已支持131072，实际Token仍按供应商响应累计。任务入口需要同时显式传`candidate_batch_size=60`，其默认值仍为20。

模型返回 `{"results":[{"candidate_id":"c0","relation":"different"}]}`。短编号只在本次模型请求中对应候选，返回顺序可以变化，不参与内容去重。解析严格检查JSON、终止原因、编号覆盖、重复/越界编号、关系枚举及字段类型；不会截取第一个JSON对象、补造缺项或把失败补成different。单层JSON代码围栏允许；空白、Extra data、重复对象键、非标准常量和截断拒绝。

默认漏项或字段类型错误只补判失败项，整批格式错误最多拆半补判一轮；`retry_whole_batch=true`则完整重试原批次一次。每个候选最多请求两次。补判附带简短格式错误信息，仍失败的知识标failed，保留重试资格，不能执行自动删除。证据格式正确但缺少有效原文时沿用原逻辑降为uncertain；不视为已确认重复。`usage.llm.calls` 是实际请求批次数，含重试；`retries`、`failed_batches` 在发生时记录次数，成功和失败响应的供应商Token都累计。JSON模式不能替代上述校验，效果与格式必须分别验证。

重排默认 `gte-rerank-v2`（北京接口），以真实相关性分数筛选，不解释为重复概率。初始阈值0.1、至少1个共享主题词；可配置阈值、0/1/2个共享词及同义词映射。此值是保守起点，需按业务样本继续校准。主题词门槛仍可能漏掉完全换词的表达，Agent可放宽到0并做下一轮判断。长文本分块、请求按UTF-8字节上界分批，最终取对应候选的最高片段相关性；不丢弃超长部分。供应商限制及字段见[官方重排接口](https://www.alibabacloud.com/help/en/model-studio/text-rerank-api)。

主题词由[两级行业词表](../resources/knowledge_dedup/topic_vocabulary.json)管理，字段为`version`、`generic_terms`、`industries[].{level1,level2,terms}`，每词含`term`与`aliases`。初始分组为跨境/平台（Wayfair、Mercado及已有案例中的Bol、Lowe's、Joom）和跨境/支付（Payoneer）。行业只是管理分类；所有知识可用全行业词，既不按client选择词表，也不按行业过滤候选，不自动给知识写入行业。资源通过既有resource_path读取，进程首次使用时缓存，新任务进程读取更新后的词表；当前没有新增管理HTTP接口或SQL表。

便宜的同类型/自身/主题规则先执行，只将通过项发送到重排服务，再按实际相关性分数过滤。若全部被本地规则排除，则不调用重排或LLM。candidate_count仍统计原始有效候选，filtered_count统计两层过滤；filter_details中本地预筛项的relevance_score为null，表示尚未计算，不能显示成0分。进入similarity_info的关系仍带实际重排分数，字段和关系含义保持不变。

初筛复用已有`keywords`、`tags`、`topics`、`ext_info.topics`，结合标题/正文分词；先归一品牌别名（例如Lowes与Lowe's），通用词（例如条约、要求、平台）不计为共享主题词。词表之外的业务词仍可参与，不把初始词表当白名单；共享同一行业本身不算命中。当前知识每轮比较只提取一次主题词，不逐候选重复提取，不额外调用模型生成标签。分组调整不改变词的可用范围；别名、通用词修改会影响初筛，须回放已确认重复案例。共享业务词仅允许进入LLM判断，不证明重复或overlap。

关系分类如下：

| relation | 含义和处理 |
|---|---|
| duplicate | 完整语义等价，可按保留策略处理 |
| overlap | 包含关系或部分重叠，保留独立信息，第一版只记录 |
| conflict | 同一适用条件/时段下不能同时成立，允许修订旧知识 |
| different | 未发现重复或冲突，也可能同主题；不写入 `similarity_info` |
| uncertain | 证据或条件不充分，只记录，不能自动改写/删除 |

条目级重复/冲突判定仅依据知识本身的 `title` 和 `content`，LLM请求不携带 `ext_info`、来源对话、文件名或入库时间；效果评估使用相同口径，不用来源补全缺失的主体、条件或版本。时间等元数据仍可用于增量选取和保留新旧策略，文档级名称判断继续使用指定文档名。

单条和批量共用判定提示词：先识别具体业务对象、问题/动作与结论，只有平台、主题、渠道、词语或泛化操作相同判different，不默认归入overlap。duplicate要求问题与全部有效答案信息双向可替换，不能遗漏处理建议、材料示例、数值、例外或限制。overlap必须指出双方共同表达的完整具体事实以及一方的额外信息；不同业务对象上措辞相同的要求不构成共同事实。uncertain仅用于已经定位具体潜在重复/矛盾但缺失关键内容的情况，无原文证据时必须显式输出空evidence对象。冲突另做政策版本确认。提示词是模型决策约束，引用校验不证明语义等价，仍须真实模型案例验证。

非different关系的reason用一句短句说明最关键的判定依据，提示尽量不超过40字（不做硬截断或长度拒绝）；不再要求“共同事实／当前独有／候选独有”固定栏目，也不规定理由与关系的字段输出顺序。判定标准及evidence原文引证校验保持不变。批量输入将唯一共享current放在候选列表之后；候选条件不能补入当前知识。证据每侧从title或content中的一个字段逐字复制，不拼接问题和答案。沟通措辞不改变业务规则时可忽略，材料示例及处理指导必须保留。这些调整不增删对外schema字段。

输出格式包含非different项的完整JSON示例，避免模型将仅含relation的different示例套用到duplicate；格式错误反馈带具体candidate_id，方便整批重试时定位缺失字段。

`evidence.current` 与 `evidence.related` 是模型从两侧标题/正文抽取的连续原文。代码逐字验证，不通过就降为 uncertain。政策、物流限制、资格及入驻流程等冲突，还要求两侧存在相同的明确生效时间/版本原文；入库时间或“目前”不能证明这一点。知识本身缺失必要条件时保留uncertain，不能把相反说法直接当作可自动覆盖的冲突。

每条记录的 `similarity_info` 是JSON列表，含 `related_id`、`related_data_type`、`relation`、`relevance_score`、`reason`、`evidence`、`shared_topics`。新轮次更新已判断候选、保留本轮未涉及的关系。`dedup_check` 保存状态、内容指纹、时间、策略及阈值；指纹仅用于内容变化后的重检和并发保护，不参与内容去重。

结果标记使用 `refresh=false`：收到ES写入确认即继续，journal及CAS保护保留；每个 `DedupJob.run` 批次结束统一刷新当前index，使已完成标记可搜索。任务按读取批次调用run，独立CLI及leader工具也确认结果可见后再返回；刷新失败不能报告完成。软删除或正文修订使用 `refresh=true` 立即刷新受影响分片，避免后续召回使用旧内容。两种写入都不用 `wait_for`，也不修改索引的定时刷新间隔。进程意外中断时，已确认写入仍由ES定时刷新生效。

`complete`表示本次限定候选范围检查成功，不代表整个索引绝无重复。`partial`是Agent显式候选检查，`pending`是正文修订后需要重检，`failed`会在下次增量中重新选取。待审使用现有 `audit_result=-1`；ES候选要求已审核（0/1/2）或高质量。

新索引的这两个字段是仅保留 `_source` 的object。存量严格 mapping 索引需预先添加相同字段；[mapping片段](../resources/knowledge_dedup/es_mapping.json)供部署使用，不对既有同名字段强制改类型。

## 任务类型 knowledge_dedup

通过原任务服务 `POST /start_task` 启动，最小请求如下：

```json
{"task_type":"knowledge_dedup","task_info":{"client":"payoneer_olive"}}
```

`client` 必填；默认index与client相同。启动时校验并持久化完整参数，复用原队列、资源权重（缺省1）、SQL任务记录、进程监控、查询与重启接口。不会另建任务表或新队列。

| task_info 参数 | 默认值及含义 |
|---|---|
| `client` / `index` | client必填；index默认client，必须是单个明确索引 |
| `data_type` | `qa`；可选 `segment`，两类分别启动任务 |
| `unaudited` | `true`，选取 `audit_result=-1`；false不限制审核 |
| `quality_level` | `high`；也可选mid/low，null不限制 |
| `from_type` | `chatqa`，映射为实际物理字段 `from_type=chat_auto`；可指定其他来源，null不限制 |
| `only_unchecked` | `true`：没有 `similarity_info` 或兼容旧拼写 `simility_info` 字段，且不是相同内容已完成的记录；false允许重跑 |
| `since` / `until` / `source_task_id` | 不限；按知识入库时间或来源任务筛选，无时区的时间按北京时间解释 |
| `policy` | `keep_old`；本任务中仅丢弃当前选中且比重复候选新的知识，候选不变，冲突只记录；可改为record_only，或显式keep_new使用原替换策略 |
| `dry_run` / `estimate_only` | 均为false；dry_run执行判断但不写知识，estimate_only只选取和估算、不调用模型 |
| `max_records` / `batch_size` | 默认处理全部符合条件的知识，每批100条；可显式限制条数及批大小（1..500），超出显式条数时返回selection_truncated |
| `candidate_batch_size` | 默认20（1..60），控制每次LLM请求最多判断的候选数；与读取知识的batch_size独立，输入/输出预算可进一步缩小 |
| `record_concurrency` | 默认4（1..4），控制同时分析的知识条数；每窗口最多该数量在途，写入及JSONL输出按输入顺序执行 |
| `limit` / `threshold` / `min_shared_topics` | 最终候选60、重排阈值0.1、共享主题词1；范围分别1..60、0..1、0..2 |
| `config_path` / `search_config_path` | 可指定模型/检索配置；模型配置默认取KDB_DEDUP_CONFIG，再取运行目录config/knowledge_dedup.json；相对路径以运行目录为基准 |
| `user` | 可选任务归属，沿用原任务记录字段 |

上述筛选限制待处理目标；ES召回候选覆盖同index、同类型、未删除且“已审核或高质量”的知识，不限制来源或行业。目标默认仍为未审核、高质量、chatqa且未处理；候选审核条件不改变目标选取。默认新旧按入库时间选择，同时间沿用ID稳定排序；已入库的“丢弃”为软删除 `del_flag=1`，有journal及CAS保护。默认任务不会顺带删除其他候选；overlap/uncertain不删除。缺少新旧判断时间、并发内容或审核变化时不会盲目删除。

并发只覆盖读取、召回和模型比较，使用线程及独立模型用量账本，不复制检索客户端或启动多份模型进程。主线程顺序应用结果、累加Token、落盘及发布进度。应用前再次核验选取快照；窗口中先前发生软删、插入、修订或可能部分写入的异常时，后续预计算结果重新读取并分析，不据旧结果继续删除。重算消耗也计入实际Token；summary.analysis_rechecks记录重算次数。含未入库记录的批次保留串行，以维持批内知识依赖。独立CLI可用--record-concurrency 1..4，默认1。

任务完成及失败报告增加performance：wall_seconds为实际时长，cpu_seconds为任务进程所有线程累计CPU时间，average_cpu_cores=CPU时间/实际时长，peak_rss_mb为Linux进程生命周期内存峰值。只代表本任务进程，不包含宿主机其他服务和远端ES/模型。并发默认值需用同一数据对照验证资源；1.5倍是性能验收目标，不是操作系统硬限制。

无重复也写入 `similarity_info=[]` 与完成状态，下次默认跳过。由于该object的mapping为enabled=false，是否存在字段在扫描返回的 `_source` 中判断，不用ES exists；空列表也视为已有结果。检查失败只记录failed状态，不新增相似结果字段，保留重试资格。选取后质量或来源发生变化也会跳过。

同一请求提交到 `POST /task_access` 可先获得范围和Token估算，不创建任务、不调用embedding/rerank/LLM。执行任务先将选取结果流式保存为快照，再分批处理；`/task_info` 的task_result返回selected_count、processed、failed、skipped、actions、relations、estimate、usage及产物路径。Token估算与供应商实际用量分开，不把Token写成积分；embedding无usage时明确未知。仅估算或零目标任务不调用模型。

`batch_size` 只控制读取与内存占用。结果继续逐条写入JSONL；SQL在有完成活动且距上次发布达到30秒时刷新，启动、结束和异常时强制回写，不按每条知识或每100条读取批次更新。单条长请求期间不会另起进度线程。停止接口等待进程退出后，将run_status和task_result.status=stopped在同一SQL更新提交，保留最后发布的计数；不依赖子进程finally，也不承诺强杀后未发布的用量可以恢复。

任务产物位于运行目录 `private/dedup/tasks/<task_id>/run-*/`，含selection.jsonl、results.jsonl、summary.json；journal在任务目录追加保存。重启保留旧产物，按当前条件重新选择；失败或需重检返回非零退出码并将原任务状态置为异常。已完成但无重复的记录不会反复处理。

任务服务需配置原SQL连接及有效的[模型配置](../config/knowledge_dedup.json.example)和检索配置；新增类型本身不会创建配置、启动任务或注册定时执行。直接进程入口为 `python -m kdb.entrypoints.cli.knowledge_dedup_task --script-dir /absolute/project --task-id TASK_ID --task-info '{"client":"payoneer_olive"}'`，通常由任务队列调用。

## 离线执行

```bash
# 先估算范围和token，不调用判定模型或写知识
python -m kdb.entrypoints.cli.knowledge_dedup knowledge \
  --index marsmind --data-type qa --since '2026-10-19 00:00:00' --unaudited \
  --config config/knowledge_dedup.json --estimate-only --output private/dedup/cost.json

# 默认只处理尚未完成检查或内容已改变的增量，只写结果
python -m kdb.entrypoints.cli.knowledge_dedup knowledge \
  --index marsmind --data-type qa --since '2026-10-19 00:00:00' --unaudited \
  --config config/knowledge_dedup.json --policy record_only --output private/dedup/check.jsonl

# 未入库知识：同类型JSONL，结果写回离线文件
python -m kdb.entrypoints.cli.knowledge_dedup knowledge \
  --index marsmind --data-type qa --input private/new-qa.jsonl \
  --config config/knowledge_dedup.json --policy keep_old --output private/dedup/new-check.jsonl
```

Segment换 `--data-type segment` 单独执行。可用 `--until`、`--task-id`、`--max-records`（默认500）控制范围；`--include-checked`用于策略/模型变化后主动重跑。`--dry-run`只产出报告。达到记录上限时 `selection_truncated=true`，达到候选上限会返回 `candidate_limit_reached`，都不能视作全量查完。

输出包含逐条报告、`.summary.json`，未入库输入另有全部带标记的 `.knowledge.jsonl` 及仅保留可入库项的 `.ready.jsonl`。失败退出码为2；正文已修订但仍需重检时状态partial、退出码3。无重复的记录也保存完成状态；失败不会保存成完成。

| policy | 动作 |
|---|---|
| record_only | 已入库只写关系和检查状态；未入库只写离线产物 |
| keep_new | 完整重复中保留入库时间较新的记录，其余软删 |
| keep_old | 完整重复中保留较旧记录；未入库新重复项标记skip |

时间相同用ID确定稳定保留顺序；存量没有入库时间时拒绝自动选择新旧。两种处理策略遇到确认冲突，均以较新知识修订较旧内容、重建文本向量并置为待审。若本次被选中的记录本身被修订，暂不沿旧结论删除重复项，标记pending等待下次重检。overlap和uncertain不自动处理。含多模态正文的冲突不自动改写，返回明确失败并保留原文，交给既有审核/多模态修改流程。

未入库文件默认不改变ES中的旧知识；实际插入并处理时显式加 `--insert-new`，先确认新知识写入成功再改旧记录。对已带完成标记的离线结果执行此步骤需加 `--include-checked`。不直接把带skip/failed项的完整 `.knowledge.jsonl` 作为入库文件。所有正文/软删修改先写本地journal，再使用ES版本条件更新；并发内容或审核状态变化会报错，不声称跨文档事务或自动回滚。

估算按文本长度、候选数和输出预算计算，有明确 `estimated=true`。实际LLM、rerank用量从供应商usage累计，失败调用若未返回usage会记 `unknown_usage_calls`；原embedding接口不返回token，会明确标为未知。不能把估算/未知用量当成已计费token。冲突改写产生的实际LLM用量计入汇总。

## 文档流程

在原文档任务的 `task_info` 中添加以下可选参数；省略时流程不变：

```json
{
  "document_dedup": {
    "enabled": true,
    "policy": "replace_old",
    "config_path": "config/knowledge_dedup.json",
    "seed": 0,
    "name_check": true,
    "content_check": true
  }
}
```

解析成功后检查，保留抽样偏移和seed方便复核。内容覆盖只把同一个 `ext_info.from_file_name` 的Segment匹配位置取并集，不能跨文件凑70%，不使用QA。匹配忽略空白和大小写，证据记录规范化片段及位置；连续匹配少于12字不计入，短文使用全文。

`record_only`写报告并继续；`skip_new`过滤重复文档后再生成；`replace_old`捕获旧文件全部QA/Segment快照，在新文档生成、入库完成并核对任务内新记录数量后，才精确软删旧ID。不会删除同文件名下本任务刚写入的ID。生成无内容、数量不足、并发修改或review_only时不能替换。没有新增状态表或独立任务类型。

也可独立执行 `... knowledge_dedup document --index ... --file-name ... --text-file ... --output ... --policy record_only`；解析后的页JSON增加 `--parsed-json`。CLI/工具直接指定 `replace_old` 会执行旧文档软删，不包含新文档生成；需要完整替换时使用文档管道。

## sell_agents 接入与权限

[harness配置](../config/knowledge_dedup_harness.json.example)默认 `enabled=false`。`KDB_DEDUP_HARNESS_CONFIG` 未设置或未启用时，原检索服务不挂载MCP端点。启用后每个Bearer token由服务端映射到 `is_admin=true`、`role=leader`及允许的具体indices；写操作另需 `allow_mutations=true`。工具参数不能覆盖身份。未授权请求不能列工具，Origin不在允许列表也会被拒绝。

[注册模板](../resources/knowledge_dedup/registration.example.json)沿用sell_agents的 `scope=admin_system`、`applicable_scopes=[role:leader]`，`default_enabled=0/status=0`保持未启用，工具 `user_visible=0`。部署时用既有管理方式注册skill及MCP工具，把真实服务地址和服务端授权token填入私有配置；本次不自动写sell_agents数据库，也不复制到其默认skills目录。

工具包括选取/估算、快速检查、召回、增量检查、指定候选精查及文档检查。默认工具检查使用dry_run；已授权任务可指定false。深挖由现有Agent自行改写query、调用recall和compare，按结果决定是否继续。工具为同步调用，大范围任务可提交原任务服务的knowledge_dedup类型、分小批或使用CLI；没有新增独立队列。交互模式通过既有会话下一轮继续；非交互模式失败直接说明原因。

## 验证

默认 `./run_offline_tests.sh -q` 包含新增测试。定向入口为 `tests/retrieval/test_*dedup*.py`、`test_conflict_*.py`、`tests/services/test_dedup_harness.py` 和 [任务测试](../tests/mining/tasks/test_knowledge_dedup_task.py)；覆盖分路召回、候选上限、范围隔离、模型错误、策略、任务参数与默认选取、失败重试、批量完整处理、进程启动、SQL状态、CLI和权限。另保留原入口/文档管道/架构及文档链接回归。

真实模型案例复核和生产ES写入验收是不同范围。现有Payoneer案例可离线载入，使用真实rerank/LLM检查，不对生产索引写入；原始案例、配置及日志不入Git。

通过既有sell_agents服务入口验证两个Agent模式的独立测试如下。它使用真实skill_agent路由/Agent/LLM，技能存储与知识库使用明确的内存夹具，不访问生产知识或写技能库：

```bash
PYTHONPATH="$PWD/src:/absolute/sell_agents" python tests/integrations/dedup/skill_agent_service.py \
  --llm-config /absolute/private/agent_service_config.json \
  --output private/dedup/skill-agent-eval.json
```

该独立测试会调用配置中的deepseek模型，不属于默认离线测试。非交互场景验证实际记录结果且不删改正文；交互场景验证缺少范围时等待用户、不调用知识工具。

## MySQL 定时去重

定时入口为 `scripts/scheduled/knowledge_dedup.sh`，调用 `kdb.entrypoints.scheduled.knowledge_dedup`。它从 `rufitai.rf_app_offline_task` 读取客户及参数，不读取 ChatQA 的 App 级开关，也不在文件中另存客户名单。

每个 client 配置若干行，`task_type=knowledge_dedup`、`user=NULL`、`del_flag=0`（历史NULL也有效），`item_key/item_value` 为参数。仅 `enable=1` 启用；同一客户同一键取最新id。多个已启用client指向同一index和知识类型时报告配置错误，避免使用不确定的处理策略。无效客户配置不影响其他有效客户执行。

| item_key | 默认或建议 item_value | 含义 |
|---|---|---|
| enable | 1 | 明确启用；未配置默认为关闭 |
| index | 与client相同 | 处理的知识库 |
| data_type | qa | QA与Segment分别处理 |
| unaudited | true | 只选未审核知识 |
| quality_level | high | 只选高质量知识 |
| from_type | chatqa | 提交时转换为已有chat_auto来源值 |
| only_unchecked | true | 只选没有相似结果且未完成检查的知识，失败可重试 |
| policy | record_only | 定时默认只写相似结果与检查标记，不软删除 |
| candidate_batch_size | 60 | 一次LLM请求最多60个候选 |
| record_concurrency | 4 | 单任务最多4条知识并行分析 |

其他参数沿用 `DedupTaskOptions`，如 `max_records`、`since`、`until`。数字和布尔值使用JSON格式，字符串直接填写，空值写`null`。默认不按“昨天”截断，积压及失败记录可以继续处理。候选资格、模型配置与知识字段均沿用现有去重任务。

```bash
# 只校验MySQL配置，不提交任务
python -m kdb.entrypoints.scheduled.knowledge_dedup --check
# 可选仅检查/运行MySQL已启用客户中的一个
python -m kdb.entrypoints.scheduled.knowledge_dedup --client payoneer --check
# cron示例：宿主机时区Asia/Shanghai，每日02:00
0 2 * * * /root/kdb-forge/scripts/scheduled/knowledge_dedup.sh
```

客户依次提交；默认每30秒查询一次 `/task_info`，单任务最多等待6小时。任务仍使用 `dops_task_kggen_info`，正常完成要求外层`run_status=3`且`task_result.status=complete`。已存在同index和data_type的排队/运行任务时接续跟踪，不重复启动；HTTP手动启动、重启也参与相同保护。提交响应丢失时先查SQL找回任务，不盲目重发POST。已确认失败的客户记录错误后继续其他客户；提交结果不确定或监控超时则停止本轮提交，保持服务中的任务原状。日志保存在 `log/dedup_schedule/`。

Shell文件锁防止同机调度脚本重入；服务提交锁的前提是当前单进程任务队列，不提供多服务实例的分布式互斥。恢复依据为SQL活动任务及ES增量检查标记，没有另外建立逐日执行状态表。任务已完成后重新运行脚本可能产生一次零选取任务；失败知识下次重新选取。服务异常中断留下的过期活动状态需要按原任务服务恢复流程处理，调度器不会擅自重置或删除。

验证入口：`tests/mining/tasks/test_dedup_schedule.py` 覆盖配置开关/类型、同库并发提交、既有任务接续、提交超时找回、串行客户、失败隔离、状态格式和只读检查；真实验收使用独立ES索引，分别验证首次处理、第二次零选取和失败后的重试。


## 待审核相似知识整理

ChatQA 挖掘在入库后立即对当前批次执行 `keep_preferred`。起点限定为本次任务写入的待审、高质量 QA，直接关联的旧 QA 也参与取舍。软删除记录的 `del_reason` 包含 ChatQA 任务 ID 和保留 ID，任务目录中的 `similarity_cleanup_journal.jsonl` 保存写入前快照。[ChatQA 流程](pipelines.md#阶段与具体开关)

审核页通过检索服务的 `POST /knowledge_similarity_cleanup` 选择 `cleanup_policy`。两种处理都使用已经保存的离线关系，仅接受 `duplicate`、`overlap`、`conflict`。每次处理一个索引和一种知识类型。

| 审核页请求 | 执行结果 |
| --- | --- |
| `{"client":"payoneer_olive","cleanup_policy":"keep_preferred"}` | 任务服务接单后立即返回 `data.task_id`。后台读取完整范围及单向关系，优先保留已审核通过的知识，其余按待审入库时间选取，按计划软删。 |
| `{"client":"payoneer_olive","cleanup_policy":"reject_marked"}` | 检索服务当场将自身带有效标记的待审记录软删除，返回扫描数、命中数及实际软删除数 `deleted`。 |

默认策略为 `keep_preferred`，默认质量为 high。`reject_marked` 默认覆盖全部质量。共同参数包括 `index`（默认 client）、`data_type`（默认 qa，可取 segment）、`quality_level`（显式 null 表示全部）、`relations`、`batch_size`、`dry_run`。保留策略的预览也提交为任务，直接软删除策略的预览同步返回 `matched_count` 和 `deleted=0`。检索服务从 `KDB_TASK_SERVICE_URL` 读取任务服务地址，默认 `http://127.0.0.1:6000`。

例如只有 B 的标记指向 A 时，`reject_marked` 只软删除 B。A 和 B 互相标记时，两条都会被软删除。这个策略检查当前记录的标记，与对方是否还在待审列表无关。使用 `similarity_info`，只有字段缺失时才读取历史字段 `simility_info`。无效 ID、自引用、跨类型及 uncertain/different 均跳过。写入 `del_flag=1` 和 `del_reason=similarity_cleanup:reject_marked`，保留审核状态、正文和关系。批量写入检查扫描时的 ES 版本，遇到并发审核或修改会跳过该条。成功后统一刷新一次，重复调用只处理仍待审且未删除的记录。

同步返回中 `status=complete` 表示处理完成，`partial` 表示有并发变化的记录被跳过。系统或逐条写入失败时返回 HTTP 500。`matched_count` 是命中标记的记录数，`deleted` 是 ES 已确认的软删除数，兼容字段 `rejected` 始终为 0。`skipped`、`failed` 和 `unconfirmed` 分别记录并发跳过、逐条失败和回执不确定的记录数。

### 保留优先项任务

`knowledge_similarity_cleanup` 消费已经保存的 `similarity_info`（仅新字段缺失时兼容历史 `simility_info`，新字段为空也不回退），不再次召回、不调用embedding、重排或LLM。通过原任务服务 `POST /start_task` 启动；`POST /task_access` 只读生成计划和零Token估算，`/task_info`、`/stop_task`、`/restart_task` 沿用原协议。

```json
{
  "task_type": "knowledge_similarity_cleanup",
  "task_info": {
    "client": "payoneer_olive",
    "data_type": "qa",
    "quality_level": "high",
    "relations": ["duplicate", "overlap", "conflict"],
    "keep_rule": "approved_then_newest",
    "dry_run": false
  }
}
```

client必填，index默认client，只允许单个明确索引；QA与Segment分别处理。默认读取未删除、`audit_result=-1`、high知识，不限制来源。quality_level可指定high/mid/low或null（不限质量）；batch_size默认200、范围1–500，仅控制读写批量；search_config_path可覆盖现有检索配置路径。relations只接受duplicate/overlap/conflict的非空子集，uncertain/different不能用于自动删除。空数组不参与；数组或成员结构不合法计入忽略数，不推测旧格式。字段只保存在_source，因此不用ES exists筛选。

先读取全范围及关系目标生成固定计划，再批量执行。单向与双向关系合并为直接无向关系；关联的待审知识即使自己没有相似字段也可参与。只保留同index、同类型、未删且审核通过（1/2）或满足待审质量范围的目标，已驳回0不作为保留依据。先保留审核通过的条目，再按入库时间由新到旧处理待审条目；时间相同时按ID固定排序。待审时间无效则跳过；已审核缺少时间仍可作为保留依据。每条删除项都直接关联一条最终保留项，不合并整个连通分量；已审核项不删除。保留下来的待审项不自动通过审核，overlap/conflict按所选保留规则取舍，不做答案合并或事实裁决。

例如A比B新、B比C新，只有A↔B和B↔C时保留A/C、删除B；若B最新且直接关联A/C，则可以保留B、删除A/C。不会因为一条关系将同组全部删除。若关系源现有dedup_check指纹与正文不符，忽略该源的过期关系；没有历史对方指纹的关系无法证明对方自判断后完全未变，本任务依照已有判断执行，不重新作语义验证。

执行前实时批量读取删除项及保留项，核对计划时的版本、正文指纹及审核/质量状态。变化或消失时跳过对应删除；目标写入使用ES的_seq_no/_primary_term条件，防止审核中途变化仍被删除。ES不提供跨文档事务，双方的复核与目标CAS不是一个跨文档原子操作。与knowledge_dedup共用同index/data_type任务提交互斥，前提仍是现有单进程任务服务。

只写del_flag=1及带task_id/retained_id的del_reason；正文、审核、similarity_info、dedup_check原样保留。写入前将所读删除前字段和计划写入journal并fsync；批量响应不确定时按精确操作标记实时核对，不盲目重发。每批结束refresh一次，不使用wait_for。重复执行依据当前状态重建计划；已删目标不再导致删除，旧run的计划、结果和journal保留，重启后的计数为本次run计数。外部强制中断后的未发布结果可通过journal及ES操作标记对账，不依赖finally恢复。

结果包括scanned_count、selected_count（参与有效关系的待审项）、planned_delete_count、retained_count（含已审核保留项）、processed（已处理删除计划项）、deleted、skipped、failed、关系计数及零Token用量。results给出每条删除对应的retained_id、relation、reason和实际状态，SQL最多返回前100条，并用results_truncated标明；完整计划与结果位于artifacts指定的任务产物。ignored_reference_count表示失效关联/过期来源等，不等同于执行失败。执行时变化导致跳过标记partial，run_status=1；实际写入失败标记failed。全部计划完成才返回complete/run_status=3。dry_run=true仅生成计划，deleted=0。

SQL按30秒限频发布，选取完成、结束和异常强制发布。业务规则位于retrieval/ingestion/similarity_cleanup，存储位于similarity_cleanup_store；任务控制器经唯一检索桥调用。回归入口为tests/retrieval/test_similarity_cleanup.py与tests/mining/tasks/test_similarity_cleanup_task.py。
