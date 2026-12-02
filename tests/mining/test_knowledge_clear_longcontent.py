import json
import sys
import types


def _make_stub(name, **attrs):
    module = types.ModuleType(name)
    for key, value in attrs.items():
        setattr(module, key, value)
    sys.modules[name] = module
    return module


try:
    import openpyxl  # noqa: F401
except ImportError:
    openpyxl = _make_stub("openpyxl", Workbook=object, load_workbook=lambda *args, **kwargs: None)
    openpyxl.__path__ = []
    _make_stub("openpyxl.utils", get_column_letter=lambda col: str(col))

if "openpyxl_image_loader" not in sys.modules:
    _make_stub("openpyxl_image_loader", SheetImageLoader=object)

try:
    import PIL  # noqa: F401
except ImportError:
    pil = _make_stub("PIL")
    pil.__path__ = []
    _make_stub("PIL.Image", open=lambda *args, **kwargs: None)

from kdb.mining.common.generation.long_qa import build_page_chunks
from kdb.mining.common.generation.long_qa import clear_pdf_json_content
from kdb.mining.common.generation.long_qa import fallback_page_segments
from kdb.mining.common.generation.long_qa import normalize_segments_in_chunk
from kdb.mining.common.generation.long_qa import add_quality_info_to_qa_json
from kdb.mining.common.generation.long_qa import parse_answer
from kdb.mining.common.generation.long_qa import parse_dify_segment
from kdb.mining.common.generation.long_qa import split_segment_for_qa


class DummyDify:
    def __init__(self, response):
        self.response = response
        self.calls = []

    def request_dify(self, paragraph):
        self.calls.append(paragraph)
        return self.response


def _make_pages(page_count, text_len=80):
    return {
        str(page): [
            {
                "type": "text",
                "text_content": f"page {page} " + ("x" * text_len),
            }
        ]
        for page in range(1, page_count + 1)
    }


def test_build_page_chunks_limits_to_40_pages():
    chunks = build_page_chunks(_make_pages(85), max_chars=80000, max_pages=40)

    assert chunks == [
        {"pages": [1, 40]},
        {"pages": [41, 80]},
        {"pages": [81, 85]},
    ]


def test_normalize_segments_clamps_to_hard_chunk():
    normalized = normalize_segments_in_chunk(
        [
            {"title": "before", "pages": [1, 12]},
            {"title": "inside", "pages": [13, 15]},
            {"title": "after", "pages": [21, 22]},
        ],
        {"pages": [10, 20]},
    )

    assert normalized == [
        {"title": "before", "pages": [10, 12]},
        {"title": "inside", "pages": [13, 15]},
    ]


def test_fallback_and_qa_split_are_page_bounded():
    assert fallback_page_segments({"pages": [1, 25]}, max_pages=10) == [
        {"title": "第1-10页", "pages": [1, 10]},
        {"title": "第11-20页", "pages": [11, 20]},
        {"title": "第21-25页", "pages": [21, 25]},
    ]

    qa_segments = split_segment_for_qa(_make_pages(25), {"title": "all", "pages": [1, 25]}, max_pages=10)
    assert [item["pages"] for item in qa_segments] == [[1, 10], [11, 20], [21, 25]]


def test_parse_none_outputs_do_not_raise():
    assert parse_dify_segment(None) == []
    assert parse_answer(None, "demo.docx", [1, 1]) == []


def test_clear_pdf_json_content_uses_hard_chunks_and_fallback(tmp_path):
    pdf_json = tmp_path / "content.json"
    output = tmp_path / "qa.json"
    pdf_json.write_text(json.dumps(_make_pages(45), ensure_ascii=False), encoding="utf-8")

    dify_segment = DummyDify(None)
    dify_subtract = DummyDify("问题: 测试问题\n答案: 测试答案")

    result = clear_pdf_json_content(
        str(pdf_json),
        str(output),
        dify_segment,
        dify_subtract,
        "demo.docx",
        use_image_content=0,
    )

    assert len(dify_segment.calls) == 2
    assert len(dify_subtract.calls) == 5
    assert [item["from_page"] for item in result] == [
        [1, 10],
        [11, 20],
        [21, 30],
        [31, 40],
        [41, 45],
    ]
    assert json.loads(output.read_text(encoding="utf-8")) == result


