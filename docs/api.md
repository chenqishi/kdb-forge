# HTTP API

四个核心服务按各自端口运行，CSAT 位于独立 assistant-data-tools 项目。核心接口以 `src/kdb/entrypoints/http/` 的实际请求模型和路由为准；FastAPI 服务可通过自身 `/docs`、`/openapi.json` 查看完整模型。启动方式见[运行配置](runtime_configuration.md)。

## 知识检索服务

入口 `kdb.entrypoints.http.retrieval.app`，默认端口 8003。

| 方法与路径 | 主要输入 | 输出与行为 |
|---|---|---|
| `POST /search` | `text`，可选 `top_k=100`、`index_names`、`condition_dicts`、`exclude_condition_dicts`、`ontology_constraint`、`search_type=qa`、`data_type=text`、`use_synonyms=false` | `{results:[{id,q,a,score,…}]}` |
| `POST /web_search` | `text`、`index_names`、`client`、`page_num=1`、`page_size=10000`、条件与阈值 | `results`、`total_count`、`current_count` |
| `POST /insert` | `index_names`；标题、正文、类型、客户、类目、来源、审核及扩展字段；可选 `_id` | 写入，返回 `success`、`message` |
| `POST /delete` | `index_names`、`id`，可选 `refresh_imm` | 按 ID 删除 |
| `POST /get_value_collection` | `index_name`、`field_name`；可选 `size`、`include_doc_count`、`extra_query` | 字段聚合值与数量 |
| `POST /get_from_type_count` | 单个 `index_name`（兼容 `indexName`）、`from_type=chat_auto`、可选 `start/end` | `{success,count,message}`，严格原物理索引计数 |
| `POST /list_file_names` | `index_name`；可选 `keyword`、`size=200`、`from_type_norm` | 文件名列表、类型统计及数量 |
| `POST /preview_delete_by_file` | `index_name`、`file_names`，可选 `match_mode`、`data_types`、`audit_results`、`sample_size` | 只读，返回总数、文件分布、类型、样例与告警 |
| `POST /delete_by_file` | 与预览一致，去掉 `sample_size` | 写 JSONL 快照并软删，返回实际数量及 `snapshot_path` |
| `POST /update_by_condition` | `index_name`、`update_fields`、`conditions` | 条件 AND 更新；`success=true` 时 `updated_count` 是实际更新条数，含同值写入；0 条也成功 |
| `POST /modify_knowledge_direct_update` | `es_index`、`new_query_info`；可选旧知识、检索问题、`allow_insert` | 模型修改流程，返回是否有纠错及修改条目 |
| `POST /modify_knowledge` | 同上，需 `old_query_info`，可选 `write_db_id` | 模型召回/修改流程 |

条件更新发生冲突、超时或不完整响应时返回 `success=false`，此时 `updated_count=0` 是未获得完整计数的占位值；`message` 提示可能已有部分写入，不代表全部未写入或已回滚。

以下请求在原有筛选条件上排除分类或来源文件。

```json
{
  "text": "如何查找帮助文档",
  "index_names": "dedicated_test_index",
  "top_k": 10,
  "condition_dicts": [{"data_type": "qa", "audit_result": [1, 2]}],
  "exclude_condition_dicts": [
    {"category_ids": ["C1", "C2"]},
    {"from_type": "document", "from_file_name": "旧手册.pdf"}
  ]
}
```

此例在已通过上述审核条件的 QA 中检索。主分类路径包含 C1 或 C2 的文档会被排除，来源类型为 `document` 且文件名为 `旧手册.pdf` 的文档也会被排除。

`exclude_condition_dicts` 沿用 `condition_dicts` 的精确字段匹配和字段别名。一个对象内的字段须全部命中，多个对象命中任一组即排除，同一字段给多个值时命中任一值即可。省略、`null`、空列表或空对象组都不增加排除条件。仅填写排除条件时，原有默认筛选继续生效。关键词和向量检索都在选取候选时执行排除。

