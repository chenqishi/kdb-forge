from kdb.shared.config.paths import PROJECT_ROOT as _PROJECT_ROOT
# -*- coding: utf-8 -*-
import os
import sys
import types


ROOT = str(_PROJECT_ROOT)

from kdb.mining.common.schema.qa_records import trans_qa_to_search_data


def test_payoneer_olive_model_platform_becomes_category_name():
    data = trans_qa_to_search_data({
        'q': 'Bol平台如何处理订单？',
        'a': '按后台步骤处理。',
        'platform': 'payoneer_olive',
        'client': 'payoneer_olive',
        'model_platform': 'Bol',
        'marketplace': 'Bol',
        'quality_level': 'high',
        'review_decision': 'accept',
    })

    assert data['platform'] == 'payoneer_olive'
    assert data['client'] == 'payoneer_olive'
    assert data['category_infos'] == [{
        'category_name': 'Bol', 'score': 1.0, 'source': 'model_platform'
    }]
    assert data['ext_info']['model_platform'] == 'Bol'
    assert data['review_decision'] == 'accept'


def test_explicit_category_input_takes_priority_over_inferred_platform():
    data = trans_qa_to_search_data(
        {
            'q': 'q', 'a': 'a', 'platform': 'payoneer_olive',
            'model_platform': 'Chewy', 'quality_level': 'high',
        },
        category_id='2084870960369385473',
        category_name='Bol',
    )

    assert data['category_infos'] == [{
        'category_id': '2084870960369385473',
        'category_name': 'Bol',
        'score': 1.0,
        'source': 'manual',
    }]


def test_category_infos_accepts_camel_case_webhook_fields():
    data = trans_qa_to_search_data({
        'q': 'Chewy 如何入驻？',
        'a': '按平台招商流程提交。',
        'platform': 'payoneer_olive',
        'category_infos': [{
            'categoryId': 2084862924493963265,
            'categoryName': 'Chewy',
            'score': 0.95,
            'source': 'webhook',
        }],
    })

    assert data['category_infos'] == [{
        'category_id': 2084862924493963265,
        'category_name': 'Chewy',
        'score': 0.95,
        'source': 'webhook',
    }]


def test_legacy_chat_qa_ext_fields_are_preserved_without_unknown_passthrough():
    legacy_values = {
        'quality_reason': '旧抽取质量原因',
        'knowledge_type': '平台规则',
        'business_tags': ['履约'],
        'scenario_tags': ['发货'],
        'entity_tags': ['订单'],
        'es_tags': ['Bol'],
        'reuse_scope': '跨客户可复用',
        'should_enter_reuse_evaluation': True,
        'confidence': 0.98,
        'source_quote': '答案原话',
        'candidate_answer_time': '2026-06-25 18:03:26',
        'from_user': '同事甲',
        'source': '同事甲',
        'client': 'payoneer_olive',
        'marketplace': 'Bol',
        'model_platform': 'Bol',
        'supplement': {'images': [{'address': '/legacy/image.png'}]},
        'supplement_mapping_error': ['missing-public-url'],
    }
    data = trans_qa_to_search_data({
        'q': 'Bol 如何发货？',
        'a': '按平台面单发货。',
        'platform': 'payoneer_olive',
        **legacy_values,
        'info': {'do_not_write': True},
        'reference_knowledge': '不要新增该字段',
        'evidence': '不要新增该字段',
        'ext_info': {
            'from_chat_history': '历史上下文',
            'unknown_nested_field': '不要透传',
        },
    }, task_id='task-legacy-compat')

    for field_name, value in legacy_values.items():
        assert data['ext_info'][field_name] == value
    assert data['ext_info']['from_chat_history'] == '历史上下文'
    assert data['task_id'] == 'task-legacy-compat'
    assert data['flag'] == 'task-legacy-compat'
    for forbidden in ('info', 'reference_knowledge', 'evidence', 'unknown_nested_field'):
        assert forbidden not in data
        assert forbidden not in data['ext_info']


def test_known_legacy_field_can_be_restored_from_upstream_ext_info():
    data = trans_qa_to_search_data({
        'q': 'q', 'a': 'a', 'platform': 'mercado',
        'ext_info': {
            'source': '旧同事',
            'candidate_answer_time': '2026-06-12 10:28:39',
            'quality_reason': '旧原因',
            'is_qualified': True,
            'tags': ['历史标签'],
        },
    })

    assert data['ext_info']['source'] == '旧同事'
    assert data['ext_info']['candidate_answer_time'] == '2026-06-12 10:28:39'
    assert data['ext_info']['quality_reason'] == '旧原因'
    assert data['ext_info']['is_qualified'] is True
    assert data['tags'] == ['历史标签']


def test_wayfair_document_short_question_is_searchable_on_the_source_qa():
    row = {'q': '加拿大配件经转运时，运费如何结算？', 'a': '在该履约场景下从凭单扣回。',
           'source_quote': '从之后的凭单扣款。', 'from_file_name': 'manual.docx', 'from_page': [4, 4],
           'scope_free_question_verified': True, 'scenario_tags': ['加拿大', '补发配件'], 'wayfair_source_conditions': ['加拿大', '补发配件'],
           'synonyms_title': ['这笔运费如何结算？']}
    result = trans_qa_to_search_data(row, platform='wayfair')
    assert result['synonyms_title'] == []
    assert result['ext_info']['scope_free_question'] == '这笔运费如何结算？'
    unlisted_scope = trans_qa_to_search_data(dict(row, scenario_tags=[], scope_qualified=True), platform='wayfair')
    assert unlisted_scope['synonyms_title'] == []
    assert unlisted_scope['indexes'] == result['indexes']
    assert unlisted_scope['ext_info']['scope_qualified'] is True
    assert result['indexes'] == [{'text': row['q']}, {'text': '这笔运费如何结算？'}]
    assert result['ext_info']['wayfair_source_conditions'] == row['wayfair_source_conditions']
    generic = trans_qa_to_search_data(dict(row, scenario_tags=[], wayfair_source_conditions=[]), platform='wayfair')
    assert generic['ext_info']['wayfair_source_conditions'] == []
    assert generic['synonyms_title'] == []
    assert generic['indexes'] == result['indexes']
    assert result['ext_info']['scenario_tags'] == row['scenario_tags']
    assert result['ext_info']['source_quote'] == row['source_quote']
    assert result['content'] == row['a']
    unverified = trans_qa_to_search_data(dict(row, scope_free_question_verified=False), platform='wayfair')
    assert unverified['indexes'] == [{'text': row['q']}]
    assert 'scope_free_question' not in unverified['ext_info']
    assert trans_qa_to_search_data(row, platform='other')['synonyms_title'] == []
    assert trans_qa_to_search_data(dict(row, group_name='chat'), platform='wayfair')['synonyms_title'] == []