def test_wayfair_partial_segmentation_recovers_only_missing_real_pages(tmp_path, monkeypatch, caplog):
    from kdb.mining.common.generation import long_qa

    # Actual Dify response ranges from the nine-page HCA-3411 regeneration.
    model_ranges = [(1, 2), (3, 3), (4, 4), (6, 6), (7, 7), (8, 8)]
    response = '\n'.join(f'文档段落 第{start}页 第{end}页' for start, end in model_ranges)
    source = tmp_path / 'document.json'
    source.write_text(json.dumps(_make_pages(9, text_len=350)), encoding='utf-8')
    processed = []

    def extract(cleaner, body, data, filename, pages, rules):
        processed.append(tuple(pages))
        assert f'page {pages[0]} ' in body
        return []

    monkeypatch.setattr(long_qa, 'extract_from_pages', extract)
    for client in ('another_client', 'wayfair'):
        processed.clear()
        rules = long_qa.wayfair_document_rules(client)
        long_qa.clear_pdf_json_content(str(source), str(tmp_path / 'qa.json'), DummyDify(response),
                                       None, '补发配件常见问题__HCA-3411.docx', document_rules=rules)
        if client == 'wayfair':
            assert processed == [(1, 2), (3, 3), (4, 4), (5, 5), (6, 6), (7, 7), (8, 8), (9, 9)]
            assert 'hard_window=[1, 9] missing=[[5, 5], [9, 9]]' in caplog.text
        else:
            assert processed == model_ranges
            assert '漏页已补入' not in caplog.text


def test_missing_segments_skip_absent_pages_and_respect_chunk_and_qa_limits():
    from kdb.mining.common.generation.long_qa import uncovered_page_segments

    pages = _make_pages(35)
    del pages['20']
    hard_chunk = {'pages': [4, 29]}
    found = [{'pages': [7, 10]}, {'pages': [9, 11]}, {'pages': [12, 14]}]
    gaps = uncovered_page_segments(pages, hard_chunk, found)
    assert [s['pages'] for s in gaps] == [[4, 6], [15, 19], [21, 29]]
    assert uncovered_page_segments(pages, hard_chunk, found + gaps) == []
    assert [s['pages'] for s in uncovered_page_segments(pages, hard_chunk, [{'pages': [29, 29]}])] == [
        [4, 13], [14, 19], [21, 28],
    ]


def test_parse_answer_accepts_fullwidth_colon():
    """模型输出的冒号形态不稳定：同一批里既有 `问题:` 也有 `问题：`。

    只认半角会让整页解析成空列表，再被 add_quality_info_to_qa_json 当空输入抛异常，
    整页 QA 静默丢失（实测 task 9e92dc27 的 FAQs 页就这么丢的）。
    """
    answer = "问题：如何在沙盒中测试集成？\n答案：使用沙盒应用密钥进行 API 调用身份验证。"
    result = parse_answer(answer, "faq.html", [1, 1])
    assert len(result) == 1
    assert result[0]["q"] == "如何在沙盒中测试集成？"
    assert result[0]["a"] == "使用沙盒应用密钥进行 API 调用身份验证。"


def test_parse_answer_still_accepts_halfwidth_colon():
    result = parse_answer("问题: 半角问题\n答案: 半角答案", "a.html", [1, 1])
    assert len(result) == 1 and result[0]["q"] == "半角问题"


def test_parse_answer_mixed_colon_forms_in_one_answer():
    answer = "问题：全角问\n答案：全角答\n###\n问题: 半角问\n答案: 半角答"
    result = parse_answer(answer, "a.html", [1, 1])
    assert [r["q"] for r in result] == ["全角问", "半角问"]


def test_add_quality_info_returns_empty_instead_of_raising_on_empty_qa():
    """空 QA 列表不该调 Dify —— 空输入会抛 ValueError 把整页产出带没。"""
    class ExplodingDify:
        def request_dify(self, text, other_inputs=None):
            raise AssertionError("空 QA 时不应该调用 Dify")

    result = add_quality_info_to_qa_json([], ExplodingDify())
    assert result == {"high": [], "mid": []}


def test_wayfair_upload_selects_document_rules_per_file_and_preserves_other_clients(tmp_path, monkeypatch):
    from kdb.mining.common.generation import long_qa

    calls = []

    def extract(path, output, segment, subtract, name, *args, document_rules, **kwargs):
        calls.append((name, document_rules))
        return []

    monkeypatch.setattr(long_qa, 'clear_pdf_json_content', extract)
    path = tmp_path / 'pages.json'
    path.write_text('{"1":[]}', encoding='utf-8')
    mapping = tmp_path / 'upload.txt'
    mapping.write_text(f'wayfair\tmanual.docx\t{path}\nother\tmanual.docx\t{path}\n'
                       f'wayfair_test2\tmanual.docx\t{path}\n', encoding='utf-8')
    long_qa.run_batch_clear_pdf_json_content(str(mapping), from_file_name_field_num=1)
    assert calls[0][1] and calls[0][1] == calls[2][1]
    assert '【依据】' in calls[0][1]
    assert calls[1] == ('manual.docx', '')


