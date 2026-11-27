# tests.retrieval.test_conflict_store.test_recall_fuses_shared_candidates_once_per_route

## Signature

`test_recall_fuses_shared_candidates_once_per_route()`

## Inputs

内存夹具含自身、已删除项、路内重复项及跨路共同候选，输出limit为4。

## Outputs

验证同一路重复不会虚增权重，跨路共同候选优先，同分稳定排序，自身和已删除项不会参与比较。

## SQL / ES

无SQL；替换检索外部边界，不访问生产ES。

## Source

`tests/retrieval/test_conflict_store.py`
