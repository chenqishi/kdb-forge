from kdb.mining.common.generation.document_headings import package_policy_scope


def test_package_scope_stops_at_next_section_and_preserves_wrapped_source():
    body = """订单管理_小型和大型包裹
概述：
供应商须准时发货。
小型包裹运输政策
在处理 Wayfair 小型包裹时：
●
所有货物必须从已在 Wayfair 登记的仓库发货，并确保每个外包装箱的标签打
印清晰、质量合格。
●
未经授权，请勿为任何货件投保或申报价值。
物流服务商账户设置
如需设置 FedEx 账户，请按照此处提供的步骤操作。
如何使用 Wayfair 处理大型包裹
账单：
Wayfair 将直接与物流服务商对接大型包裹装运的所有账单。
“发货”地址：
请填写仓库地址。"""
    assert package_policy_scope('供应商须准时发货。', body) == ''
    assert package_policy_scope('每个外包装箱的标签打印清晰、质量合格。', body) == '小型包裹'
    assert package_policy_scope('未经授权，请勿为任何货件投保或申报价值。', body) == '小型包裹'
    assert package_policy_scope('如需设置 FedEx 账户', body) == ''
    assert package_policy_scope('与物流服务商对接大型包裹装运的所有账单', body) == '大型包裹'
    assert package_policy_scope('请填写仓库地址。', body) == '大型包裹'


def test_previous_page_can_supply_heading_but_never_the_quote():
    previous = '小型包裹运输政策\n仅限上一页的内容。'
    assert package_policy_scope('供应商必须确认。', '供应商必须确认。', previous) == '小型包裹'
    assert package_policy_scope('仅限上一页', '供应商必须确认。', previous) == ''
    assert package_policy_scope('供应商必须确认。', '退货政策\n供应商必须确认。', previous) == ''
    assert package_policy_scope('供应商必须确认。', '客户退货\n供应商必须确认。', previous) == ''


def test_ambiguous_or_cross_section_quote_does_not_inherit_policy():
    text = '小型包裹运输政策\n费用按凭单结算。\n大型包裹运输政策\n费用按凭单结算。'
    assert package_policy_scope('费用按凭单结算。', text) == ''
    assert package_policy_scope('结算。大型包裹运输政策', text) == ''
    assert package_policy_scope('a missing quote', text) == ''
    assert package_policy_scope('采取这些措施。', '参见“小型包裹运输政策”。\n采取这些措施。') == ''


def test_large_parcel_addresses_keep_verified_parent_across_page_break_until_next_heading():
    from kdb.mining.common.generation.document_scope import check_evidence

    previous = ('如何使用 Wayfair 处理大型包裹\n账单：\n'
                'Wayfair 将直接与物流服务商对接大型包裹装运的所有账单。\n“发货”地址：')
    ship_from = '确保所有仓库位置均在合作伙伴主页上。选择 Wayfair 指定的正确发货地点。'
    ship_to = '使用提单“收货”地址，确保运送路线无误。'
    other = '登录 Partner Home 后台，打开订单。'
    body = f'{ship_from}\n“收货”地址：\n{ship_to}\n创建装箱单、提单和外包装箱标签\n{other}'
    for title, quote in [('Wayfair 大型包裹运输的“发货”地址要求是什么？', ship_from),
                         ('大型包裹装运的“发货”地址需要确保什么？', ship_from),
                         ('Wayfair 大型包裹运输的“收货”地址有什么要求？', ship_to)]:
        item = dict(q=title, a=quote + '【条件】-【依据】' + quote, from_page=[5, 5])
        rows, rejected = check_evidence([item], body, previous)
        row, = rows
        assert not rejected and row['q'] == title and row['a'].startswith('按大型包裹运输政策，')
        assert row['_clause_conditions'] == ['大型包裹']
        assert row['from_page'] == [4, 5] and row['source_quote'] == quote
    assert not package_policy_scope(other, body, previous)
    assert not package_policy_scope(ship_to, body)
    assert not package_policy_scope(ship_from, '“发货”地址：\n' + ship_from)


def test_package_restriction_needs_a_matching_heading_or_direct_quote():
    from kdb.mining.common.generation.document_scope import check_evidence

    answer = '所有仓库位置均需在合作伙伴主页上登记。'
    title = '大型包裹的仓库地址要求是什么？'
    item = dict(q=title, a=answer + '【条件】-【依据】' + answer,
                from_file_name='大型包裹政策.docx', from_page=[5, 5])
    assert check_evidence([item], '大型包裹运输政策\n退货指南\n' + answer) == ([], [item])
    assert check_evidence([item], '小型包裹运输政策\n' + answer) == ([], [item])
    quote = '大型包裹的仓库位置均需在合作伙伴主页上登记。'
    item['a'] = answer + '【条件】-【依据】' + quote
    assert check_evidence([item], '小型包裹运输政策\n' + quote) == ([], [item])
    rows, rejected = check_evidence([item], quote, '上一页的一般操作说明。')
    assert not rejected and rows[0]['a'].startswith('按大型包裹运输政策，')
    assert rows[0]['from_page'] == [5, 5]


def test_package_definition_and_comparison_are_topics():
    from kdb.mining.common.generation.document_scope import check_evidence

    for title, answer in [('什么是大型包裹？', '指符合尺寸或重量门槛的货件。'),
                          ('小型包裹与大型包裹如何区别？', '两者按照运输要求和重量门槛区分。'),
                          ('如何区分小型包裹与大型包裹？', '两者按照运输要求和重量门槛区分。'),
                          ('大型和小型包裹在运输上有何不同？', '两者有不同的运输要求。')]:
        item = dict(q=title, a=answer + '【条件】-【依据】' + answer, from_page=[1, 1])
        rows, rejected = check_evidence([item], '大型包裹运输政策\n' + answer)
        assert not rejected and rows[0]['q'] == title and rows[0]['a'] == answer
        assert rows[0]['_clause_conditions'] == []