def test_wayfair_rebuild_extracts_current_document_sentence_with_inherited_scope():
    from kdb.mining.common.generation.document_scope import wayfair_document_rules
    from kdb.mining.common.generation.long_qa import extract_from_pages
    from kdb.mining.common.schema.qa_records import trans_qa_to_search_data

    heading = '加拿大的补发配件履约服务如何开展？加拿大补发配件可走交叉转运点。'
    # A revised document can reverse the policy. The answer must follow the new source.
    sentence = '本次运输成本不会从后续凭单中扣除。'
    generic = f'问题: 运输成本如何结算？\n答案: {sentence}\n【条件】-\n【依据】{sentence}'
    cleaner = DummyDify(generic)
    pages = {'1': [{'type': 'text', 'text_content': heading}],
             '2': [{'type': 'text', 'text_content': sentence}]}
    rows = extract_from_pages(cleaner, sentence, pages, '新版手册.docx', [2, 2],
                              wayfair_document_rules('wayfair'))
    assert len(rows) == 1
    row = rows[0]
    for term in ('加拿大', '补发配件', '交叉转运'):
        assert term in row['q'] and term in row['a']
    assert row['source_quote'] == sentence and sentence in row['a']
    assert row['from_page'] == [1, 2]
    record = trans_qa_to_search_data(row)
    assert record['ext_info']['from_file_name'] == '新版手册.docx'
    assert record['ext_info']['source_quote'] == sentence
    assert record['ext_info']['from_page'] == [1, 2]
    assert heading in cleaner.calls[0]


def test_wayfair_evidence_filter_rejects_guesses_and_different_sections():
    from kdb.mining.common.generation.document_scope import check_evidence, scoped_clauses

    body = '零售商在退货时使用承运商账户。'
    valid = {'q': '退货时用什么账户？', 'a': f'退货时使用承运商账户。【条件】退货【依据】{body}'}
    missing = dict(valid, q='使用什么账户？')
    invented = dict(valid, a='退货时可退款。【条件】退货【依据】退货时可退款。')
    fee = dict(valid, a='费用由商家承担。【条件】-【依据】' + body)
    accepted, rejected = check_evidence([valid, missing, invented, fee], body)
    assert [r['q'] for r in accepted] == [valid['q']]
    assert rejected == [missing, invented, fee]
    assert scoped_clauses('售后订单的运输成本从凭单中扣款。', '加拿大补发配件曾经经过交叉转运。') == []


def test_wayfair_multichannel_and_small_parcel_clauses_do_not_supply_a_payer():
    from kdb.mining.common.generation.document_scope import extract_scoped_qa, wayfair_document_rules

    for body, terms, quote in [
        ('在处理 Wayfair 小型包裹时，使用 FedEx。装运要计入第三方计费账户，以获得相应的费率。',
         ('FedEx', '小型包裹'), '装运要计入第三方计费账户，以获得相应的费率。'),
        ('一件代发使用平台账户。如选择自提服务，多渠道项目允许第三方账户。'
         '选择平台以外的发货账户会产生额外费用。',
         ('自提', '多渠道', '第三方'), '选择平台以外的发货账户会产生额外费用。'),
    ]:
        rows = extract_scoped_qa(lambda prompt: [], body, '', '操作手册.docx', [1, 1],
                                 wayfair_document_rules('wayfair'))
        assert len(rows) == 1
        row = rows[0]
        assert all(t in row['q'] and t in row['a'] for t in terms)
        assert row['source_quote'] == quote and quote in row['a']
        assert '承担' not in row['a'] and row['from_page'] == [1, 1]


def test_wayfair_local_backend_keeps_later_pages_and_does_not_quote_the_file_name(tmp_path, monkeypatch):
    from kdb.mining.common.generation.long_qa import clear_pdf_json_content_local
    from kdb.mining.common.generation.document_scope import wayfair_document_rules
    from kdb.shared.clients import local_llm_adapter

    body = '在处理 Wayfair 小型包裹时，使用 FedEx。装运要计入第三方计费账户，以获得相应的费率。'
    pages = {'1': [{'type': 'text', 'text_content': '目录' * 35}],
             '2': [{'type': 'text', 'text_content': body}]}
    parsed = tmp_path / 'pages.json'
    parsed.write_text(json.dumps(pages, ensure_ascii=False), encoding='utf-8')
    monkeypatch.setattr(local_llm_adapter, 'request_knowledge_llm', lambda **kwargs: '{"qa":[]}')
    result = clear_pdf_json_content_local(str(parsed), str(tmp_path / 'qa.json'), None, '说明.docx',
                                          max_chars=70, document_rules=wayfair_document_rules('wayfair'))
    assert len(result) == 1 and result[0]['from_page'] == [2, 2]
    assert result[0]['source_quote'] in body


def test_wayfair_replay_skips_unverifiable_page_and_keeps_other_pages(monkeypatch, tmp_path, caplog):
    from kdb.mining.common.generation import long_qa

    monkeypatch.setattr(long_qa, 'split_segment_for_qa', lambda *args, **kwargs: [{'pages': [1, 1]}, {'pages': [2, 2]}])
    pages = _make_pages(2, text_len=1050)
    pages['2'][0]['text_content'] = '在处理 Wayfair 小型包裹时，使用 FedEx。装运要计入第三方计费账户，以享受运费费率。'
    pages['1'][0]['text_content'] *= 2
    source = tmp_path / 'document.json'
    source.write_text(json.dumps(pages, ensure_ascii=False), encoding='utf-8')
    invalid = DummyDify('问题: 运费由谁承担？\n答案: 总是由商家负责。【条件】-【依据】未给出的结论。')
    result = long_qa.clear_pdf_json_content(str(source), str(tmp_path / 'qa.json'),
                                            DummyDify(None), invalid, 'manual.docx',
                                            document_rules=long_qa.wayfair_document_rules('wayfair'))
    assert len(result) == 1 and result[0]['from_page'] == [2, 2]
    assert '第三方计费账户' in result[0]['source_quote']
    assert 'pages=[1, 1]' in caplog.text