`ontology_constraint` 为可选本体限制检索条件（不传或为 `null` 时查询 DSL 与现行完全一致，不改动 ES mapping 或存量数据）。`mode="phrase_filter"` 时取 `terms` 前 6 项在已有父级字段（默认 `["title","synonyms_title","content"]`）构造 `multi_match(type="phrase", slop=0)` 预过滤；若命中数低于 `min_hits_fallback`（默认 `1`），自动降级为一次不带硬过滤的本体锚定查询（`text` 前置 `name` + 前 2 个去重 `terms`），同时保留 `condition_dicts` 与 `exclude_condition_dicts`。

按文件删除的 `match_mode` 仅接受 `exact` 或 `fuzzy`，默认 exact，不回退到另一模式；默认覆盖 QA 与 segment，审核状态不限制。`sample_size` 为 0–50；先核对预览中的目标、类型及告警，再按明确范围执行真实软删。软删与 ID 硬删除语义不同。

计数的空索引返回 0；不接收通配符、多索引表达式或非法物理名。时间格式为不带时区的 `yyyy-MM-dd HH:mm:ss`，仅同时提供 start/end 时增加闭区间条件，不隐式添加审核或软删筛选。完整字段和异常语义见模型及函数契约。

## 业务本体

已落地的模块调用关系、校验顺序、事务及选取逻辑见 [业务本体实现说明](business_ontology_implementation.md)。

业务本体挂在同一检索服务（8003），复用 `kdb.shared.database.mysql`。写接口需内网访问或置于网关之后；沿用原服务的认证行为，本期不新增 token 体系。`data_json` 是完整文档，五个投影列只能由文档生成。

