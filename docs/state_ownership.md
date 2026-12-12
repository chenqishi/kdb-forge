# 状态所有权

结构迁移保持既有进程模型、初始化顺序和对象数量；目录拆分不创建第二套业务服务。

## 检索与管道

`SearchDataInterface` 是唯一检索门面。构造函数继续创建/接收同一 engine、embedding_tools、simility_tools，以及类目缓存和原配置字段。职责模块中的方法绑定到这个类，调用时接收同一个 self；职责模块不创建第二份引擎或缓存。原类级文件过滤常量与静态方法描述符保持不变。

五条挖掘管道各自保留原控制器、构造函数和 run 调度；stages、execution、accounting 中的方法使用原实例。不同管道的重试、超时、退出码和降级规则分别保留；两条文档管道完全相同的命令执行器共用 document/workflows/execution.py，其余执行器分别保留。相同的日志设置、预测成本与结果计数下沉 common/runtime，仍使用调用者原实例。

## HTTP 服务状态

定时去重的 shell 持有 `private/dedup/schedule.lock` 文件锁，覆盖提交及监控全过程；任务状态仍在 `dops_task_kggen_info`。任务服务的 `state.dedup_submission_lock` 串行保护去重任务的查重、SQL插入和入队，重启入口共用该锁。它依赖现有单进程任务服务，不是跨进程锁。监控脚本退出不停止任务；下次从SQL接续跟踪活动任务，不维护第二份任务状态。

检索 HTTP 服务的 `SEARCH_DATA_INTERFACE` 和 `MODIFY_KNOWLEDGE_HANDLE` 由 `retrieval/application/runtime.py` 单独持有；入口与 lifespan 按原顺序初始化它们。保持父进程启动和 worker 启动的既有语义，不以单进程计数替代 worker 验证。

业务本体的 `retrieval/ontology/repository.py` 用锁保护进程级 `_CONNECTOR` 的首次初始化，复用 `shared.database.mysql.MySQLConnector`（pool_size=5）；首次数据库请求才创建，不在导入、路由注册或 `/ontology_meta` 时连接。每次请求的 service/repository 无业务缓存；连接和字典游标在调用结束/异常时归还，写事务显式 REPEATABLE READ。不同 worker 各有一个池，配置变更后需按既有流程重启生效；不影响检索门面与 ES 对象生命周期。

任务服务的唯一状态模块为 `mining/tasks/state.py`：mysql_connector、task_pid_mapping、monitoring_thread、should_monitor、script_base_dir、task_queue、task_worker_thread、should_process_tasks、task_resource_usage、max_total_concurrency、current_resource_usage、resource_lock。业务函数读写模块属性；不按值导入会被重新赋值的计数或停止标志。保留原锁的保护范围、队列实现、线程启动/停止与 SQL 更新顺序。

knowledge_dedup使用同一任务状态和SQL记录。`mining/tasks/deduplication.py`只持有单次执行的参数、选取快照、内存进度和Token汇总，经检索桥获得独立DedupJob；SQL在有完成活动时按30秒限频发布，开始/结束/异常强制发布，与读取batch_size独立。停止接口在进程退出后原子写入run_status和task_result.status=stopped，保留最后发布计数。执行产物按task_id/run目录隔离，journal追加保存，不新增进程级队列或状态缓存。ModelGateway持有实际用量；structured_batch只持有单次请求的候选短编号、结果及一次重试队列，不持久化业务关系。

`retrieval/ingestion/topic_vocabulary.py`在进程首次使用时读取静态行业词表并缓存规范别名、匹配器及通用词，调用方只读使用。行业分组不划分缓存、不按客户过滤；每个新任务进程读取当时的资源，常驻调用方更新资源后需重新启动以刷新缓存。`conflict_check`只在单轮比较内复用当前知识的主题词，不维护跨知识的可变状态。

DedupJob的record_concurrency仅控制当前run调用内的分析线程窗口（1..4）；线程共享只读配置和检索客户端，每条分析复制轻量ModelGateway并独立累计usage。主线程按输入顺序合并用量、复核与写入、调用sink/progress；窗口中发生知识变更后丢弃后续过期预计算并重算。关闭分析迭代器会收齐已启动请求用量，不依赖退出处理补写业务状态。离线知识批次保持串行。任务进程资源由标准库计时及getrusage记录，无额外监控子进程或常驻线程。

语言模型由 `multilingual/runtime.py` 持有，加载过程仍在原启动流程发生。文件服务运行配置由 `shared/storage/runtime_state.py` 持有，缓存客户端与清缓存操作在 `shared/storage/service_runtime.py` 中各保留一份。

路由注册接受入口创建的 app；业务模块不创建 Flask/FastAPI 应用，不反向导入入口模块。HTTP 路径、方法、参数、返回、认证与异常传播保持既有协议。

待审相似项整理复用state.dedup_submission_lock、原队列和SQL任务表；knowledge_dedup/knowledge_similarity_cleanup同index及类型互斥。规划图和ES客户端仅由一次任务持有，未引入进程级知识缓存。每批CAS软删前持久化journal，SQL按30秒限频，结果未知时实时读操作标记对账；停止接口同时持久化外层状态及task_result.status。定时提交收到清理任务的409标记busy，不当作去重已经完成。

审核页的 `reject_marked` 复用检索 worker 已持有的 ES 客户端，请求单独持有滚动游标、当批待审记录和计数。并发审核以每条知识的 ES 版本为准。`keep_preferred` 的队列和进度由任务服务持有。
