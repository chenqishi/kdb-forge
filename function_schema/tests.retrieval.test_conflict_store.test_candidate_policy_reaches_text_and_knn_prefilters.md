# tests.retrieval.test_conflict_store.test_candidate_policy_reaches_text_and_knn_prefilters

## Signature

`test_candidate_policy_reaches_text_and_knn_prefilters(routed_clients, kind)`

## Inputs / Outputs

QA/Segment参数化；调用真实ES8查询构造器、注入空响应客户端。验证审核0/1/2或high的OR条件同时进入外层bool.filter和KNN filter，取TopN前生效，不误写成AND或只认可审核通过；外层不得留下参与打分的must资格条件。两路source_excludes进入请求。未传score_filters的既有查询仍使用must，检验默认行为兼容。

## SQL / ES

只验证序列化ES请求；无网络、SQL或知识写入。

## Source

`tests/retrieval/test_conflict_store.py`
