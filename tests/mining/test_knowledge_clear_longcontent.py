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
    assert [row['synonyms_title'] for row in rows] == [['怎样核对出库单？'], ['出库单该如何核对？']]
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
