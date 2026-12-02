from kdb.mining.common.generation.document_answers import extractive_answer, original_page_text
from kdb.mining.common.generation.document_scope import check_evidence, extract_scoped_qa


def test_copied_sentence_restores_chinese_and_english_parties_negation_and_wraps():
    for q, body, excerpt in (
        ('谁设定零售价？', 'Wayfair 负责设定网站上的零售价格。', '设定网站上的零售价格。'),
        ('Who pays?', 'The supplier pays the pickup fee.', 'pays the pickup fee.'),
        ('What may be charged?', 'An approved carrier may not charge a fee of $32.28.', 'charge a fee of $32.28.'),
        ('哪些零售商能使用账户？', '仅已登记的\n零售商可以使用本账户。', '仅已登记的'),
        ('订单发货前有哪些要求？', '供应商只需确保产品库存充足、正确打包并加贴标签，然后按时发货即可。', '正确打包并加贴标签，然后按时发货即可。'),
    ):
        answer, quote = extractive_answer(q, excerpt, excerpt, body, '', [])
        assert quote == body and answer == body.replace('\n', '')
    assert not extractive_answer('Who pays?', 'Wayfair pays.', 'The supplier pays the pickup fee.',
                                 'The supplier pays the pickup fee.', '', [])


def test_whole_lists_tables_footnotes_and_standalone_pdf_bullets():
    items = '费用：\n1. 仓储费。\n2. 配送费。\n3. 燃油费。'
    assert not extractive_answer('有哪些费用？', '配送费。', '配送费。', items, '', [])
    assert extractive_answer('有哪些费用？', items, items, items, '', []) == (items, items)
    body = '●\n固定费用为 5 欧元。\n*仅限超重订单。\n●\n优惠金额另列。'
    a, quote = extractive_answer('固定费用是多少？', '固定费用为 5 欧元。', '固定费用为 5 欧元。', body, '', [])
    assert a == quote == '固定费用为 5 欧元。\n*仅限超重订单。'
    table = '费目表\n| 服务 | 收费 |\n| 托管 | $15 |\n| 自提 | $32 |\n*仅限试点。'
    assert not extractive_answer('有哪些费用？', '| 托管 | $15 |', '| 托管 | $15 |', table, '', [])


def test_partial_double_question_is_repaired_or_reported_without_losing_good_rows(caplog):
    fee = '运费：所有订单均计入指定运输账户。'
    pickup = '包裹取件：商家负责每日取件，并支付取件费用。'
    other = '标签可以在后台打印。'
    both = '订单计入哪些运输账户，包裹每日取件由谁支付？'
    good = dict(q='在哪里打印标签？', a=f'{other}【条件】-【依据】{other}', from_page=[1, 1])
    bad = dict(q=both, a=f'{pickup}【条件】包裹【依据】{pickup}', from_page=[1, 1])
    rows = extract_scoped_qa(lambda _: [bad, good], fee + pickup + other, '', '条款.docx',
                             [1, 1], '原文规则')
    assert [r['q'] for r in rows] == [good['q']]
    assert '条款.docx' in caplog.text and both in caplog.text and 'pages=[1, 1]' in caplog.text


def test_translated_items_use_original_evidence_and_do_not_pass_off_translation_as_source():
    pages = {'1': [dict(type='text', text_content='供应商可能付款。', ori_text_content='Suppliers may pay.',
                        is_translate=1), dict(type='text', text_content='中文原文。', is_translate=0),
                   dict(type='text', text_content='既有译文、原文缺失', is_translate=1)]}
    assert [p['text_content'] for p in original_page_text(pages)['1']] == ['Suppliers may pay.', '中文原文。', '']
    row = dict(q='Who may pay?', a='Suppliers may pay.【条件】-【依据】Suppliers may pay.')
    ok, rejected = check_evidence([row], pages['1'][0]['text_content'])
    assert not rejected and ok[0]['a'] == 'Suppliers may pay.' == ok[0]['source_quote']


def test_duplicate_short_quote_cannot_install_other_countrys_limit():
    statement = '如果订单需要签名，将收取服务费。'
    page = '规定适用于加拿大和英国。\n加拿大：' + statement + '但是每单上限为 5 加元。\n英国：' + statement + '但是每单上限为 8 英镑。'
    assert not extractive_answer('英国何时收费？', statement, statement, page, '', ['英国'])
    full = '英国：' + statement + '但是每单上限为 8 英镑。'
    assert extractive_answer('英国何时收费？', full, full, page, '', ['英国']) == (full, full)


def test_explicit_policy_list_recovers_missing_items_and_limits_scope_to_the_section():
    from kdb.mining.common.generation.document_answers import complete_policy_list
    pages = {'1': [dict(type='text', text_content='以下要求适用于试点地区的合作伙伴：\n●\n交接：每日交接，不得拆分。\n●\n运输单据：')],
             '2': [dict(type='text', text_content='●\n标签：须附正本或副本。\n注：国际订单必须附两份。\n\n另一小节\n●\n费用：不同政策。')]}
    rows = []
    complete_policy_list(rows, pages, '手册', [1, 2])
    assert len(rows) == 2 and '运输单据' in rows[1]['q']
    assert rows[0]['source_quote'] == '交接：每日交接，不得拆分。'
    assert rows[1]['source_quote'] == '标签：须附正本或副本。\n注：国际订单必须附两份。'
    assert rows[0]['from_page'] == [1, 1] and rows[1]['from_page'] == [1, 2]
    assert all('试点地区的合作伙伴' in r['a'] and '试点地区的合作伙伴' in r['q'] for r in rows)


def test_cross_page_question_list_preserves_five_items_but_excludes_independent_note():
    from kdb.mining.common.generation.document_answers import complete_policy_list
    pages = {'1': [dict(type='text', text_content='定价应包含哪些因素？\n制单方通常会考虑以下因素：\n• 生产\n• 仓储\n• 人工\n• 配送')],
             '2': [dict(type='text', text_content='• 特殊服务（如适用）\n 注意：客户必须自行联系售后。\n\n后续说明')]}
    rows = []
    complete_policy_list(rows, pages, '价表', [1, 1])
    row, = rows
    assert row['a'] == row['source_quote'] == '制单方通常会考虑以下因素：\n• 生产\n• 仓储\n• 人工\n• 配送\n• 特殊服务（如适用）'
    assert row['from_page'] == [1, 2]
    note = '客户必须自行联系售后。'
    a, quote = extractive_answer('谁要联系售后？', note, note, pages['2'][0]['text_content'], '', [])
    assert a == quote == '注意：' + note


def test_original_bullet_is_not_a_second_unscoped_copy_and_question_names_the_item():
    from kdb.mining.common.generation.document_answers import complete_policy_list
    statement = '多件货物运输：除非另有要求，应完整发运。'
    page = '以下要求适用于代发订单：\n●\n' + statement
    rows = [dict(q='订单的发货有什么要求？', a=statement, source_quote='●\n' + statement, _source_conditions=[])]
    complete_policy_list(rows, {'1':[dict(type='text', text_content=page)]}, '手册', [1, 1])
    row, = rows
    assert '代发订单' in row['q'] and '多件货物运输' in row['q']
    assert '代发订单' in row['a'] and row['source_quote'] == statement
