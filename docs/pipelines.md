# 挖掘管道与任务队列

五条挖掘管道的业务实现分别归入 document、web、chat；增量知识去重复用同一任务系统。各类型通过工程入口启动，使用当前解释器和明确的运行目录：

| `task_type` | 模块 |
|---|---|
| `document_qa_mining` | `kdb.entrypoints.cli.mining.document_qa` |
| `document_qa_segment_mining` | `kdb.entrypoints.cli.mining.document_qa_segment` |
| `chat_qa_mining` | `kdb.entrypoints.cli.mining.chat_qa` |
| `html_qa_segment_mining` | `kdb.entrypoints.cli.mining.html_qa_segment` |
| `excel_qa_segment_upload` | `kdb.entrypoints.cli.mining.excel_qa_segment_upload` |
| `knowledge_dedup` | `kdb.entrypoints.cli.knowledge_dedup_task` |
| `knowledge_similarity_cleanup` | `kdb.entrypoints.cli.knowledge_similarity_cleanup_task` |

```bash
python -m kdb.entrypoints.cli.mining.document_qa_segment --script-dir "$PWD" --task-id TASK_ID --task-info '{"files":[],"index_name":"dedicated_test_index"}'
python -m kdb.mining.tasks.submission.local_batch --tasks-file /absolute/path/to/tasks.json --workers 3
```

示例展示参数形式，空文件列表不会产生有效任务。真实 `task_info` 应来自调用方或已有数据，不能猜测字段格式。配置、输入、任务状态与输出均按实际运行目录解析；本地批量入口可使用 `KDB_PYTHON` 覆盖解释器。管道会调用真实 SQL、模型、抓取、对象存储和 ES，不能直接运行当离线 smoke。

## HTTP 任务队列

`off_task` 的 `POST /start_task` 接收 `task_type` 和 `task_info`，先写 SQL 任务记录再入队，立即返回 `task_id` 与队列/资源占用状态。`GET|POST /task_info` 查询，`POST /stop_task` 停止，`POST /restart_task` 重新排队，`GET /health` 返回队列和资源信息。`POST /task_access` 支持 `document_qa_segment_mining` 的原成本估算和 `knowledge_dedup` 的选取/Token估算。

