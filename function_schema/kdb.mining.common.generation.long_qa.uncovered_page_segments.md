# uncovered_page_segments

输入为 `data_json`（含原始页码键的文档解析结果）、`hard_chunk`（闭区间 `pages`）和 `segments`（经 `normalize_segments_in_chunk` 校验的语义分段）。返回尚未包含在任何语义分段中的真实页面，为连续缺口调用 `fallback_page_segments` 生成限长页组。未出现在解析 JSON 中的页号不作为新页组。输出顺序为页码升序，无 SQL、模型调用或写入。