def test_wayfair_scenarios_preserve_generic_topic_and_fee_query_intent():
    from kdb.mining.common.generation.document_scope import extract_scoped_qa, wayfair_document_rules

    definition = '补发配件是用于解决原产品问题的配件。'
    cost = '加拿大订单的运费将从凭单扣回。'
    question = '在加拿大处理订单时，运费如何结算？'
    raw = [
        {'q': '补发配件是什么？', 'a': f'{definition}【条件】-【依据】{definition}'
                                      '【场景】补发配件【焦点】配件【短问】什么是配件？'},
        {'q': question, 'a': f'{cost}【条件】加拿大【依据】{cost}'
                             '【场景】加拿大【焦点】运费【短问】运费由谁承担？'},
    ]
    calls = []

    def extract(prompt):
        calls.append(prompt)
        if len(calls) == 1:
            return [dict(row, from_file_name='来源.docx', from_page=[1, 1]) for row in raw]
        return [{'q': question, 'a': '【场景】-【焦点】运费【短问】运费由谁承担？'},
                {'q': '补发配件是什么？', 'a': '【场景】-【焦点】补发配件【短问】什么算补发配件？'}]

    rows = extract_scoped_qa(extract, definition + cost, '', '来源.docx', [1, 1],
                             wayfair_document_rules('wayfair'))
    assert [r['source_quote'] for r in rows] == [definition, cost]
    assert [r['a'] for r in rows] == [definition, cost]
    assert rows[0]['scenario_tags'] == [] and not rows[0].get('scope_qualified')
    assert rows[0]['synonyms_title'] == ['什么算补发配件？']
    assert rows[1]['scenario_tags'] == ['加拿大'] and rows[1]['scope_qualified']
    assert rows[1]['synonyms_title'] == ['运费如何结算？']
    assert rows[1]['wayfair_source_conditions'] == ['加拿大']


def test_wayfair_short_alias_repair_keeps_same_title_sources_separate_and_unmapped_conditions():
    from kdb.mining.common.generation.document_scenarios import annotate_scenarios

    question = '试点批次的出库单如何核对？'
    rows = [dict(q=question, a='试点批次按' + method + '核对出库单。', from_page=[page, page],
                 from_file_name='来源.docx', source_quote=method, _source_conditions=['试点批次'])
            for page, method in [(1, '仓库记录'), (2, '清点记录')]]
    calls = []

    def repair(prompt):
        calls.append(prompt)
        assert ('仓库记录' in prompt) != ('清点记录' in prompt)
        alias = '怎样核对出库单？' if '仓库记录' in prompt else '出库单该如何核对？'
        return [{'q': question, 'a': '【场景】-【焦点】出库单【短问】' + alias}]

    annotate_scenarios(rows, {}, repair)
    assert len(calls) == 2
    assert all(row['synonyms_title'] == ['出库单如何核对？'] for row in rows)
    assert [row['source_quote'] for row in rows] == ['仓库记录', '清点记录']
    assert all(row['scope_qualified'] and row['scenario_tags'] == [] for row in rows)


def test_wayfair_source_clause_tags_and_alias_survive_annotation_outage():
    from kdb.mining.common.generation.document_scope import extract_scoped_qa, wayfair_document_rules

    heading = '加拿大的补发配件履约服务如何开展？加拿大补发配件可走交叉转运点。'
    sentence = '本次运输成本不会从后续凭单中扣除。'

    def request(prompt):
        if '以下是文档里已经核实的问答' in prompt:
            raise RuntimeError('模型暂时不可用')
        return []

    rows = extract_scoped_qa(request, sentence, heading, '来源.docx', [2, 2], wayfair_document_rules('wayfair'))
    assert len(rows) == 1
    row = rows[0]
    assert row['source_quote'] == sentence and row['from_page'] == [1, 2]
    assert set(row['scenario_tags']) >= {'加拿大', '补发配件'} and row['scope_qualified']
    assert row['synonyms_title'] == ['运费如何结算？']


def test_wayfair_country_alias_keeps_warehouse_restriction_question():
    from kdb.mining.common.generation.document_scenarios import _fallback_question

    question = '加拿大客户的订单发货仓库有何限制？'
    assert _fallback_question(question, {'加拿大': ('加拿大',)}) == '客户的订单发货仓库有何限制？'


