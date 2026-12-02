# kdb.shared.storage.transfers.upload_from_url

## Inputs

`file_url` 是源文件 URL。`bucket` 和对象路径前缀 `object_key` 可选。`timeout` 指定下载读取超时，`allowed_content_type_prefix` 用于筛选源站响应类型。

## Outputs

下载并上传成功后返回 `bucket/prefix/YYYYMMDD/UUID[.ext]`，失败返回 `None`。优先使用 URL 最后一个路径段的有效后缀，包括显式的 `.bin`。缺少有效后缀时沿用可识别的具体媒体类型后缀；类型未知或为通用二进制时只使用 UUID。对象保留源站声明的媒体类型，未声明时使用 `application/octet-stream`。

## SQL

无。该函数使用 HTTP 和对象存储。

## Source

`src/kdb/shared/storage/transfers.py`