| 方法与路径 | 主要输入 | 输出与行为 |
|---|---|---|
| `POST /insert_ontology` | `data_json` 为对象或 JSON 对象字符串；可选 `app`（字符串，取值 `rf_app_info.id`，默认空串，非空时 `data_json.client` 不能为空，不接受 `all`）；`status=active/inactive` 默认 active；`audit_status=pending/approved/rejected` 默认 pending（未审核） | 201，`ontology` 为 meta（含 `app` 与 `document_bytes`），不返回 data_json，UUID4 hex、revision=1；同 `(client,product,app,name)` 未删行冲突 409，待审、驳回和停用行也占业务键 |
| `POST /get_ontology` | body 中必填 `ontology_id`，可选 `app`（不传不限制，传错返回 404，不接受 `all`）；query 保留 `view=full/document/outline`、`include_deleted=false`、`audit_status=approved`（可传 pending/rejected/all） | full 含完整文档、元数据（含 `app`）和紧凑 UTF-8 `document_bytes`；document 为顶层 `ontology_id/app/status/audit_status/revision/document`；outline 只含元数据（含 `app`）及类/属性大纲与计数 |
| `POST /list_ontologies` | 可选 `client/product/app/status/q`、`deep=0/1`、`include_deleted=false`、`audit_status=approved`（可传 pending/rejected/all）、`page=1`、`page_size=100`（1–100）；`app` 缺省或空串只查 `app=''`，传具体值查对应单个 APP，传 `all` 查全部；显式 `client=''` 且 `app` 非空返回 400 | `total/page/page_size/items`（每项含 `app`），列表不加载/返回 `data_json`；`client/product` 未传=不过滤、空串=只看公用；日常按 APP 精确查询优先用本接口 |
| `POST /update_ontology` | body 中必填 `ontology_id`、正整数 `revision`；可选 `app`（不传保持原值，显式传不同值返回 409，不接受 `all`）；`data_json/status/audit_status` 至少提供一项有效更新 | 统一更新正文、启停和审核，revision+1，回 meta（含 `app`）；省略 data_json 只改指定状态；提供时整篇替换且不可为 null；`(client,product,app)` 作用域均不可变，改名在同 `(client,product,app)` 内判重，旧 revision 返回 409 |
| `POST /update_ontology_status` | body 中必填 `ontology_id`、正整数 `revision`、`status=active/inactive`，可选 `app`（不传保持原值，传不同值返回 409，不接受 `all`） | 保留原有启停入口，委托 update_ontology；不接收审核字段，不改变正文及审核结果 |
| `POST /delete_ontology` | body 中必填 `ontology_id`，可选正整数 `revision`、可选 `app`（不传不限制，传错返回 404 且不删除，不接受 `all`） | 软删，回 `deleted=true` 及含 `app`/`del_flag` 的 meta；重复删除 200/本体已删除 且不再 +1；不存在或 `app` 不匹配返回 404 |
| `POST /select_ontology` | `client/product/app` 默认空串（`app` 非空时必须同时传 `client`，不接受 `all`），可选精确 `name`、`include_document=true` | 只返回一行、不合并；应用+客户+产品→应用+客户→客户+产品→客户→行业→全局，限 active、approved、未删行，其他 APP 行不参与；无匹配为 200/ontology=null。**该接口带逐层回落，日常精确查询请优先使用 `list_ontologies`/`get_ontology`，不需要跨层回落时应慎重调用** |
| `GET /ontology_meta` | 无 | 结构版本、状态与作用域枚举（含 `app_client_product`/`app_client`）与上限；不初始化数据库连接 |
| `POST /list_ontology_nodes` | 可选 `client/product/app/ontology_id/node_type/status/audit_status/usage/scene/min_level/max_level/q/include_deleted/include_document/page/page_size` | 细粒度节点分页查询（支持跨客户全局待审大列表、用途/场景与图层级筛选）；默认 `app=''`、`audit_status='approved'`，传 `all` 查全部；`include_document=false` 默认不返回正文，传 `true` 时每项附带完整 `data_json` |
| `POST /get_ontology_node` | body 必填 `node_id`，可选 `app`；query 含 `include_deleted/audit_status` | 返回单节点完整 `data_json`、`usages`、`scenes`、`parent_node_ids`、`hierarchy_level`、`content_hash` 与状态 |
| `POST /upsert_ontology_node` | `node_type`、`data_json`，可选作用域 `(client,product,app)`、`ontology_id`/`ontology_name`、`node_id`/`revision`、`usages`/`scenes`/`parent_node_ids`/`status`/`audit_status` | 单节点新增或更新，校验跨引用、写事务内 BFS 自动重算最短 `hierarchy_level`（顶点=0）并刷新旧表 `dops_ontology` 汇总 |
| `POST /audit_ontology_nodes` | `items: [{node_id, revision, status?, audit_status?, usages?, scenes?, parent_node_ids?, app?}]`（1–100 条） | 逐条或批量审核/启停/调整用途、场景与父节点，单节点乐观锁零冲突，不改 `content_hash`，同事务重算层级并刷新旧表汇总 |
| `POST /delete_ontology_node` | `node_id`，可选 `revision`/`app`/`force=false` | 检查同本体内活跃节点依赖后软删节点，同事务重算层级并刷新旧表汇总 |
| `POST /search_ontology_nodes` | `client/product/app`、可选 `query`/`name`/`usage`/`usages`（多用途 OR）/`scene`/`node_types`/`min_level`/`max_level`/`top_k`（1–10000）/`include_linked=true`/`if_none_match_version` | 沿用 6 层作用域回落读取已过审活跃节点；`query` 非空时对问句做 1 次 `AliEmbedding` 向量化并与 `dops_ontology_node.embedding` 持久化向量矩阵（按 `bundle_version` 缓存）做点积，执行「精确别名置顶 + BM25 + 向量」三路 RRF 融合（缺向量或异常自动 fail-open 退回词法）；支持 `bundle_version` 缓存短路、`value_set` 宽枚举防误伤与 O(1) `linked` 拼装 |

当前insert_ontology按单条记录插入，audit_status属于该条请求；可显式指定，省略时为pending（未审核）。