def test_wayfair_scoped_caxd_canonical_term_requires_matching_section():
    from kdb.mining.common.generation.document_scope import extract_scoped_qa, wayfair_document_rules

    prefix = '加拿大的补发配件履约服务如何开展？该批补发配件将送至加拿大交叉转运（CAXD）点。'
    sentence = '本次运输成本不会从后续凭单中扣除。'
    rules = wayfair_document_rules('wayfair')
    row, = extract_scoped_qa(lambda p: [], sentence, prefix, '补发配件.docx', [2, 2], rules)
    assert set(row['scenario_tags']) == {'加拿大', '补发配件', '加拿大交叉转运'}
    assert '加拿大交叉转运' in row['q'] and '加拿大交叉转运' in row['a']
    assert row['source_quote'] == sentence and row['synonyms_title'] == ['运费如何结算？']
    assert extract_scoped_qa(lambda p: [], sentence, '另一项目使用加拿大交叉转运点。', '其他.docx', [2, 2], rules) == []


def test_wayfair_pickup_carrier_scope_does_not_merge_account_fee_or_next_section():
    from kdb.mining.common.generation.document_scope import extract_scoped_qa, wayfair_document_rules

    heading = '多渠道项目支持一件代发和自提（第三方发货账户）。一件代发 vs. 自提。\n如选择自提服务，托运人承担运输责任。'
    carrier = '如您倾向于使用第三方账户发货，请注意，多渠道项目仅支持使用经 Wayfair 批准的承运商装运。'
    fee = '选择 Wayfair 以外的发货账户将产生额外费用。'
    broad = {'q': '使用第三方账户发货时，对承运商有什么要求？',
             'a': '仅支持使用经 Wayfair 批准的承运商装运。【条件】-【依据】仅支持使用经 Wayfair 批准的承运商装运。'}
    rows = extract_scoped_qa(lambda p: [broad], carrier + fee, heading,
                             '多渠道项目政策.docx', [2, 2], wayfair_document_rules('wayfair'))
    assert len(rows) == 2 and all(row['q'] != broad['q'] for row in rows)
    assert {r['source_quote'] for r in rows} == {carrier, fee}
    for row in rows:
        assert set(row['scenario_tags']) >= {'自提', '多渠道项目', '第三方发货账户'}
        assert all(x in row['q'] and x in row['a'] for x in ('自提', '多渠道', '第三方发货账户'))
        assert row['from_page'] == [1, 2]
    assert rows[0]['synonyms_title'] == ['对承运商的选择有什么要求？']
    assert rows[1]['synonyms_title'] == ['发货账户涉及哪些费用？']
    assert extract_scoped_qa(lambda p: [], '\n资格\n' + carrier, heading,
                             '多渠道项目政策.docx', [2, 2], wayfair_document_rules('wayfair')) == []


def test_wayfair_placeholder_evidence_and_headings_trigger_source_retry():
    from kdb.mining.common.generation.document_scope import check_evidence, extract_scoped_qa, wayfair_document_rules

    source = '1. 2. 3. 10. （12） 十二、 III. 第十项 - — / N/A 原文未提及 标号 允。实际说明写明可在后台下载装运标签。'
    q = '如何下载装运标签？'
    quote = '可在后台下载装运标签。'
    bad = [{'q': q, 'a': f'{quote}【条件】-【依据】{value}'} for value in
           ['-', '—', '/', '1.', '2.', '3.', '10.', '（12）', '十二、', 'III.', '第十项', 'N/A', '原文未提及', '允']]
    good = {'q': q, 'a': f'{quote}【条件】-【依据】{quote}', 'from_file_name': '手册', 'from_page': [1, 1]}
    bad.extend([dict(good, q='解决方案'), dict(good, q='步骤\n问题：解决方案'),
                dict(good, q='为什么未收到订单？\n解决方案：需要下载标签吗？'),
                dict(good, q='How do I get labels?\nSolutions: What about returns?')])
    assert check_evidence(bad, source) == ([], bad)
    calls = []
    def repair(prompt):
        calls.append(prompt)
        return [bad[0]] if len(calls) == 1 else [good]
    rows = extract_scoped_qa(repair, source, '', '手册', [1, 1], wayfair_document_rules('wayfair'))
    assert len(rows) == 1 and rows[0]['source_quote'].endswith(quote)
    assert '只修复' in calls[1]