`knowledge_dedup` 只需必填 `task_info.client`，默认处理对应index中待审、high、ChatQA且没有相似结果的QA，丢弃较新的完整重复项。范围、策略、Token及执行产物说明见[知识去重任务](knowledge_dedup.md#任务类型-knowledge_dedup)。它复用原队列/状态表；去重算法仍归 `retrieval/ingestion`，任务控制器经检索桥调用。

该任务的`batch_size=100`控制读取知识，`candidate_batch_size=20`控制每次LLM候选判断，`record_concurrency=4`控制同时分析的知识数（范围1..4）；写入顺序执行，SQL进度按30秒有完成活动时限频发布。主题规则先于重排执行，候选响应省略无用向量。快速入库、离线任务/CLI、Agent比较和文档名判断复用同一批量传输；格式错误有限重试，未通过验证不能完成检查或自动删除。任务结果含CPU时间、平均CPU核心占用和峰值RSS。

`config/task_resource_config.json` 可设置 `max_total_concurrency` 与 `task_resource_usage`。运行中各任务的资源权重总和不得超出上限，任务结束、失败或停止后释放资源。缺配置的任务权重为 1。资源文件加载可能覆盖 `--max-concurrency`，以实际生效配置为准。

队列位于内存，服务重启不会自动恢复待执行条目；SQL 记录保存状态，不等同完整队列持久化。任务 ID 包含生成时刻，不承诺相同请求自动去重。重启或重提任务前应核对原任务、子进程和产物状态。

## 阶段与具体开关

文档与 HTML 的 QA/segment 管道依次执行解析或抓取、多模态处理、翻译、QA 生成、质量处理、格式转换、QA 插入、段落生成及段落插入。Excel 上传按表头/样本识别后选择标准 QA、列映射或非结构化文档处理分支。各阶段通过任务目录中的 JSON/JSONL 文件交接，实际阶段顺序由相应控制器的 `run_all_stages` 定义。

`document_qa_segment` 与 `html_qa_segment` 的 `task_info` 支持以下开关：

| 字段 | 缺省值与实际行为 |
|---|---|
| `enable_context_enrichment` | `false`；启用后执行业务上下文构建及通用质量后处理阶段 |
| `enable_chat_query_context` | `false`；是否将聊天问题意图加入业务上下文 |
| `enable_web_context` | `false`；是否启用外部网页上下文 |
| `llm_backend` | `dify`；向生成阶段传递后端选择 |
| `review_only` | `false`；为 true 时从执行计划中去掉 QA/段落 ES 插入阶段，仍产生中间/审核文件 |

业务上下文构建与通用质量后处理失败时，这两条管道会沿现有逻辑降级跳过，不能将启用开关视为完整质量验收。其他管道及直接入库 API 各自保留原有参数、默认索引与处理规则。

Wayfair 文档上传和重新生成根据映射首列客户名自动加载 `resources/prompts/mining/document_qa/wayfair.md`，不依赖业务上下文开关。QA 的来源引文必须能在当页组定位，列出的限定词同时进入题目和答案；首次不合格的候选会重抽。已知运费条款同时匹配正文及邻近场景时还要验证独立问答，漏掉时从同一小节直接提取当前原句，并附上在前文核实过的范围。个别页组经复核仍没有可靠问答时记录页码和候选，继续处理其他页。

Wayfair 的[文档场景词表](../resources/prompts/mining/document_qa/wayfair_scenarios.json)来自近期用户问法和文档中需要区分的例外。词表提供规范称呼，业务答案和限定条件依旧需要文档依据。通用知识用空标签，适用条件可以跨维度。去掉场景后的短问保存在同一条记录的 `ext_info.scope_free_question` 和 `indexes`。原文有限定时（含词表未收录的条件），短问用来找回候选，最终标题相似度使用带限定的主问。通用知识的短问同时写入 `synonyms_title`。 文档批内去重、质量分组和启用的库内相似检查会比较原文条件和场景标签，防止不同国家或履约方式的规则被判为重复。小包和大包运输政策还会按引文位置读取最近的适用小节，遇到下一节会重新判定范围。

聊天 QA 的本地抽取/质量模块从 `resources/prompts/mining/chat_qa_extract/` 读取通用模板及匹配 client 的模板；模板选择、答案来源处理和字段格式分别以 `kdb.mining.chat.generation.extractor`、`kdb.mining.common.quality`、`kdb.mining.chat.generation.batch` 及其函数契约为准。

每个 `chat_qa_mining` 任务上传本批高质量且质量审核为 accept 的 QA，随后立即进入 `similarity_cleanup` 阶段。它按本任务 ID 选取待审 QA，在同一索引召回 QA 并批量判定。对于 duplicate、overlap、conflict 的直接关系，优先保留审核通过项，其次保留较新的待审项，软删除其余待审项。任务结果中的 `insert_stats.similarity_cleanup` 给出选取、检查、复用及软删除数。批次为空直接完成，原任务重试从上传或清理检查点续跑。

## 定时入口

定时接线位于 `kdb.entrypoints.scheduled`，业务实现位于 mining/tasks、mining/chat/reports 与 retrieval/maintenance，由 `scripts/scheduled/` 启动；主要入口为 `chat_mining.sh`、`auto_audit_all_indexes.sh`、`chat_learning_report.sh`。脚本保留锁、日志、水位和退出码语义，真实运行前配置解释器与当前运行资源。修改代码不会自动注册 cron 或启动任务。

知识去重使用 `knowledge_dedup.sh`，由 `mining/tasks/submission/dedup_batch.py` 读取 MySQL `rufitai.rf_app_offline_task` 中启用的 client 配置，再依次提交现有 `knowledge_dedup` 任务。定时入口默认 `record_only`、候选60条一批、知识并发4；手动接口的默认策略保持原值。配置、重复提交保护及恢复规则见[定时去重](knowledge_dedup.md#mysql-定时去重)。

文档QA和QA+Segment任务支持默认关闭的 `task_info.document_dedup`：解析后检测、可选跳过新文档，或新知识入库验证后精确替换旧文档快照。参数与动作见[文档去重流程](knowledge_dedup.md#文档流程)；普通任务默认和ChatQA入库更新开关保持原值。

待审核相似项整理使用`knowledge_similarity_cleanup`，只消费已有三类关系，默认审核通过优先、否则保留最新待审项；同范围与knowledge_dedup互斥。接口和恢复语义见[整理任务](knowledge_dedup.md#待审核相似知识整理)。

审核页的 `keep_preferred` 通过检索端提交此任务。`reject_marked` 由检索端在请求内直接软删除自身带标记的待审知识。[接口返回](api.md#待审核相似项批量处理)
