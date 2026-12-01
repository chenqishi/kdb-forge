"""Recover an explicitly assigned responsibility from its own source page."""

import re


# Keep unsupported sentence forms in the normal model extraction. In particular,
# a suggested cost, an exemption or a hypothetical amount is not an assignment.
_ASSIGNMENT = r'承担|负担|支付|设定|设置|制定|确定'
_FEE = r'运输成本|物流成本|运输费用|费用|运费|手续费|附加费'
_PRICE = r'基础成本|批发成本|供货价格?|零售价格?|批发价格?'
_PARTY = r'(?:[A-Z][A-Za-z0-9 &.-]{0,40}?|您|你|平台|商家|供应商|[\u3400-\u9fff]{1,8}?(?:公司|合作伙伴|供应商|商家|平台|商|方))'
_MODEL = r'[\u3400-\u9fffA-Za-z]{1,20}(?:模型|模式|协议)'
_SOURCE_SCOPE = re.compile(rf'(?:采用(?:的是|的是一种|的|了)?|遵循(?:的是)?|按(?:照)?|根据)\s*(?P<scope>{_MODEL})')
_LEADING_SCOPE = re.compile(rf'^(?:在)?(?P<scope>{_MODEL})(?:下|中)，')


def responsibility_rows(body, filename, page, accepted):
    """Emit source-backed Chinese questions only for unambiguous named scopes."""
    result = []
    model, partner, example = '', '', False
    aliases = {}
    seen = set()
    scope_end = 0
    for match in re.finditer(rf'({_PRICE})\s*[（(](?:也称为?|亦称为?|又称为?)\s*([^。）\n]*(?:\n[^。）]*)?)[）]', body):
        alias = re.sub(r'(?<=[\u3400-\u9fff])\s+(?=[\u3400-\u9fff])', '', match[2]).strip()
        alias = re.sub(r'\s*\(([A-Z][A-Z0-9-]*)\)$', r'，\1', alias)
        aliases.setdefault(match[1], []).append((match.start(), alias))
    for token in re.finditer(r'[^。！？?]+[。！？?]|[^。！？?]+$', body):
        raw = token.group().strip().lstrip('•●').strip()
        if not raw or raw.endswith(('？', '?', '！')):
            model, partner, example = '', '', False
            continue
        first_line = raw.splitlines()[0].strip()
        if token.start() - scope_end > 650 or (len(raw.splitlines()) > 1
                and re.fullmatch(r'[\u3400-\u9fff]{2,20}', first_line) and '示例' not in first_line):
            model, partner, example = '', '', False
        sentence = re.sub(r'(?<=[\u3400-\u9fff])\s+(?=[\u3400-\u9fff])', '', raw)
        scope = _SOURCE_SCOPE.search(sentence)
        if scope:
            model, partner, example = '', '', False
        if scope and not re.search(r'不|未|除非|如果|可能|假设|例如', sentence):
            model, example, scope_end = scope['scope'], False, token.end()
            role = re.search(r'(?:与|和)([\u3400-\u9fff]{2,10})采用', sentence)
            partner = role[1] if role else ''
        if '示例' in sentence or '例如' in sentence:
            example = True
        leading = _LEADING_SCOPE.match(sentence)
        current = leading['scope'] if leading else model
        if not current or re.search(r'可能|不|无需|未|若|仅|如果|除非|假设|建议|通常|只有|但是|[%％$￥]|\d', sentence):
            continue
        statement = sentence[leading.end():] if leading else sentence
        statement = re.sub(r'^(?:随后|接着|此外|然后)，\s*', '', statement)
        definition = re.match(rf'(?P<item>{_PRICE})(?:是指|指的是|定义为)', statement)
        actor = re.match(rf'(?P<name>{_PARTY})\s*(?=(?:负责|将|会|需要|应当|应|须|需|{_ASSIGNMENT}))', statement)
        if not definition and not actor:
            continue
        prefix = f'在{current}的示例中' if example else f'在{current}下'
        facts = []
        if definition:
            item = definition['item']
            facts.append((item, '指什么', '', statement))
        if actor:
            owner = actor['name']
            if owner in ('您', '你') and not partner:
                continue
            # A second independent subject or a conditional clause needs interpretation.
            # Only handle a coordinated predicate following the same named subject.
            clauses = re.split(r'，|；', statement.rstrip('。'))
            owner = partner if owner in ('您', '你') else owner
            for i, clause in enumerate(clauses):
                if i:
                    continued = re.match(r'(?:并且|同时|并)\s*', clause)
                    if not continued:
                        break
                    predicate = clause[continued.end():]
                else:
                    predicate = clause[actor.end('name'):].strip()
                lead = rf'(?:将|会|需要|应当|应|须|需|负责)?\s*(?:向\s*{_PARTY}\s*)?'
                fee = re.fullmatch(lead + rf'(?P<verb>承担|负担|支付)(?P<item>[^。；，]{{0,45}}?(?:{_FEE})(?:（[^。；，）]{{1,30}}）)?)', predicate)
                price = re.fullmatch(lead + rf'(?P<verb>设定|设置|制定|确定)(?:一个)?(?P<item>[^。；，]{{0,12}}?(?:{_PRICE}))', predicate)
                if fee or price:
                    found = fee or price
                    item, verb = found['item'].strip(), found['verb']
                    # Preserve the first predicate verbatim, including a named recipient,
                    # and remove later independent claims from the same answer.
                    space = ' ' if owner[-1].isascii() and owner[-1].isalnum() else ''
                    assertion = owner + clause[actor.end('name'):] if i == 0 else owner + space + verb + item
                    facts.append((item, verb, owner, assertion.rstrip('。') + '。'))
        for focus, verb, owner, assertion in facts:
            key = (current, focus, verb, owner)
            if key in seen:
                continue
            seen.add(key)
            quote, name = raw, focus
            nearby = [(start, alias) for start, alias in aliases.get(focus, [])
                      if 0 < token.start() - start < 320]
            if len(nearby) == 1:
                start, alias = nearby[0]
                name = f'{focus}（{alias}）'
                quote = body[start:token.end()].strip()
                assertion = assertion.replace(focus, name, 1)
            if owner:
                question, short = f'{name}由谁{verb}', f'谁{verb}{name}'
                intent = r'谁|哪一?方|何方'
            else:
                question, short = f'{name}指什么', f'什么是{name}'
                intent = r'什么是|指什么|定义|什么含义|什么意思'
            if any(focus in row['q'] and re.search(intent, row['q']) and owner in row['a']
                   and (len(nearby) != 1 or name in row['q']) and verb[:1] in row['q']
                   and ''.join(raw.split()) in ''.join(row['source_quote'].split())
                   and current in row['q'] and current in row['a'] for row in accepted):
                continue
            answer = f'{prefix}，{assertion}'.replace('\n', '')
            result.append({'q': f'{prefix}，{question}？',
                           'a': f'{answer}【条件】{current}【依据】{quote}【场景】-【焦点】{focus}【短问】{short}？',
                           'from_file_name': filename, 'from_page': [page, page]})
    return result
