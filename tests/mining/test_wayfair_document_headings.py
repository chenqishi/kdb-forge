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
    assert package_policy_scope('请填写仓库地址。', body) == ''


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