生效和审核是独立字段：新建默认启用且未审核，启用不代表审核通过。`update_ontology` 可只传 `ontology_id/revision/audit_status` 修改审核结果，也可只改 `status`；省略正文及两个状态或仅传null状态返回400，显式null正文返回422。原有 `update_ontology_status` 仅用于启停，不作为审核入口。正文替换缺省回到未审核，可在同一次写入中显式指定审核结果；只改状态时，正文和未传状态保持原值。所有写响应和读视图均返回两个状态，软删不修改它们。

列表及详情默认 `include_deleted=false&audit_status=approved`，不额外限制启停状态；待审审核工作使用 `audit_status=pending`，`all` 可看全部审核状态。`include_deleted=true` 只放开软删条件，不会放开审核条件；详情不满足筛选返回404。业务选取 `select_ontology` 固定要求未软删、启用且审核通过，不提供绕过这些条件的参数。节点列表默认只返回元数据，需要正文时传 `include_document=true`，每项在元数据之外附带 `data_json`；`false` 时响应不含 `data_json` 键。

审核操作示例：`POST /update_ontology`，body 为 `{"ontology_id":"32位小写hex","revision":1,"audit_status":"approved"}`。查询待审：`POST /list_ontologies?audit_status=pending`；查看待审正文：`POST /get_ontology?audit_status=pending&view=document`，body 中提供 `ontology_id`。

所有 ID 字段统一为 body 中的 `ontology_id`（32位小写 hex），不再从路径取值。列表筛选和分页仍用 query，默认每页100；分页范围由 service 单点校验，路由只解析类型，失败统一400“请求参数不合法”。旧 `/ontology` 路径不再注册。创建、更新、状态变更和删除统一返回元数据，详情/列表/选取使用明确的 Pydantic 模型描述字段；列表不补读文档计算字节数。

成功沿用 `{success:true,message:"",…}`；失败固定 `{success:false,code,message,details:[]}`，不加 `data` 包装。错误码：400 `ONTOLOGY_BAD_REQUEST`；404 `ONTOLOGY_NOT_FOUND`；409 `ONTOLOGY_NAME_CONFLICT/ONTOLOGY_REVISION_CONFLICT/ONTOLOGY_SCOPE_IMMUTABLE`；413 `ONTOLOGY_PAYLOAD_TOO_LARGE`；422 `ONTOLOGY_VALIDATION_FAILED/ONTOLOGY_RESERVED_FIELD/ONTOLOGY_SCHEMA_VERSION_UNSUPPORTED`；503 `ONTOLOGY_DB_UNAVAILABLE`；500 `ONTOLOGY_INTERNAL_ERROR`。数据库错误不会伪装成无匹配。错误处理器按匹配路由的 ontology tag 生效，支持代理 root_path，其他路由继续使用原处理器。

所有字符串值去首尾空白；client/product 必须原本就是小写，禁止静默 lower。类、属性、关系、枚举、枚举值、规则和术语名禁止点号与 ASCII 控制字符。节点名、别名与引用按 NFKC+casefold 比较，存储保留规范化后的原始拼写；引用不重写。条件必填和引用错误都有 JSON 路径，最多 50 条。行控制字段禁止出现在文档任何层，`extensions` 子树例外。文档硬上限 10MB，2MB 起记录 warning（集合上限：object_types 2000、relations 5000、value_sets 2000、rules 2000、terms 10000、alias_name 50）；根 llm_hints/extensions 各 64KB，节点 llm_hints 16KB。

外部可用 [JSON Schema](../src/kdb/retrieval/ontology/ontology.schema.json) 校验单节点结构，过 schema 不等于能入库：跨节点唯一性、引用、保留键、组合约束由服务端校验。三层完整种子在 [resources/ontology](../resources/ontology/)；导入请求需包装为 `{"data_json":文档,"status":"active","audit_status":"pending"}`。

`app` 是与 `client`、`product` 并列的应用级作用域列（取值使用 `rf_app_info.id` 的字符串形式，如 `"2091769930437988353"`，不放进 `data_json`，不可修改）。不传 `app` 时行为与旧版一致：`insert` 写入 `app=''`、`list` 默认只查 `app=''`、`select` 不让 APP 行参与、`get/update/update_status/delete` 不限制 `app`。所有读/写响应均常驻 `app` 字段。

