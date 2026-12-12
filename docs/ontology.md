# 代码库本体说明

既有能力的源码核对基线：`f7e7b2cf9bbfd82f6dae6d995b432c2c33b7133a`；业务本体能力及其接入关系补充核对至 `a84adf8`。业务金字塔按当前已实现能力组织；文档修订由 Git 历史记录，不代表重新完成了全部源码或真实环境验收。

这份本体描述 KDB Forge 的业务能力、实现模块、协作关系与维护边界。用途是从一个需求找到负责的代码，并判断修改会影响谁。对象保持在稳定的业务与模块层级；知识条目、客户、实际 index、普通字段和每个函数不逐个登记，知识数据增长不会扩大这份说明。

第一版使用这一份 Markdown 维护模型和代码链接。现有实现以源码为依据；接口、算法和参数细节继续由已有文档与函数契约维护。入库去重与冲突检查按下文列出的实际入口维护，模型效果和部署验收另行说明。

## 怎样读这个模型

平台入口为 [AGENTS.md](../AGENTS.md) 与 [CLAUDE.md](../CLAUDE.md)。先用任务关键词检索本体，读命中的能力/协作/回归行，再展开相关代码和契约；只有全面架构审查等确有需要的任务才全文读取。不要把本体、全部契约或历史报告预先自动导入上下文。

“知识入库”是业务能力，`retrieval/ingestion` 是实现模块，`POST /insert` 是提供该能力的工程入口。三者分别回答“做什么”“在哪里实现”“怎样被调用”，不能仅用目录名称代替业务含义。

本体只使用以下关系：

| 关系 | 含义与本项目示例 |
|---|---|
| 包含 | 业务归属：知识挖掘包含文档挖掘；不表示 Python import |
| 实现 | 能力到代码：知识入库由 `retrieval/ingestion` 实现 |
| 提供 | 入口到能力：检索 HTTP 服务提供查询、插入、更新与删除接口 |
| 调用 | 执行协作：入库检查调用查询；任务管理以子进程启动管道。需注明 Python 调用或子进程调用 |
| 约束 | 允许的职责与依赖方向：例如 `shared` 不导入业务域；不表示每个允许的依赖都已存在 |

下方能力表按业务域分组表达“包含”，代码列表达“实现”，边界说明表达“约束”；工程入口段表达“提供”，协作表表达“调用”。[架构图](Architecture_Overview_Diagram.md)展示整体依赖，[状态所有权](state_ownership.md)说明运行对象归谁持有。

## 总体业务金字塔

