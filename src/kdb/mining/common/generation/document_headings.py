"""Locate quoted text under a verified package policy heading in Wayfair documents."""
from bisect import bisect_right
import re


_PACKAGE_HEADINGS = {
    '小型包裹运输政策': '小型包裹',
    '在处理wayfair小型包裹时': '小型包裹',
    '大型包裹运输政策': '大型包裹',
    '在处理wayfair大型包裹时': '大型包裹',
    '如何使用wayfair处理大型包裹': '大型包裹',
}
# These standalone headings start adjacent sections in the source document.
_OTHER_HEADINGS = {
    '物流服务商账户设置', '推荐的发货解决方案', '登记和打印您的运单', '追踪期望说明',
    '“发货”地址', '“收货”地址', '创建装箱单、提单和外包装箱标签', '打印提单（bol）',
    '自定义提单', '排障小贴士', '常见问题', '概述', '订单流程',
}
_LARGE_PARCEL_SUBHEADINGS = {'账单', '“发货”地址', '“收货”地址'}


def package_question_scope(question):
    """Separate a stated package qualifier from a definition or comparison topic."""
    title = ''.join(question.split()).strip('？?').casefold()
    packages = re.findall(r'[大小]型包裹', title)
    if not packages:
        return ''
    if (re.search(r'[大小]型(?:包裹)?[与和跟及、][大小]型包裹', title)
            or len(set(packages)) == 2) and re.search(r'区别|区分|分辨|异同|差别|差异|不同|对比|比较|分别|一样|相同', title):
        return None
    package = packages[0]
    name = rf'(?:wayfair的?)?[“「"]?{package}[”」"]?'
    if re.fullmatch(rf'(?:什么(?:是|算|叫)|何谓|如何定义){name}|'
                    rf'{name}(?:的(?:定义|含义))?(?:是什么|是什么意思|指什么|是指什么|指的是什么|有何含义|如何定义|怎么定义)', title):
        return None
    return package if len(set(packages)) == 1 else ''


def package_policy_scope(quote, body, previous=''):
    """Return the package type only when every current-page quote occurrence agrees."""
    needle = ''.join(quote.split()).casefold()
    if not needle:
        return ''
    parts = []
    starts, scopes = [0], ['']
    offset = 0
    last_line = ''
    for line in (previous + '\n' + body).splitlines():
        text = ''.join(line.split()).casefold()
        heading = text.lstrip('#').rstrip('：:')
        scope = scopes[-1]
        if heading in _PACKAGE_HEADINGS:
            scope = _PACKAGE_HEADINGS[heading]
        elif not (scope == '大型包裹' and heading in _LARGE_PARCEL_SUBHEADINGS):
            # Unrecognised standalone titles must end inheritance; hard-wrapped
            # fragments within a sentence (such as the line 准则 in the PDF) do not.
            if (heading in _OTHER_HEADINGS or text.startswith('#')
                    or re.fullmatch(r'[^，。！？：:]{1,20}(?:政策|流程|指南|须知|章节|事项|规则)', heading)
                    or (text.endswith(('：', ':')) and len(text) <= 22)
                    or (last_line.endswith(('。', '！', '？', '.', '!', '?'))
                        and re.fullmatch(r'[\u3400-\u9fff]{2,12}', text))):
                scope = ''
        if scope != scopes[-1]:
            starts.append(offset)
            scopes.append(scope)
        parts.append(text)
        if text:
            last_line = text
        offset += len(text)
    source = ''.join(parts)
    position = source.find(needle, len(''.join(previous.split()).casefold()))
    result = ''
    while position != -1:
        section = bisect_right(starts, position) - 1
        last_section = bisect_right(starts, position + len(needle) - 1) - 1
        scope = scopes[section]
        if not scope or section != last_section or (result and result != scope):
            return ''
        result = scope
        position = source.find(needle, position + 1)
    return result
