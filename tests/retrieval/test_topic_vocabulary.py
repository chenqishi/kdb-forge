import copy
import json
from unittest.mock import Mock

import pytest

from kdb.retrieval.ingestion.conflict_check import compare_candidates, shared_topics, topic_terms
from kdb.retrieval.ingestion import topic_vocabulary


def test_industry_groups_are_management_only():
    with topic_vocabulary.resource_path('knowledge_dedup', 'topic_vocabulary.json').open() as handle:
        document = json.load(handle)
    groups = {(group['level1'], group['level2']): {item['term'] for item in group['terms']}
              for group in document['industries']}
    assert {'wayfair', 'mercado'} <= groups['跨境', '平台']
    assert 'payoneer' in groups['跨境', '支付']
    record = {'title': 'Wayfair Payoneer', 'client': 'payment-client', 'industry': ['跨境', '支付']}
    before = copy.deepcopy(record)
    assert topic_terms(record) == {'wayfair', 'payoneer'}
    assert topic_terms({**record, 'client': 'other-client', 'industry': ['医疗']}) == topic_terms(record)
    assert record == before


@pytest.mark.parametrize('term,alias', [
    ('lowes', "Lowe's"), ('lowes', 'Lowe’s'), ('lowes', 'ＬＯＷＥＳ'),
    ('mercado', 'Mercado  Libre'), ('mercado', '美客多'),
    ('bol', 'Bol.com'), ('payoneer', '派安盈'),
])
def test_vocabulary_normalizes_aliases(term, alias):
    current = {'title': alias, 'tags': [alias, term]}
    assert topic_terms(current) == {term}
    assert shared_topics(current, {'title': term}) == [term]
    assert 'bol' not in topic_terms({'title': 'bolus symbolic'})


def test_generic_words_cannot_pass_topic_filter():
    judge_many = Mock()
    rerank = Mock()
    result = compare_candidates(
        {'data_type': 'qa', 'title': '平台条约是什么', 'content': '需要提供申请。', 'tags': ['条约', '要求']},
        [{'_id': 'other', 'data_type': 'qa', 'title': '条约要求', 'content': '需要进行申请。'}],
        rerank, None, threshold=.1, min_shared_topics=1, judge_many=judge_many)
    assert result['status'] == 'complete' and result['filtered_count'] == 1
    assert result['judged_count'] == 0 and result['similarity_info'] == []
    assert result['filter_details'] == [{'related_id': 'other', 'relevance_score': None,
                                         'shared_topics': [], 'reason': 'topic'}]
    rerank.assert_not_called()
    judge_many.assert_not_called()


@pytest.mark.parametrize('field', ['keywords', 'tags', 'topics', 'ext_info.topics'])
@pytest.mark.parametrize('value', [['alpha', 'beta'], 'alpha beta', 'alpha，beta'])
def test_reuses_stored_topics(field, value):
    record = {'title': '甲', 'content': '乙'}
    if '.' in field:
        record['ext_info'] = {'topics': value}
    else:
        record[field] = value
    before = copy.deepcopy(record)
    assert {'alpha', 'beta'} <= topic_terms(record)
    assert record == before


def test_unlisted_industry_terms_are_retained():
    current = {'data_type': 'segment', 'content': '磁共振线圈校准'}
    candidate = {'_id': 'other', 'data_type': 'segment', 'content': '线圈校准的要求'}
    judge_many = Mock(return_value=[{'relation': 'different'}])
    result = compare_candidates(current, [candidate], lambda *args: [.7], None,
                                min_shared_topics=1, judge_many=judge_many)
    assert '线圈' in shared_topics(current, candidate)
    assert result['judged_count'] == 1 and result['filtered_count'] == 0
    judge_many.assert_called_once_with(current, [candidate])


@pytest.mark.parametrize('current,candidate,score', [
    ({'title': '入驻Lowes必须用美国公司吗？', 'content': '必须美国公司入驻哈'},
     {'title': "Lowe's 入驻是否必须有美国主体？", 'content': "Lowe's 入驻一定需要美国主体。"}, .830712),
    ({'title': 'Bol物流要求', 'content': '需在三个工作日内送达'},
     {'title': 'Bol.com的配送要求', 'content': '三个工作日内配送到客户'}, .303374),
])
def test_known_duplicate_signals_survive_topic_filter(current, candidate, score):
    current = {**current, 'data_type': 'qa'}
    candidate = {**candidate, '_id': 'other', 'data_type': 'qa'}
    judge_many = Mock(return_value=[{'relation': 'different'}])
    result = compare_candidates(current, [candidate], lambda *args: [score], None,
                                threshold=.1, min_shared_topics=1, judge_many=judge_many)
    assert result['judged_count'] == 1 and result['filtered_count'] == 0
    judge_many.assert_called_once_with(current, [candidate])
    assert result['similarity_info'] == []  # A shared business term does not establish equivalence.


@pytest.mark.parametrize('invalid', ['version', 'ambiguous', 'empty', 'generic'])
def test_vocabulary_rejects_invalid_entries(tmp_path, monkeypatch, invalid):
    document = {'version': 1, 'generic_terms': ['条约'], 'industries': [
        {'level1': '跨境', 'level2': '平台', 'terms': [{'term': 'alpha', 'aliases': ['a']}]}]}
    if invalid == 'version':
        document['version'] = 2
    else:
        document['industries'][0]['terms'].append({
            'term': {'ambiguous': 'beta', 'empty': '', 'generic': '条约'}[invalid], 'aliases': ['a']})
    path = tmp_path / 'vocabulary.json'
    path.write_text(json.dumps(document), encoding='utf-8')
    monkeypatch.setattr(topic_vocabulary, 'resource_path', lambda *args: path)
    topic_vocabulary.load_vocabulary.cache_clear()
    try:
        with pytest.raises(ValueError):
            topic_vocabulary.load_vocabulary()
    finally:
        topic_vocabulary.load_vocabulary.cache_clear()


def test_task_aliases_preserve_generic_word_filter():
    assert topic_terms({'title': "Lowe's"}, {"Lowe's": '自定义业务词'}) == {'自定义业务词'}
    assert topic_terms({'title': '条约', 'tags': ['条约']}, {'条约': '自定义业务词'}) == set()