def test_wayfair_alias_verification_keeps_roles_polarity_definition_and_original_clause():
    from kdb.mining.common.generation.document_scenarios import annotate_scenarios, load_scenario_catalog

    examples = [
        ('在什么情况下，供应商无法控制客诉解决方案的结果？', '', '供应商什么时候可以控制客诉解决方案的结果？',
         '在哪些情况下，供应商无法控制客诉解决方案的结果？'),
        ('账户经理会提供什么信息来帮助供应商规划配件库存？', '', '供应商如何规划配件库存？',
         '账户经理会提供哪些信息来帮助供应商规划配件库存？'),
        ('补发配件的定义是什么？', '补发配件', '定义是什么？', '什么算补发配件？'),
        ('供应商如何确保补发配件成功运输至加拿大交叉转运点？', '补发配件|加拿大|加拿大交叉转运', '供应商如何确保成功运输至？',
         '供应商如何确保配件成功运达？'),
        ('与补发整件不同，补发配件采购订单提供哪些国际运输选项？', '补发配件|补发整件', '与不同，采购订单提供哪些国际运输选项？',
         '配件采购订单提供哪些国际运输选项？'),
        ('非定制 SKU 的补发配件请求，供应商可将订单的补货时间延长多久？', '补发配件', '',
         '供应商可将订单的补货时间延长多久？'),
        ('“补发配件设置 (Replacement Part Settings)”工具有什么用途？', '补发配件', '配件设置工具有什么用途？',
         '“补发配件设置 (Replacement Part Settings)”工具有哪些用途？'),
    ]
    for question, labels, alias, expected in examples:
        row = dict(q=question, a=question, source_quote=question, from_file_name='手册', from_page=[1, 1],
                   _scenario_markers={'场景': labels or '-', '焦点': '', '短问': alias})
        annotate_scenarios([row], load_scenario_catalog(), lambda _: [])
        assert row['synonyms_title'] == [expected] and row['scope_free_question_verified'] is True


def test_wayfair_unverified_free_rewrite_never_receives_verified_flag():
    from kdb.mining.common.generation.document_scenarios import annotate_scenarios

    q = '谁来核对出库记录？'
    for alias, should_pass in [('谁来核对出库记录呢？', True), ('出库记录有什么作用？', False)]:
        row = dict(q=q, a='由仓库核对出库记录。', source_quote='由仓库核对出库记录。', from_file_name='手册',
                   from_page=[1, 1], _scenario_markers={'场景': '-', '焦点': '出库记录', '短问': alias})
        annotate_scenarios([row], {}, lambda _: [])
        assert row.get('scope_free_question_verified', False) is should_pass
        assert row['synonyms_title'] == ([alias] if should_pass else [])


def test_wayfair_generic_question_keeps_business_action_after_removing_scope():
    from kdb.mining.common.generation.document_scenarios import annotate_scenarios, load_scenario_catalog

    cases = [
        ('供应商在打包 Wayfair 小型包裹时，应遵循什么准则？', '小型包裹', '应遵循什么准则？', '打包'),
        ('什么是“一件代发”服务？', '一件代发', '什么是服务？', '“一件代发”'),
        ('Wayfair 小型包裹发货的仓库有何要求？', '-', '', '仓库'),
        ('Wayfair 要求所有货物从何处发货？', '-', '', '发货'),
        ('使用 ShipStation、ProShip 和 Descartes 处理 Wayfair 订单时，需要注意什么？', '-', '', 'ShipStation'),
        ('对于零售商数量或订单量，多渠道项目有何限制？', '-', '', '订单量'),
        ('补发配件的资格条件取决于什么？', '-', '', '资格条件'),
        ('关于补发配件的工单有何注意事项？', '-', '', '工单'),
        ('Wayfair Cranbury CAXD 的地址是什么？', '-', '', '地址在哪里'),
        ('这项政策的总体影响是什么？', '-', '', '总体影响有哪些'),
    ]
    for question, labels, weak, must_keep in cases:
        row = dict(q=question, a=question, source_quote=question, from_page=[1, 1], from_file_name='手册',
                   _source_conditions=['小型包裹'] if labels == '小型包裹' else [],
                   _scenario_markers={'场景': labels, '短问': weak, '焦点': '准则'})
        annotate_scenarios([row], load_scenario_catalog(), lambda _: [])
        assert row['scope_free_question_verified']
        alias, = row['synonyms_title']
        assert must_keep in alias and alias != question
        if labels == '小型包裹':
            assert '小型包裹' not in alias


def test_wayfair_policy_heading_restores_both_formal_fields_and_leaves_source_quote_unchanged():
    from kdb.mining.common.generation.document_scope import extract_scoped_qa, wayfair_document_rules

    sentence = '未经授权，请勿为任何货件投保或申报价值。'
    heading = '如何使用 FedEx 处理小型包裹：\n小型包裹运输政策\n在处理 Wayfair 小型包裹时：\n●\n'
    q = 'Wayfair 是否允许供应商为货件投保或申报价值？'
    item = {'q': q, 'a': sentence + '【条件】-【依据】' + sentence + '【场景】-【焦点】货件【短问】货件可以投保吗？',
            'from_file_name': '订单管理.docx', 'from_page': [2, 2]}
    rows = extract_scoped_qa(lambda _: [item], sentence, heading, '订单管理.docx', [2, 2],
                             wayfair_document_rules('wayfair'))
    row, = rows
    assert row['q'].startswith('按小型包裹运输政策') and row['a'].startswith('按小型包裹运输政策')
    assert row['source_quote'] == sentence and row['from_page'] == [1, 2]
    assert row['scenario_tags'] == ['小型包裹'] and row['scope_free_question_verified']
    row, = extract_scoped_qa(lambda _: [item], '物流服务商账户设置\n' + sentence, heading, '订单管理.docx',
                             [2, 2], wayfair_document_rules('wayfair'))
    assert '小型包裹' not in row['q'] and row['source_quote'] == sentence


