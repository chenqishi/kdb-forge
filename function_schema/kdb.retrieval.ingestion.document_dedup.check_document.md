# kdb.retrieval.ingestion.document_dedup.check_document

## Signature

`check_document(store, models, name, text, *, seed=0, name_check=True, content_check=True)`

## Inputs

名称LLM或按文件分组的segment覆盖>=0.7判重复；禁止拼接不同文件覆盖率。

## Outputs

见源码签名；返回结构化结果，失败显式报告。

## SQL / ES

不直接访问SQL。通过检索域单index Store读写ES，文档名字段ext_info.from_file_name，删除为del_flag=1并记原因；原任务状态更新契约保持不变。

## Current behavior

名称或450字同文档segment覆盖>=0.7命中；覆盖取位置并集，不混QA或不同文件。替换仅处理捕获的旧ID。

## Source

`src/kdb/retrieval/ingestion/document_dedup.py`

## Candidate batching update

文档名列表通过names_many分批；仅提供names的注入实现保持兼容。所有编号/结果必须齐全，任何失败上抛，不返回可执行的部分匹配；返回matches/usage及内容覆盖逻辑不变。
