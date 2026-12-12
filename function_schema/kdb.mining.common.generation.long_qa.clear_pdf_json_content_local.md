# kdb.mining.common.generation.long_qa.clear_pdf_json_content_local

## Signature

`clear_pdf_json_content_local(pdf_json_file, output_file, business_context, from_file_name, use_image_content=0, model_name=None, provider=None, quality_profile='', max_chars=12000, image_placeholder_map=None, document_rules='')`

## Inputs

页面 JSON、输出文件、业务背景、来源、图片选项及模型参数，默认值见签名。

## Outputs

生成与原后端兼容的 QA 列表并写出文件；保持内容裁剪、字段过滤及失败返回。

## Wayfair 文档

上传映射首列的客户标识选择文档规则，每组问答校验原文引证及所列适用条件，保留文件名、页码和通过校验的 source_quote。

## SQL

本函数无直接 SQL 语句；外部存储/模型行为见 Outputs 与调用模块的契约。

## Source

`src/kdb/mining/common/generation/long_qa.py`。SQL 字段依据保留在上面的 SQL 契约中；没有真实 DDL 的部分不宣称完整表结构已核验。

Wayfair 按页窗使用原文校验，长文继续处理后续页，并把校验失败交由上层决定报错或回退。

Wayfair 的责任条款按原始物理页检查；仅为模式或协议下明确写出但缺少独立问答的费用承担、价格设定或定价定义按原句补提，依然执行原文和条件校验。

Wayfair 任务优先使用翻译前的条目原文作为抽取和证据文本。