def test_wayfair_fee_asked_about_remains_in_short_question():
    from kdb.mining.common.generation.document_scenarios import annotate_scenarios, load_scenario_catalog

    cases = [
        ('美国和加拿大多渠道装运的旺季附加费是如何收取的？', '美国|加拿大|多渠道项目|附加费', '旺季附加费', '附加费'),
        ('美国燃油附加费的计算参考什么？', '美国|附加费', '燃油附加费', '附加费'),
        ('加拿大订单的取件费由谁承担？', '加拿大|取件费', '取件费', '取件费'),
        ('一件代发旺季附加费是否享受阶梯折扣？', '一件代发|附加费', '旺季附加费', '附加费'),
        ('关于全球需签名服务的费率，适用哪些币种和计费单位？', '-', '需签名服务的费率', None),
    ]
    for q, tags, focus, protected in cases:
        row = dict(q=q, a=q, source_quote=q, from_page=[1, 1], from_file_name='手册',
                   _source_conditions=['全球', '需签名服务'] if tags == '-' else [],
                   _scenario_markers={'场景': tags, '短问': '', '焦点': ''})
        annotate_scenarios([row], load_scenario_catalog(), lambda _: [])
        short, = row['synonyms_title']
        assert row['scope_free_question_verified'] and focus in short
        assert protected not in row['scenario_tags']


def test_wayfair_answer_must_complete_its_list_and_answer_the_quantity_asked():
    from kdb.mining.common.generation.document_scope import check_evidence, extract_scoped_qa, wayfair_document_rules

    size = '输入外包装箱所有的尺寸信息。'
    weight = '使用每个包装箱的产品净重加上包装材料重量，而非体积重量。'
    opening = '向物流服务商登记您的发货信息时，您需要：'
    complete = opening + '提供收货地址，并核对运单。'
    body = size + weight + complete

    def candidate(q, answer, proof):
        return dict(q=q, a=f'{answer}【条件】-【依据】{proof}', from_file_name='包裹手册.docx', from_page=[2, 2])

    bad = [candidate('输入外包装箱的尺寸信息时应遵循什么原则？', weight, size + weight),
           candidate('登记发货信息时需要什么？', opening, opening)]
    repaired = [candidate(bad[0]['q'], size, size), candidate(bad[1]['q'], complete, complete)]
    valid_weight = candidate('输入外箱重量时如何选择净重或体积重量？', weight, weight)
    accepted, rejected = check_evidence(bad + [valid_weight], body)
    assert [item['q'] for item in accepted] == [valid_weight['q']] and rejected == bad
    def extract(prompt):
        return repaired if '只修复下列候选问题' in prompt else bad
    rows = extract_scoped_qa(extract, body, '', '包裹手册.docx', [2, 2], wayfair_document_rules('wayfair'))
    assert [r['source_quote'] for r in rows] == [size, complete]


def test_wayfair_field_report_phone_and_label_questions_keep_the_business_object():
    from kdb.mining.common.generation.document_scenarios import _fallback_question

    cases = [
        ('发货信息中务必包含什么信息？', {}, ('务必', '发货信息', '包含哪些信息')),
        ('打印提单时，托运人字段和货运信息应确保什么？', {}, ('打印提单', '托运人字段', '货运信息', '符合哪些要求')),
        ('FedEx Ship Manager® 的客户技术支持电话是多少？', {}, ('FedEx Ship Manager®', '客户技术支持', '电话')),
        ('Wayfair 要求供应商每日向 FedEx 发送什么报告？', {}, ('供应商', '每日', 'FedEx', '报告')),
        ('小型包裹装运时，发货人账号和地址应如何设置？', {'小型包裹': ('小型包裹',)}, ('账号', '地址', '设置')),
        ('为 Wayfair 小型包裹生成标签时，应使用哪种重量？', {'小型包裹': ('小型包裹',)}, ('生成标签', '重量')),
    ]
    for question, selected, retained in cases:
        short = _fallback_question(question, selected)
        assert short and short != question and all(term in short for term in retained)


def test_wayfair_short_question_preserves_deadline_purpose_and_binding_document():
    from kdb.mining.common.generation.document_scenarios import _fallback_question

    cases = [
        ('提前发货通知（ASN）应何时传输？', '提前发货通知（ASN）应什么时候传输？'),
        ('选择“可以取件”日期后，应在何时之前登记订单？', '选择“可以取件”日期后，应在什么时间之前登记订单？'),
        ('确认仓库位置的下拉菜单用于什么？', '确认仓库位置的下拉菜单有什么用途？'),
        ('Wayfair 提单政策规定，什么样的提单才具有法律约束力？', 'Wayfair 提单政策规定，哪种提单才具有法律约束力？'),
    ]
    for q, expected in cases:
        assert _fallback_question(q, {}) == expected


