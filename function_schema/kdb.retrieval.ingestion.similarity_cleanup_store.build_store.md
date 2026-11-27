# kdb.retrieval.ingestion.similarity_cleanup_store.build_store

## Inputs / Outputs

读取现有search_engine_config_path并用EsSearchInterface maintenance_mode构造ES8引擎；不初始化embedding/重排/LLM，不创建索引或mapping。

## SQL / ES

不直接读写SQL。知识限定同index及同data_type；只改变待审核目标的del_flag和del_reason，使用ES8实时版本及批量CAS；配置及路径复用项目资源。