select_ontology 不传 name 时，同层按 update_time DESC、id DESC 稳定选取；传 name 时按 MySQL 列排序规则精确匹配。回落顺序为 `app_client_product`（应用+客户+产品）→ `app_client`（应用+客户）→ `client_product`（客户+产品）→ `client`（客户）→ `industry`（行业）→ `global`（全局），其他 APP 的行绝不参与；`app` 非空时必须同时传 `client`（否则 400）。只传 client（及可选 app）不传 product 时，优先该层 product='' 的通用行，没有时允许回落到同层带 product 的最近维护行。fallback 严格等于“选中行 `(client,product,app)` 不等于请求作用域”。任何场景都不补类、不合并。由于常用查询不需要跨层回落，请优先使用 `list_ontologies`/`get_ontology`，仅在明确需要逐层回落时慎重调用 `select_ontology` 并核对返回的 `scope`/`fallback`。

列表关键词 q 按名称精确 100、别名精确 90、名称前缀 70、名称包含 50、其他命中 20 排序，再按更新时间/id 倒序。别名精确用 JSON_CONTAINS，拉丁大小写敏感；别名包含匹配不区分大小写。`!/%/_` 均按字面量搜索。deep=1 **额外 OR 匹配**整篇 JSON，能找到仅在内部字段出现的词；这是管理端全扫描功能，不应接入 LLM 热路径。

### 存储、迁移和克隆

先在目标库执行 [20261117_ontology.sql](../migrations/20261117_ontology.sql)，不写死库名；MySQL 8.0 默认 utf8mb4_0900_ai_ci，5.7 需改为 utf8mb4_unicode_ci。数据库仅 PRIMARY(id) 与 uk_ontology_id 唯一，业务键无唯一索引/生成列。判重在插入/整篇更新的同一事务中 FOR UPDATE，只看 del_flag=0；每个写事务显式使用 REPEATABLE READ，避免部署默认 READ COMMITTED 导致缺失键并发重复。死锁整笔重试一次；仍失败或锁等待超时返回 503。绕过接口裸写不受业务判重保护。

新建表直接使用 `audit_status` 和 `app`。升级旧表按顺序执行 [审核状态迁移](../migrations/20261118_ontology_review_status.sql)、[字段改名迁移](../migrations/20261118_ontology_status_rename.sql) 和 [APP 作用域迁移](../migrations/20261206_ontology_app.sql)，再启动新代码；新增 `app` 列默认空串并同步重建 `idx_scope_name`/`idx_scope_status`，已有行自动使用 `app=''`，全部审核结果、版本号、时间、文档和软删标记均保留。各迁移均可重跑，仍只有一张业务表。

连接配置取 `KDB_MYSQL_CONFIG`，未设置时用项目 `config/mysql_conn_config.json`；每个进程懒加载一个共享 MySQLConnector，池大小沿用 5，连接归还前关闭游标，读写均设置会话 utf8mb4，写操作显式 commit/rollback。安装基础依赖包含 mysql-connector-python；元信息、导入模块和生成 schema 不创建连接。

```bash
python -m kdb.retrieval.ontology.schema --check
python -m kdb.entrypoints.cli.tools.ontology_clone \
  --source-client '' --source-product ecommerce \
  --target-client wayfair --target-app '' --status active --audit-status pending --dry-run
```

克隆直接调用 service，解析源文档后整篇复制、改作用域、重校验，默认 active + pending；去掉 --dry-run 才写入。支持可选 `--source-app`/`--target-app`（默认空串，不接受 `all`），target-product 缺省为请求的 source-product。退出码 0 成功、2 源不存在、3 目标已有业务键、4 校验失败、5 数据库不可用；错误 code/details 写 stderr。模板变更不自动传播到客户或应用。

### v8 设计中相互矛盾处的实现口径

