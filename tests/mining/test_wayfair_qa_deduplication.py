import pytest

from kdb.mining.common.deduplication.qa import deduplicate_qa_list, re_group_qa_list
from kdb.mining.common.generation.long_qa import add_quality_info_to_qa_json, mark_local_qa_quality
from kdb.mining.common.quality.qa import split_qa_list


def document_row(region, tags):
    return {
        'q': f'{region}补发配件时，卖家如何核对 Wayfair 已经支付的运输成本以及相关凭单？',
        'a': f'{region}补发配件时，卖家可以按照凭单逐项核对已经支付的运输成本。',
        'wayfair_source_conditions': [region, '补发配件'],
        'scenario_tags': tags,
        'synonyms_title': ['如何核对运输成本？'],
    }


@pytest.mark.parametrize('field', ['wayfair_source_conditions', 'scenario_tags'])
def test_distinct_scope_survives_similarity_and_existing_quality_group(field):
    first = document_row('加拿大', ['加拿大', '补发配件'])
    second = {**first, field: ['美国'], 'q': first['q'].replace('加拿大', '美国'),
              'a': first['a'].replace('加拿大', '美国')}
    graded = mark_local_qa_quality([first, second])['high']
    assert len(graded) == 2
    for row in graded:
        row['group'] = 1
    high, mid, low = split_qa_list(graded)
    assert len(high) == 2 and not mid and not low
    assert all(row['synonyms_title'] == ['如何核对运输成本？'] for row in high)


def test_condition_order_is_irrelevant_and_legacy_records_keep_previous_behavior():
    row = document_row('加拿大', ['加拿大', '补发配件'])
    same = {**row, 'scenario_tags': list(reversed(row['scenario_tags'])),
            'wayfair_source_conditions': list(reversed(row['wayfair_source_conditions']))}
    assert deduplicate_qa_list([row, same]) == [row]
    generic = {**row, 'scenario_tags': [], 'wayfair_source_conditions': []}
    legacy = {k: v for k, v in row.items() if k != 'wayfair_source_conditions'}
    legacy2 = {**legacy, 'scenario_tags': ['其他']}
    assert deduplicate_qa_list([row, generic, legacy, legacy2]) == [row, generic, legacy]
    assert len(re_group_qa_list([row, generic, legacy, legacy2])) == 3


def test_distinct_unmapped_prefixes_with_empty_conditions_remain_separate():
    row = {**document_row('试点期', []), 'scope_qualified': True, 'wayfair_source_conditions': []}
    other = {**row, 'q': row['q'].replace('试点期', '试点结束后')}
    generic = {**row, 'scope_qualified': False}
    assert len(deduplicate_qa_list([row, other, generic])) == 3


@pytest.mark.parametrize('tag,index', [('重复-1', 1), ('重复', None), ('重复-7', 7)])
def test_dify_duplicate_tags_need_same_scope_before_upload(monkeypatch, tag, index):
    rows = [document_row('加拿大', ['补发配件']), document_row('美国', ['补发配件'])]

    def grade(sorted_rows, client):
        return {i: {'question': row['q'], 'tags': ['优质', tag], 'duplicate_index': index}
                for i, row in enumerate(sorted_rows, 1)}

    monkeypatch.setattr('kdb.mining.common.generation.long_qa.request_quality_info_in_batches', grade)
    graded = add_quality_info_to_qa_json(rows, None)
    assert len(graded['high']) == 2 and not graded['mid']
    assert [row['duplicate_index'] for row in graded['high']] == [1, 2]
    assert all(row['quality_info'] == ['优质'] for row in graded['high'])


def test_dify_duplicate_within_scope_retains_actual_group(monkeypatch):
    scope = {'wayfair_source_conditions': ['加拿大'], 'scenario_tags': ['加拿大']}
    rows = [dict(scope, q=f'问{letter}', a=letter) for letter in '甲乙丙丁']

    def grade(sorted_rows, client):
        refs = [None, 1, None, 2]
        return {i: {'question': row['q'], 'tags': ['优质'], 'duplicate_index': refs[i - 1]}
                for i, row in enumerate(sorted_rows, 1)}

    monkeypatch.setattr('kdb.mining.common.generation.long_qa.request_quality_info_in_batches', grade)
    graded = add_quality_info_to_qa_json(rows, None)
    assert [row['q'] for row in graded['high']] == ['问丙']
    assert {row['q'] for row in graded['mid']} == {'问甲', '问乙', '问丁'}
    assert {row['group_qa_count'] for row in graded['mid']} == {3}