def test_wayfair_price_and_delivery_roles_are_independent_and_page_grounded(monkeypatch):
    from kdb.mining.common.generation import document_scope

    pages = {
        '1': [{'type': 'text', 'text_content': '基础成本（也称为供货价 (ABC)）。\n'
               '平台与合作伙伴采用的是寄售模式。您需要向平台设定一个基础成本。基础成本是指采购的单价。'
               '随后，收货方将承担运输费用（包括送至门店），并设定网站上的零售价格。'
               '运作示例如下：假设商品报价为 $100。收货方承担从北方仓库到客户的运输费用。'}],
        '2': [{'type': 'text', 'text_content': '成本构成：供应商考虑入仓费用和利润。'}],
    }
    rules = document_scope.wayfair_document_rules('wayfair')
    body = '\n'.join(rows[0]['text_content'] for rows in pages.values())
    monkeypatch.setattr(document_scope, 'annotate_scenarios', lambda *args: None)
    rows = document_scope.extract_scoped_qa(lambda prompt: [], body, '', '新项目.docx', [1, 2], rules, pages)
    assert len(rows) == 5
    assert all(r['from_page'] == [1, 1] and r['source_quote'] in pages['1'][0]['text_content'] for r in rows)
    setter, definition, payer, retail, route = rows
    assert '合作伙伴' in setter['a'] and 'ABC' in setter['q'] and 'ABC' in setter['source_quote']
    assert '采购的单价' in definition['a']
    assert '送至门店' in payer['q'] and '收货方将承担运输费用（包括送至门店），并设定网站上的零售价格。' in payer['a']
    assert '零售价格' in retail['q'] and retail['a'] == payer['a']
    assert '示例' in route['q'] and '北方仓库到客户' in route['a'] and '$100' not in route['a']
    assert all('收货方' not in r['q'] for r in rows)


def test_wayfair_price_source_fallback_preserves_ambiguity_and_section_boundaries():
    from kdb.mining.common.generation.document_responsibilities import responsibility_rows
    unsupported = ('合作伙伴与商家采用的是寄售模式。商家可能承担运输费用。商家不承担运输费用。'
                   '仓储费用如何收取？货主承担运输费用。')
    assert responsibility_rows(unsupported, '政策.docx', 1, []) == []
    assert responsibility_rows('商家承担货运费用。', '政策.docx', 2, []) == []
    delegated = ('双方采用寄售模式。平台负责通知供应商支付运输费用。'
                 '平台负责协调运输，并让供应商承担运输费用。')
    assert responsibility_rows(delegated, '政策.docx', 1, []) == []
    quote = '收货方承担维修费用。'
    covered = [{'q': '在代理模式下，维修费用由谁承担？', 'a': '在代理模式下，由收货方承担。',
                'source_quote': quote}]
    assert not responsibility_rows('双方采用代理模式。' + quote, '政策.docx', 1, covered)

def test_wayfair_role_page_keeps_example_amounts_and_observations_in_scope():
    from kdb.mining.common.generation.document_scope import check_evidence
    source = ('定价示例如下：假设商品报价 $30。采购方按协议支付 $30。'
              '我们发现，这些商家往往会选择降价。没有了。以上就是全部内容！')
    def row(q, a, quote):
        return {'q': q, 'a': f'{a}【条件】-【依据】{quote}', 'from_page':[1, 1]}
    rows = [
        row('采购方会支付多少？', '采购方按协议支付 $30。', '采购方按协议支付 $30。'),
        row('定价示例中采购方会支付多少？', '示例中采购方按协议支付 $30。', '采购方按协议支付 $30。'),
        row('对商家有什么建议？', '这些商家往往会选择降价。', '我们发现，这些商家往往会选择降价。'),
        row('还要注意哪些其他事项？', '没有了。以上就是全部内容！', '没有了。以上就是全部内容！'),
    ]
    accepted, rejected = check_evidence(rows, source)
    assert [r['q'] for r in accepted] == [rows[1]['q']]
    assert len(rejected) == 3

def test_wayfair_common_question_aliases_preserve_word_and_modal_boundaries():
    from kdb.mining.common.generation.document_scenarios import _fallback_question, _same_intent
    cases = [
        ('Wayfair 如何处理供应商设定的基础成本？', 'Wayfair 怎样处理供应商设定的基础成本？',
         'Wayfair 如哪里理供应商设定的基础成本？'),
        ('在基础成本中预留过多利润空间会对供应商产生什么影响？',
         '在基础成本中预留过多利润空间会对供应商产生哪些影响？',
         '在基础成本中预留过多利润空间会对供应商会带来哪些影响？'),
    ]
    for question, wanted, malformed in cases:
        assert _fallback_question(question, {}) == wanted
        assert not _same_intent(question, malformed, {}, source_derived=True)
    assert _fallback_question('商品从何处发货？', {}) == '商品从哪里发货？'