- §7.4 的 deep SQL 写成 AND，会排除文档内部独有关键词；按 §8.4“额外全文检索”实现 OR，并验证真实 SQL。
- §7.8 原 SQL 在 product='' 时排除客户行业行，与明确的 client-only 回落场景相反；仅这个请求场景放宽该客户的 product 条件，空 product 行仍优先。
- §8.8 示例表把只传 client 的精确通用命中标成 fallback=true；使用该节指定的 describe_scope 公式，精确命中为 false。
- INSERT 返回生成的 ontology_id（不是 None），供创建后回查；列表只映射元数据，按ID查询及作用域选取读取返回视图必需列；document 视图单独响应模型，删除响应保留 del_flag，避免被通用模型丢弃。
- 全量归一化补默认值后再次检查 1MB 上限，防止入参未超限但实际入库文档超限。行业种子移除 Wayfair 专属例子与固定退款时效。

测试和 13 步 HTTP 验收入口见[测试说明](testing.md)。本期没有元素级接口、ES 同步、embedding、继承合并或历史版本表。

## 配套服务

| 服务 | 接口 | 主要语义 |
|---|---|---|
| off_task | `/start_task`、`/task_info`、`/stop_task`、`/restart_task`、`/health`、`/task_access` | 原协议支持挖掘及knowledge_dedup任务；去重类型必填client，默认范围、参数和Token见[任务说明](knowledge_dedup.md#任务类型-knowledge_dedup) |
| files | `GET|HEAD /<bucket>/<object_path>`、`POST /upload`、`POST /upload_from_url`、`GET /health` | 对象读取与上传；upload 为表单，upload_from_url 为 URL 拉取上传 |
| multilingual | `POST /lang_predict`、`GET /health` | fastText 与语言规则识别，需真实模型 |
| csat（独立项目） | `POST /csat_report`、`POST /inner_csat_report`、`POST /inner_external_user_id_map` | 满意度及用户映射查询 |

CSAT `/csat_report` 请求包含 `start_time`、`end_time`、`channel_type`、`client`、`timestamp`、`signature`；时间戳为 Unix 秒，签名为 `md5(secret + timestamp)`，允许时差 300 秒，可选 `include_chat_detail`。内部两个查询接口沿现有无签名协议，仅应置于相应的内部网络边界。用户映射请求含 `client/start_time/end_time`，可选 `user_id`。

SQL/LLM/ES/MinIO 失败与实际写入数量必须按具体接口和当前契约处理；离线返回示例不证明真实凭据、模型与后端已可用。

## 可选知识去重工具

显式启用后，原检索服务增加隐藏于OpenAPI的 `POST /knowledge_dedup/mcp`，支持initialize/ping/tools/list/tools/call。Bearer凭据由服务端绑定admin、leader和具体index；默认不注册路由。六个工具、输入schema及权限配置见[去重说明](knowledge_dedup.md#sell_agents-接入与权限)。原知识路由/认证/返回保持原协议。

## 待审核相似项批量处理

审核页调用检索服务的 `POST /knowledge_similarity_cleanup`，`client` 必填，`index` 默认取 client，`data_type` 默认 qa。两种策略都读取离线挖掘写入的关系。

| cleanup_policy | 执行与返回 | 省略 quality_level |
| --- | --- | --- |
| `keep_preferred`（默认） | 通过任务服务的 `POST /start_task` 提交 `knowledge_similarity_cleanup`，返回 `data.task_id`。前端按原 `/task_info` 协议查询。 | high |
| `reject_marked` | 在本次请求内软删除自身带有效标记的待审知识。返回命中数 `data.matched_count` 和实际软删除数 `data.deleted`。 | 全部质量 |

两种策略均保留原审核状态，支持显式 `quality_level: null`、关系子集和 `dry_run`。同步预览返回 `deleted=0`，兼容字段 `rejected` 在预览和正式执行时均为 0。请求参数错误返回 422。保留任务遇到同范围已排队或运行的任务返回原 409 回执。并发修改会跳过对应记录，未能完成的写入返回 500 和已确认的数量。[整理与审核规则](knowledge_dedup.md#待审核相似知识整理)
