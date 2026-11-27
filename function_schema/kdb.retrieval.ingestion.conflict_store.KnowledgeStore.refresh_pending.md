# kdb.retrieval.ingestion.conflict_store.KnowledgeStore.refresh_pending

## Signature

`KnowledgeStore.refresh_pending(self)`

## Inputs

无参数。仅处理本store已经确认写入、尚未显式刷新过的结果标记。

## Outputs

返回None。没有待刷新标记时不请求ES；有标记时对当前单一index立即执行一次refresh，确认所有响应分片无失败后清除标记。网络错误、缺少成功确认或分片失败显式传播，并保留待刷新状态供重试。调用者必须在报告批次或显式比较完成前调用。

## SQL / ES

无SQL。使用当前index的ES8 client执行`indices.refresh(index=self.index)`；不改变索引refresh_interval，不等待定时刷新周期。刷新不替代journal、CAS或ES写入确认。

## Source

`src/kdb/retrieval/ingestion/conflict_store.py`