顶层业务目标是：**把多来源内容转化为可维护、可检索、可复用的业务知识，并管理其业务概念与规则定义。** 从目标向下逐层分解，最后映射到代码及契约。总体图见[业务主题框图](Architecture_Overview_Diagram.md#总体业务主题框图)。

| 层级 | 回答的问题 | 本项目的表达 |
|---|---|---|
| L0 业务目标 | 为什么建设这些能力 | 多来源知识的生产、维护、取用，以及业务概念与规则定义的管理 |
| L1 业务域及支撑主题 | 哪一类业务负责 | 知识生产；知识管理与取用；语言与内容支撑 |
| L2 业务能力 | 提供什么业务动作 | 来源挖掘、任务组织、质量处理；入库、维护、查询、本体管理；语言识别、对象访问 |
| L3 流程与规则 | 动作如何完成、受什么约束 | 任务阶段与质量规则；入库查重、查询整理；本体校验、版本和状态、作用域选取、模板克隆 |
| L4 实现及契约 | 代码在哪里、行为依据是什么 | 实现模块、HTTP/CLI 入口、函数与 SQL 契约、对应回归入口 |

业务主题与当前工程归属的对应关系如下。主题用于说明业务职责，代码目录仍沿用已有结构。

| 业务域及支撑主题 | 下属能力 | 现有实现归属 |
|---|---|---|
| 知识生产 | 文档、网页、对话知识提取，任务组织及质量处理 | `mining/document`、`web`、`chat`、`tasks`、`common` |
| 知识管理与取用 | 入库与更新、知识维护与纠错、查询与结果整理、业务本体管理 | `retrieval`；其中业务本体管理归 `retrieval/ontology` |
| 语言与内容支撑 | 语言识别、对象读取与上传 | `multilingual`、`shared/storage` |

多模态内容组装与展示归知识管理与取用；挖掘中的多模态处理归知识生产。数据库、模型客户端、配置等通用技术支撑在实现层登记。HTTP/CLI 是能力入口，函数是实现细节，都不单独提升为业务域。应用（APP）、客户、行业、全局是本体文档的适用作用域，另由选取规则处理。

### 业务本体管理的逐层展开

其业务归属为 **业务知识的生产与取用目标 → 知识管理与取用 → 业务本体管理**。管理对象是包含类、属性、关系、枚举、规则及术语的一套完整文档。下表补齐 L3 流程规则和 L4 实现依据；字段、SQL 和算法细节由[实现说明](business_ontology_implementation.md)与函数契约维护。

| 子能力 | 已实现的业务流程与规则 | 实现与契约依据 |
|---|---|---|
| 文档维护与查阅 | 创建、整篇替换、软删、列表及三种详情视图；更新采用版本条件，替换不能改变作用域 | [service.py](../src/kdb/retrieval/ontology/service.py)、[更新契约](../function_schema/kdb.retrieval.ontology.service.OntologyService.update_ontology.md) |
| 定义一致性校验 | 校验结构、大小、名称唯一性、字段组合与引用；通过后生成投影并写入 | [validation.py](../src/kdb/retrieval/ontology/validation.py)、[校验契约](../function_schema/kdb.retrieval.ontology.validation.validate_document.md) |
| 可用状态管理 | 插入/统一更新处理审核，启停与审核独立、均带版本；默认启用+未审核，正文修改默认重审；默认查询未删且审核通过，业务选取还须启用；所有未删行占业务键 | [更新与审核契约](../function_schema/kdb.retrieval.ontology.service.OntologyService.update_ontology.md)、[删除契约](../function_schema/kdb.retrieval.ontology.service.OntologyService.delete_ontology.md) |
| 按业务作用域取用 | 应用+客户+产品 → 应用+客户 → 客户+产品 → 客户 → 行业 → 全局，只选一篇启用、审核通过且未删除的文档，其他 APP 行不参与；日常精确查询优先用列表/详情，跨层回落慎重调用 | [选取契约](../function_schema/kdb.retrieval.ontology.service.OntologyService.select_ontology.md)、[接口规则](api.md#业务本体) |
| 模板复用 | 选取源文档、整篇复制、改目标作用域、重新校验；默认启用且待审，后续修改不自动传播 | [克隆 CLI](../src/kdb/entrypoints/cli/tools/ontology_clone.py)、[克隆契约](../function_schema/kdb.entrypoints.cli.tools.ontology_clone.main.md) |

当前接入入口为本体 HTTP 与克隆 CLI。现有挖掘、知识入库和查询流程尚未调用该服务把本体规则用于业务处理；本体中记录的 condition/effect 是规则定义，不是已经执行的规则引擎。因此总体图表达本体管理的业务归属，实际调用关系仍以协作表和工程依赖图为准。

## 业务能力与实现位置

下方按既有工程归属展开，以便定位源码。这里的“知识检索”对应上方“知识管理与取用”，也包含已有的知识写入、纠错和本体管理能力；“知识挖掘”对应“知识生产”。工程入口与运维工具另外组织。

### 知识检索

| 能力 | 职责 | 主要实现与边界 |
|---|---|---|
| 查询与结果整理 | 查找已有知识，单次检索可在原有条件上排除指定属性组合，支持多查询、分页、分数整理与聚合 | [search](../src/kdb/retrieval/search/)、[ranking.py](../src/kdb/retrieval/ranking.py)、[statistics.py](../src/kdb/retrieval/statistics.py)；请求和返回适配见 [HTTP 路由](../src/kdb/entrypoints/http/retrieval/routes.py) |
| 业务本体管理 | 维护业务概念与规则定义、逐条审核与用途/场景管理、按作用域取用、检索及复用模板 | [ontology](../src/kdb/retrieval/ontology/)；写入真值收拢至细粒度节点表 `dops_ontology_node`（1 行 = 1 节点，独立 `audit_status`/`usages`/`scenes`），旧表 `dops_ontology` 同事务汇总兼容；[实现说明](business_ontology_implementation.md) |
| 入库与更新 | 准备数据、生成入库 ID、检查重复、插入、更新和按 ID 删除 | [ingestion](../src/kdb/retrieval/ingestion/)承接四级去重/冲突；快速、离线、文档名比较共用批量模型传输，业务关系与证据校验仍归各流程；[categories](../src/kdb/retrieval/categories/)负责类目处理；通过同一个 [SearchDataInterface](../src/kdb/retrieval/application/search_index_data_interface.py)调用 |
| 多模态内容组装与展示 | 入库时将文本和附件地址拼成 content；查询时将内部地址占位符展开为带文件名的 URL | [presentation/multimodal.py](../src/kdb/retrieval/presentation/multimodal.py)；组装影响入库内容及后续内容向量生成，展示影响检索返回；关联调用见下方协作表 |
| 知识纠错 | 结合检索和模型执行已有知识修改流程 | [modification](../src/kdb/retrieval/modification/)；具体入口是否写入以 [API](api.md)和函数契约为准，不能作为普通只读查重调用 |
| 知识维护 | 按文件操作、审核、导出、修复和清理 | [file_operations.py](../src/kdb/retrieval/file_operations.py)、[maintenance](../src/kdb/retrieval/maintenance/)；保留各操作现有筛选、快照及软删/硬删语义 |
| 检索引擎与索引路由 | 连接后端，执行查询及写入，解析索引路由 | [engines](../src/kdb/retrieval/engines/)；项目声明的支持范围为 ES 8.17.x；[工厂](../src/kdb/retrieval/engines/factory.py)仍保留 ES7/OpenSearch provider 选择分支，不代表旧后端已完成兼容性验收；具体路由见 [ES8 说明](es8_retrieval.md) |

`application` 持有门面、服务运行对象和业务适配。拆分职责文件不创建第二套引擎、类目缓存或检索服务状态。

### 知识挖掘

| 能力 | 职责 | 主要实现与边界 |
|---|---|---|
| 任务管理 | 提交、排队、资源计数、SQL 状态、进程控制、估算与任务报表 | [tasks](../src/kdb/mining/tasks/)；调度来源管道及[知识去重任务](../src/kdb/mining/tasks/deduplication.py)，去重处理经检索桥复用检索域 |
| 文档挖掘 | 文档 QA、QA/段落以及 Excel 上传处理 | [document](../src/kdb/mining/document/)；控制器在 `pipelines`，阶段与执行在 `workflows`。Wayfair 文档的[抽取及原文校验](../src/kdb/mining/common/generation/document_scope.py)在生成阶段执行，按[文档场景词表](../resources/prompts/mining/document_qa/wayfair_scenarios.json)标注有来源支持的适用条件，并按[运输政策小节](../src/kdb/mining/common/generation/document_headings.py)确定引文适用的包裹类型，并按原页复查费用承担、定价责任和定义是否有独立问答。[文档答文](../src/kdb/mining/common/generation/document_answers.py)核对并保留原语言完整条款。文档去重与质量分组共用[场景比较](../src/kdb/shared/similarity/document_scope.py) |
| 网页挖掘 | 网页抓取、内容处理及 QA/段落生成 | [web](../src/kdb/mining/web/)；保留网页专属抓取及调度规则 |
| 对话挖掘 | 对话读取、清洗、身份处理、抽取、质量处理、问题复盘及报表 | [chat](../src/kdb/mining/chat/)；对话专属数据和 Prompt 选择归本域 |
| 挖掘公共能力 | 跨来源使用的质量、批内去重、schema 转换、解析切分、翻译、生成与运行辅助 | [common](../src/kdb/mining/common/)；[quality](../src/kdb/mining/common/quality/)、[deduplication](../src/kdb/mining/common/deduplication/)、[schema](../src/kdb/mining/common/schema/)各自负责其处理步骤；[llm](../src/kdb/mining/common/llm/)承接共用 Prompt 加载、模型调用与输出清理 |

五条管道的任务类型、阶段和开关统一见[挖掘与任务队列](pipelines.md)。`common` 服务于挖掘域；跨业务的基础能力才归顶层 `shared`。挖掘结果内部去重与对 ES 存量知识的入库查重分别归 `mining/common/deduplication` 和 `retrieval/ingestion`，不能因名称接近就直接合并。

挖掘公共能力还包含 [context](../src/kdb/mining/common/context/) 的业务上下文与回答查找、[multimodal](../src/kdb/mining/common/multimodal/) 的图片等多模态处理，以及 [ingestion/deleted_sources.py](../src/kdb/mining/common/ingestion/deleted_sources.py) 的已下架来源过滤工具。这里的 ingestion 不负责最终 ES 写入，multimodal 也不同于检索侧的 content 组装和 URL 展示。[exports](../src/kdb/mining/common/exports/)保留 Dify 数据集导出工具；本次静态搜索未发现核心入口或管道引用，不将其列为默认执行阶段，外部调用情况未核实。

### 多语言与公共模块

| 能力 | 职责 | 主要实现与边界 |
|---|---|---|
| 多语言识别 | 语言规则、模型加载、识别和标签转换 | [multilingual](../src/kdb/multilingual/)；运行模型由该域持有；挖掘翻译流程仍属于 `mining/common/translation` |
| 对象读取与上传 | 对象下载、上传、传输及对象访问服务的配置和缓存 | [shared/storage](../src/kdb/shared/storage/)；对外 HTTP 入口在 [entrypoints/http/files](../src/kdb/entrypoints/http/files/) |
| 外部连接与计算辅助 | 数据库访问、模型及其他服务客户端、向量与文本相似度辅助 | [shared/database](../src/kdb/shared/database/)、[clients](../src/kdb/shared/clients/)、[similarity](../src/kdb/shared/similarity/)；structured_batch负责预算、编号校验和有限重试（可配置整批重试），structured_llm负责显式渠道与思考参数、严格JSON及实际用量；业务流程决定关系含义与处理策略 |
| 配置与基础处理 | 资源路径、通用类目树、文件和文本处理 | [shared/config](../src/kdb/shared/config/)、[categories](../src/kdb/shared/categories/)、[files](../src/kdb/shared/files/)、[text](../src/kdb/shared/text/)；不持有上层专项业务流程 |

### 工程入口与项目边界

[entrypoints](../src/kdb/entrypoints/)组织 HTTP、CLI 和定时接线，[scripts](../scripts/)提供启动、调度和检查工具，[operations](../src/kdb/operations/)放工程操作。四个核心 HTTP 服务为 retrieval、tasks（服务名 off_task）、files、multilingual；路由和安装启动前提分别见 [API](api.md)与[运行配置](runtime_configuration.md)。

满意度、身份映射和独立运营统计属于独立项目 assistant-data-tools。核心不导入该项目；配对版本与配置边界沿用运行配置说明。本体不登记部署机器、有效凭据、客户数据或历史执行报告。

## 当前协作关系

| 调用方 → 被调用方 | 方式与目的 | 代码依据 |
|---|---|---|
| 检索 HTTP → 检索业务门面 | Python 调用；把现有协议请求交给查询、入库等业务处理 | [routes.py](../src/kdb/entrypoints/http/retrieval/routes.py)、[application](../src/kdb/retrieval/application/) |
| 检索 HTTP → 业务本体 | 提供 ontology tag 下的 8 个既有整篇操作 + 6 个细粒度节点/检索操作；Python service → node_repository/repository → 共享 MySQL 连接池，独立于 ES | [ontology_routes.py](../src/kdb/entrypoints/http/retrieval/ontology_routes.py)、[ontology](../src/kdb/retrieval/ontology/) |
| 入库检查 → 查询与相似度辅助 | Python调用；快速查重及离线增量复用同index/同类型召回，直接LLM校验证据；CLI和默认关闭的leader工具共用处理策略 | [deduplication.py](../src/kdb/retrieval/ingestion/deduplication.py)、[knowledge.py](../src/kdb/shared/similarity/knowledge.py) |
| 入库准备、查询 → 多模态组装与展示 | Python 调用；prepare 调用 `join_multimodal_contents`；单查询、多查询、分页调用 `render_multimodal_urls` | [prepare.py](../src/kdb/retrieval/ingestion/prepare.py)、[queries.py](../src/kdb/retrieval/search/queries.py)、[multi_query.py](../src/kdb/retrieval/search/multi_query.py)、[pagination.py](../src/kdb/retrieval/search/pagination.py) |
| 任务管理 → 来源管道 | 子进程运行管道 CLI；不是对管道实现的直接 import | [processes.py](../src/kdb/mining/tasks/processes.py)、[管道 CLI](../src/kdb/entrypoints/cli/mining/) |
| 任务管理 → 知识去重 → 检索桥 | 原任务队列以子进程启动去重任务CLI；控制器负责参数、选取快照、估算、分批、进度及产物，算法仍在retrieval/ingestion | [任务控制器](../src/kdb/mining/tasks/deduplication.py)、[任务CLI](../src/kdb/entrypoints/cli/knowledge_dedup_task.py)、[检索桥](../src/kdb/mining/bridges/retrieval.py) |
| 任务管理 → 待审相似项整理 → 检索桥 | 无模型调用；先确定直接关系保留清单，再执行批量CAS软删；只处理duplicate/overlap/conflict，共用知识任务互斥 | [任务控制器](../src/kdb/mining/tasks/similarity_cleanup.py)、[关系规划](../src/kdb/retrieval/ingestion/similarity_cleanup.py)、[存储](../src/kdb/retrieval/ingestion/similarity_cleanup_store.py) |
| 审核页 → 检索服务 → 相似项处理 | `keep_preferred` 提交上述离线任务。`reject_marked` 按 ES 版本同步软删除自身带有效标记的待审知识，两种策略均保留原审核状态。 | [审核入口](../src/kdb/entrypoints/http/retrieval/review_cleanup.py)、[审核规则](../src/kdb/retrieval/ingestion/similarity_cleanup.py)、[接口回归](../tests/retrieval/test_review_cleanup_http.py) |
| 定时去重 → 任务管理 | 从rf_app_offline_task读取client级配置，依次提交/跟踪现有HTTP任务；同index及类型的提交互斥；结果仍由原任务表持有 | [定时入口](../src/kdb/entrypoints/scheduled/knowledge_dedup.py)、[配置与提交](../src/kdb/mining/tasks/submission/dedup_batch.py)、[提交保护](../src/kdb/mining/tasks/dedup_dispatch.py) |
| 来源管道 → 检索入库 | 子进程运行 `kdb.entrypoints.cli.retrieval insert_data_to_search_index`；批量入口读取文件并保留质量/审核等适配规则，再调用门面入库 | [文档 QA 阶段](../src/kdb/mining/document/workflows/qa/stages.py)、[文档 QA/段落阶段](../src/kdb/mining/document/workflows/qa_segment/stages.py)、[网页阶段](../src/kdb/mining/web/workflows/qa_segment/stages.py)、[对话阶段](../src/kdb/mining/chat/workflows/qa/stages.py)、[Excel 阶段](../src/kdb/mining/document/workflows/excel/stages.py)、[index_upload.py](../src/kdb/entrypoints/cli/index_upload.py) |
| ChatQA 入库 → 本批去重与保留 | 上传完成立即按来源任务 ID 检查本批待审高质量 QA，在同一索引的直接关联项中执行 keep_preferred，清理结果随原任务返回 | [ChatQA 阶段](../src/kdb/mining/chat/workflows/qa/stages.py)、[清理入口](../src/kdb/entrypoints/cli/chatqa_cleanup.py)、[批次处理](../src/kdb/retrieval/ingestion/chatqa_cleanup.py) |
| 对话问题复盘 → 检索桥 → 检索 | Python 调用；查找已有知识用于覆盖情况分析；文档去重阶段也通过此桥访问检索；web未导入该桥 | [unanswered_review.py](../src/kdb/mining/chat/query_analysis/unanswered_review.py)、[bridges/retrieval.py](../src/kdb/mining/bridges/retrieval.py) |
| 聊天抽取、通用质检 → 挖掘公共 LLM 能力 | Python 调用；共用 Prompt 加载、模型调用和输出清理，质检不反向调用聊天抽取器 | [chat/generation](../src/kdb/mining/chat/generation/)、[common/quality](../src/kdb/mining/common/quality/)、[common/llm](../src/kdb/mining/common/llm/) |

表中列出定位需求所需的主要协作；完整静态 import 图由现有架构检查计算。子进程命令与静态导入分别核对，不能将“Python 导入经过 bridge”扩大为“所有挖掘入库都经过 bridge”。

两个需联动检查的位置：

- **多模态维护**：[prune_dead_urls.py](../src/kdb/retrieval/maintenance/prune_dead_urls.py)保留了一份拼接实现，清理前通过 `rebuild_matches_current` 检查能否重建原 content。它与正式拼接函数在空值返回上有差异，修改拼接规则时同时审查，不能直接认作完全等价并合并；边界见[拼接契约](../function_schema/kdb.retrieval.presentation.multimodal.join_multimodal_contents.md)。
- **Excel 入库**：[Excel 控制器](../src/kdb/mining/document/pipelines/excel.py)的 `run_all_stages` 调度 `stage_3_insert_index`，该阶段显式传 `--is_update_data=1`、`--index_name_assign`，从 `index_input_file_path` 读取输入；结构化图片处理成功后该路径指向处理后的 JSON。修改入库参数或输入选择要覆盖此路径，细节见[阶段契约](../function_schema/kdb.mining.document.workflows.excel.stages.stage_3_insert_index.md)。

## 主要入口、调用方与回归起点

此表补充“提供／调用”关系及验证入口，帮助缩小影响范围；不代替完整代码调用分析，也不表示所有业务分支已被测试。

| 能力 | 主要入口或调用方 | 当前离线回归起点 |
|---|---|---|
| 查询、引擎与路由 | 检索 HTTP `/search`、`/web_search`；入库检查；对话复盘 bridge | [HTTP 契约](../tests/retrieval/test_business_http_contract.py)、[ES8 引擎](../tests/retrieval/test_es8_interface.py) |
| 业务本体 | HTTP `/insert_ontology`、`/select_ontology`、`/list_ontology_nodes`、`/audit_ontology_nodes`、`/search_ontology_nodes` 等；[克隆 CLI](../src/kdb/entrypoints/cli/tools/ontology_clone.py) 与 [节点回填 CLI](../src/kdb/entrypoints/cli/tools/ontology_backfill_nodes.py) | [校验/服务/HTTP/SQL 离线测试](../tests/retrieval/ontology/)、[真实 MySQL 验证](../tests/integrations/ontology/) |
| 入库与更新 | HTTP `/insert`；五条管道的批量入库 CLI，包括 Excel | [参数传递](../tests/retrieval/test_insert_check_duplicate_arg.py)、[HTTP 入库](../tests/retrieval/test_insert_ext_info.py)、[Excel 阶段](../tests/mining/test_excel_qa_segment_upload_control.py) |
| 多模态组装与展示 | 入库 prepare；单查询、多查询、分页；死链清理的重建逻辑 | [内容拼接](../tests/retrieval/test_multimodal_content_assembly.py)、[URL 展示](../tests/mining/test_multimodal_url_filename.py)、[死链清理](../tests/retrieval/maintenance/test_prune_dead_raw_urls.py) |
| 知识纠错 | `/modify_knowledge`、`/modify_knowledge_direct_update` | [HTTP 协议](../tests/retrieval/test_business_http_contract.py)、[服务初始化](../tests/entry_smoke/test_service_contracts.py)；这些不验证真实模型纠错质量 |
| 知识维护 | 按文件预览/删除 HTTP；维护 CLI 与自动审核定时入口 | [按文件删除](../tests/retrieval/test_delete_by_file.py)、[维护测试](../tests/retrieval/maintenance/) |
| 任务与来源管道 | off_task HTTP、管道 CLI、定时入口 | [依赖和状态](../tests/offline/test_business_boundaries.py)、[任务测试](../tests/mining/tasks/)、[管道测试](../tests/mining/)；涉及哪个来源就选择其测试，非完整真实任务验收 |
| 挖掘公共能力 | 来源管道各阶段、专项生成与质量处理、独立处理工具 | [上下文](../tests/mining/test_generic_mining_context.py)、[质量批处理](../tests/mining/test_qa_quality_batching.py)、[已下架来源](../tests/mining/common/ingestion/test_skip_deleted_sources.py)、[多模态处理](../tests/mining/test_multimodal_image_hash_blacklist.py) |
| 多语言识别 | multilingual HTTP `/lang_predict` | [规则与模型分支](../tests/services/test_extracted_business_adapters.py)；真实模型资源另验 |
| 对象访问与公共配置 | files HTTP、各业务客户端和启动器 | [对象访问](../tests/services/test_file_access_service_timeout.py)、[配置路径](../tests/shared/test_project_config_loading.py)、[启动预检](../tests/entry_smoke/test_launcher_startup.py) |

## 维护边界

1. **依赖方向**：`shared` 不导入业务域；`mining/common` 不导入来源专项、任务管理或 bridge；`retrieval` 不导入 mining 或工程入口。挖掘对检索的 Python 导入经过 `mining/bridges/retrieval.py`。业务模块不反向导入工程入口，现有子进程 CLI 调用单独保留。
2. **状态归属**：检索职责方法使用同一个门面实例；任务队列、锁、资源计数和停止标志归 `mining/tasks/state.py`。其他模型与服务状态位置见[状态所有权](state_ownership.md)，不能为新模块复制一份。
3. **协议与行为**：保持原有接口、参数、返回、默认值、认证和失败处理。新增行为需在对应功能设计和契约中明确，不从本体描述推导尚未实现的规则。
4. **实现依据**：修改函数前查[函数契约索引](../function_schema/current_index.md)；算法、字段、SQL 和阈值在对应契约中维护。本体只链接这些依据，不复制全部函数说明。
5. **验证范围**：使用现有[离线测试入口](testing.md)。离线断言、生产请求回放和真实模型/后端验收分别说明；本体描述不代表这些验证已经完成。

依赖与状态边界已有 [architecture.py](../scripts/testing/architecture.py) 和 [test_business_boundaries.py](../tests/offline/test_business_boundaries.py) 检查。静态检查覆盖 import，动态调用还需结合入口测试和管道测试判断。

## 用需求定位代码：入库去重与冲突检测

本能力归属知识检索的入库与更新职责；知识条目增长不新增本体条目。条目级比较和效果评估只依据知识标题/正文，来源信息不用于补全判定条件。四级能力及实现映射见[框架图](Architecture_Overview_Diagram.md#去重与冲突能力展开)，参数、结果、策略和运行步骤见[去重说明](knowledge_dedup.md)。

条目关系判断区分一般相关性与实质重复：先识别具体业务事实，主题或措辞相同不能直接认定overlap；完整问答双向可替换才可判duplicate。单条/批量提示词共用该规则，引用校验与真实模型语义评估分别验证。

审核页消费离线写入的关系。`keep_preferred` 通过离线任务优先保留知识并软删除其余直接关联项，`reject_marked` 同步软删除自身带有效标记的待审知识。[审核入口与规则](knowledge_dedup.md#待审核相似知识整理)

写入可见性由conflict_store维护：结果标记写入不等周期刷新，conflict_jobs及leader显式比较在结束时统一确认可见；正文修订和软删除立即刷新。journal/CAS仍保护每次更新，刷新失败向任务或工具传播。

候选资格与主题初筛由入库去重流程负责：ES候选要求已审核（包含不通过）或高质量；资格条件仅过滤，不为同时满足两个条件的候选加分，入库去重显式选择引擎的非打分过滤选项。[topic_vocabulary](../src/kdb/retrieval/ingestion/topic_vocabulary.py)读取[行业词表资源](../resources/knowledge_dedup/topic_vocabulary.json)，[conflict_check](../src/kdb/retrieval/ingestion/conflict_check.py)复用已有标签、归一别名并排除通用词。一级/二级行业只用于管理词表，知识可使用全行业词；不引入行业召回过滤、不绑定客户，也未接入业务本体管理的作用域选取。

执行成本按层递增：本地主题初筛后才调用重排及批量LLM。conflict_store只裁剪候选响应中的向量字段，ES内部检索不变；conflict_jobs负责有界线程分析、独立用量累计、顺序应用及先前写入后的重算。任务控制器提供并发参数和任务进程资源统计；数据库写入、SQL进度不下放到分析线程。回归见[并发一致性测试](../tests/retrieval/test_concurrent_dedup.py)。

| 能力 | 实现、协作和边界 |
|---|---|
| 快速查重 | [find_duplicates](../src/kdb/retrieval/ingestion/deduplication.py)调用同index/同类型召回与[相似度工具](../src/kdb/shared/similarity/knowledge.py)；可选直接LLM，不再使用Dify |
| 离线增量 | [conflict_jobs](../src/kdb/retrieval/ingestion/conflict_jobs.py)组织召回、重排、主题筛选、证据判断、策略；[conflict_store](../src/kdb/retrieval/ingestion/conflict_store.py)负责文本/向量分路召回与RRF融合、ES及journal/CAS；[knowledge_dedup任务](../src/kdb/mining/tasks/deduplication.py)经检索桥接入原队列，[独立CLI](../src/kdb/entrypoints/cli/knowledge_dedup.py)、文档和leader工具复用检索域能力 |
| 文档级检查 | [document_dedup](../src/kdb/retrieval/ingestion/document_dedup.py)负责名称/Segment覆盖判断；[文档阶段](../src/kdb/mining/document/workflows/deduplication.py)经唯一[检索桥](../src/kdb/mining/bridges/retrieval.py)接入解析后检查和入库后替换 |
| Agent harness | [dedup_tools](../src/kdb/retrieval/application/dedup_tools.py)提供六个工具，[MCP接线](../src/kdb/entrypoints/http/retrieval/dedup_routes.py)挂在原检索服务；[skill](../resources/skills/knowledge-dedup/SKILL.md)供sell_agents既有skill_agent使用，默认关闭、仅admin leader可用 |
| 既有入库 | 原[insert_data](../src/kdb/retrieval/ingestion/writes.py)保持默认和协议；新离线策略独立接线，未把高成本检查强加给在线插入 |
| 验证入口 | [核心策略](../tests/retrieval/test_conflict_jobs.py)、[候选条件](../tests/retrieval/test_conflict_store.py)、[主题词与行业边界](../tests/retrieval/test_topic_vocabulary.py)、[文档](../tests/retrieval/test_document_dedup.py)、[权限](../tests/services/test_dedup_harness.py)、[CLI](../tests/retrieval/test_dedup_cli.py)及原入库/HTTP/架构回归；真实LLM测试与ES生产写入验收分开 |

## 怎样保持这份说明精简

新增或调整稳定业务能力、职责归属、模块位置、入口关系及依赖边界时，更新本文件的相应行，并检查关联架构图。普通知识数据变动、函数内部实现和阈值调整只更新相应代码与契约；若改变模块协作或对外职责，再同步本体。

新增能力先确定业务目标和所属业务域，再登记能力、流程与规则，最后链接实现、契约及回归入口；业务归属、实际调用关系和维护边界分别记录。顶层不展开全部函数，图中箭头只画有依据的关系；未落地的设计明确标为建议。阅读顺序是本体定位职责 → 源码与函数契约确认行为 → 选择受影响入口与测试；遇到不一致先核对源码，不用文档补造业务事实。

默认离线套件中的[文档链接检查](../tests/offline/test_document_links.py)验证 README、AGENTS、CLAUDE、MEMORY 和 docs 下 Markdown 行内相对链接的本地目标是否存在；不检查外网和标题锚点。提交本体和导航修改时一并暂存新增文档，并核对暂存差异，避免本地存在但干净检出遗漏。

上下文获取方式参考 Anthropic 的[按需检索与逐步展开](https://www.anthropic.com/research/effective-context-engineering-for-ai-agents)、[Claude Code 文件加载规则](https://code.claude.com/docs/en/memory)和[长任务 harness 的进度恢复](https://www.anthropic.com/research/effective-harnesses-for-long-running-agents)。本仓库采用短规则常驻、详细资料按需检索、摘要与 Git 差异恢复进度；自动导入的文件仍占用上下文，拆分成多个自动导入文件不能减少载入量。
