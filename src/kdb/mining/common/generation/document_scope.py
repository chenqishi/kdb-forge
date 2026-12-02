"""Verify source evidence for Wayfair document QA before normal quality grading."""

import logging
import re

from kdb.mining.common.generation.document_answers import complete_policy_list, extractive_answer
from kdb.mining.common.generation.document_responsibilities import responsibility_rows
from kdb.mining.common.generation.document_headings import package_policy_scope, package_question_scope
from kdb.mining.common.generation.document_scenarios import (
    annotate_scenarios, leading_condition, load_scenario_catalog, matching_scenarios, split_markers,
)
from kdb.mining.common.schema.document_content import IMAGE_PLACEHOLDER_GUIDE
from kdb.shared.config.paths import resource_path


def wayfair_document_rules(client):
    if str(client).strip().casefold().split('_', 1)[0] == 'wayfair':
        return resource_path('prompts', 'mining', 'document_qa', 'wayfair.md').read_text(encoding='utf-8')
    return ''


def _compact(text):
    return ''.join(text.split()).casefold()


# Identify clauses by words in the sentence and in its immediately preceding
# section. These are scope checks, not answers. The current document supplies
# the actual policy, including any changed amounts, negation or exceptions.
# Each scope term is taken from the excerpt before it is required in a QA.
SHIPPING_SCOPES = (
    ('加拿大的补发配件履约服务如何开展', ('运输成本', '凭单'),
     ('加拿大', '补发配件', '交叉转运'), '加拿大补发配件经交叉转运履约时', '运费如何结算'),
    ('在处理 Wayfair 小型包裹时', ('第三方计费账户', '费率'),
     ('FedEx', '小型包裹'), '通过 FedEx 处理 Wayfair 小型包裹时', '装运应记入哪个计费账户'),
    ('如选择自提服务', ('多渠道项目', '批准的承运商'),
     ('多渠道', '自提', '第三方'), '多渠道项目自提使用第三方发货账户时', '对承运商的选择有什么要求'),
    ('如选择自提服务', ('以外的发货账户', '费用'),
     ('多渠道', '自提', '第三方'), '多渠道自提使用第三方发货账户时', '发货账户涉及哪些费用'),
)
FEE_TERMS = ('运费', '运输成本', '费用', '费率', '扣款', '计费账户', '供货价')


def scoped_clauses(body, previous):
    """Find a source sentence beneath its verified section, including a page break."""
    found = []
    for sentence in re.finditer(r'[^。！？]+[。！？]|[^。！？]+$', body):
        quote = sentence.group().strip().lstrip('●•').strip()
        compact = _compact(quote)
        for heading, anchors, terms, scope, topic in SHIPPING_SCOPES:
            if not all(_compact(word) in compact for word in anchors):
                continue
            preceding = body[max(0, sentence.start() - 900):sentence.start()]
            excerpt = (previous + '\n' + preceding)[-900:] + quote
            nearby = _compact(excerpt)
            start = nearby.rfind(_compact(heading))
            if start >= 0 and all(_compact(term) in nearby[start:] for term in terms):
                # Do not inherit pickup rules across the next HCA-2975 heading.
                # A carrier approval requirement and any fee for choosing a
                # shipping account are separate sentences and separate questions.
                section = excerpt.rsplit(heading, 1)[-1]
                if heading == '如选择自提服务' and re.search(r'(?m)^\s*资格\s*$', section):
                    continue
                if heading == '如选择自提服务':
                    if '批准的承运商' in anchors and '第三方账户发货' not in compact:
                        continue
                    if re.search(r'自提[（(]第三方发货账户[）)]', nearby):
                        terms = (*terms, '第三方发货账户')
                if heading == '加拿大的补发配件履约服务如何开展' and '加拿大交叉转运' in nearby[start:]:
                    terms = (*terms, '加拿大交叉转运')
                    scope = '加拿大补发配件订单经加拿大交叉转运点履约时'
                from_previous = _compact(heading) not in _compact(preceding + quote)
                found.append((quote, anchors, terms, scope, topic, from_previous))
    return found


def _usable_quote(proof):
    if sum(ch.isalpha() for ch in proof) < 2:
        return False
    if re.fullmatch(r'[（(〔\[]?(?:第)?(?:[一二三四五六七八九十百千零〇两]+|[ivxlcdm]+|[0-9.]+)'
                    r'(?:章|节|条|项|款)?[.．。、:：）)〕\]]*', proof, re.I):
        return False
    wording = ''.join(ch for ch in proof if ch.isalnum())
    return wording not in {'无依据', '无相关依据', '无原文依据', '无原文', '暂无', '未提供', '无相关内容',
                           '未提及', '原文未提及', '文中未说明', '未提供原文', '无相关直接证据', '未找到', '未找到依据', '未找到原文依据',
                           'na', 'none', 'null', 'noevidence', 'notprovided', 'notavailable'}


def _usable_question(question):
    stripped = question.strip().rstrip('？?')
    if stripped in {'问题', '答案', '解决方案', '解决办法', 'solution', 'solutions'}:
        return False
    if re.search(r'(?mi)^\s*(?:问题|答案|解决方案|question|answer|solutions?)\s*[:：]', question):
        return False
    return bool(stripped and (question.endswith(('？', '?'))
                or re.search(r'什么|如何|怎样|怎么|为何|有何|是否|能否|可否|哪些|哪个|哪种|哪类|哪里|哪儿|谁|多少|多久|几|吗|么'
                             r'|\b(?:who|what|where|when|which|why|how|is|are|does|do|can|should|must)\b',
                             stripped, re.I)))


def _supported_answer(question, answer):
    if answer.rstrip().endswith(('：', ':')):
        return False
    geometry = r'尺寸|长宽高|长度|宽度|高度|英寸|厘米|长\s*[×x*]\s*宽'
    mass = r'重量|净重|毛重|计费重|体积重'
    asks_dimensions = re.search(geometry, question) and not re.search(mass, question)
    return not (asks_dimensions and re.search(mass, answer) and not re.search(geometry, answer))


def check_evidence(rows, body, previous='', clauses=(), catalog=None):
    source = _compact(body.removeprefix(IMAGE_PLACEHOLDER_GUIDE))
    context = _compact(previous)
    accepted, rejected = [], []
    for row in rows:
        question = row.get('q', '').strip()
        answer, metadata = split_markers(row.get('a', ''))
        terms_text, quote = metadata.get('条件', ''), metadata.get('依据', '')
        q, a, proof = map(_compact, (question, answer, quote))
        if (not terms_text or not _usable_question(question) or not a or not _supported_answer(question, answer)
                or not _usable_quote(proof) or proof not in source
                or re.search(r'【(?:条件|依据|场景|焦点|短问)】', question)):
            rejected.append(row)
            continue
        # A closing acknowledgement supplies no standalone business rule. An
        # observation about what sellers often do is not a recommendation.
        if (re.fullmatch(r'(?:没有了?[。！!]?)?以上(?:就是|是)全部(?:内容)?[。！!]*', a)
                or (re.search(r'建议|应当|必须', q + a) and re.search(r'往往|通常会选择', proof)
                    and not re.search(r'建议|应当|必须', proof))):
            rejected.append(row)
            continue
        amounts = re.findall(r'[$￥£€]\d+(?:\.\d+)?|\d+(?:\.\d+)?(?:美元|元|英镑|欧元)', a)
        if amounts:
            before = source[max(0, source.index(proof) - 450):source.index(proof)]
            example = re.search(r'(?:示例(?:如下)?|例如|假设)[^？?]*$', before)
            if example and any(amount in example[0] for amount in amounts) and (
                            not re.search(r'示例|例子|例如|假设', q)
                            or not re.search(r'示例|例子|例如|假设', a)):
                rejected.append(row)
                continue
        terms = [] if terms_text.strip() == '-' else [_compact(term) for term in terms_text.split('|')]
        fee_without_scope = not terms and any(word in q or word in a for word in FEE_TERMS)
        required_scopes = []
        title_scope = package_question_scope(question)
        heading_scope = package_policy_scope(quote, body, previous) if title_scope is not None else ''
        package = heading_scope
        if heading_scope and title_scope and title_scope != heading_scope:
            rejected.append(row)
            continue
        if title_scope and title_scope not in a and not heading_scope:
            other = '大型包裹' if title_scope == '小型包裹' else '小型包裹'
            if title_scope not in proof or other in proof:
                rejected.append(row)
                continue
            package = title_scope
        if package:
            other = '大型包裹' if package == '小型包裹' else '小型包裹'
            if other not in proof and (other in q or other in a):
                rejected.append(row)
                continue
            if package not in q:
                question = f'按{package}运输政策，{question}'
                q = _compact(question)
            if package not in a:
                answer = f'按{package}运输政策，{answer}'
                a = _compact(answer)
            terms.append(package)
            required_scopes.append(package)
        for clause, anchors, required, _, _, _ in clauses:
            carrier_excerpt = '批准的承运商' in anchors and '批准的承运商' in proof and proof in _compact(clause)
            if carrier_excerpt or any(all(_compact(word) in field for word in anchors) for field in (a, proof)):
                required_scopes.extend(required)
                terms.extend(map(_compact, required))
        qualifier, _ = leading_condition(question)
        leading = matching_scenarios(qualifier, catalog or {})
        answer_labels = matching_scenarios(answer, leading)
        # A conditional question cannot be paired with a standalone answer
        # that silently omits the same supported scope.
        missing_answer_scope = len(leading) != len(answer_labels)
        if (fee_without_scope or missing_answer_scope
                or any(not term or term not in q or term not in a or (term not in source and term not in context)
                       for term in terms)):
            rejected.append(row)
            continue
        source_terms = [] if terms_text.strip() == '-' else [term.strip() for term in terms_text.split('|')]
        if package and package not in source_terms:
            source_terms.append(package)
        # Page-derived fallback rows may cite an earlier naming sentence along
        # with the price/freight statement. Keep the whole citation for the name,
        # and the complete statement for the answer.
        statement = row.get('_source_statement') or quote
        if _compact(statement) not in proof:
            rejected.append(row)
            continue
        copied = extractive_answer(question, answer, statement, body, previous, source_terms)
        if not copied or not _supported_answer(question, copied[0]):
            rejected.append(row)
            continue
        answer, statement_quote = copied
        if not row.get('_source_statement'):
            quote = statement_quote
        if row.get('_source_addressee'):
            answer += f'（文中的“您”指{row["_source_addressee"]}。）'
        if package and package not in statement_quote:
            answer = answer.replace(f'适用范围：{package}\n', f'按{package}运输政策，', 1)
        # Use only the source sentence and its immediate context to support a
        # label. A term appearing elsewhere in the page group may describe a
        # different account, country or section.
        position = body.find(quote)
        preceding = (previous + '\n' + body[:position])[-900:] if position >= 0 else (context + source[:source.index(proof)])[-900:]
        item = dict(row, q=question, a=answer, source_quote=quote, _source_conditions=terms, _clause_conditions=required_scopes,
                    _scenario_evidence=preceding + '\n' + quote,
                    _scenario_markers={name: metadata[name] for name in ('场景', '焦点', '短问') if name in metadata})
        item.pop('_source_statement', None)
        item.pop('_source_addressee', None)
        inherited_heading = previous and heading_scope and not package_policy_scope(quote, body)
        if previous and (inherited_heading or any(term not in source for term in terms)):
            start, end = item['from_page']
            item['from_page'] = [max(1, start - 1), end]
        accepted.append(item)
    return accepted, rejected


def extract_scoped_qa(request_rows, body, previous, filename, pages, rules, data_json=None):
    """Run the source check, and re-extract a missing high-risk claim in isolation."""
    source = body.removeprefix(IMAGE_PLACEHOLDER_GUIDE)
    clauses = scoped_clauses(source, previous)
    reference = f'文档名：{filename}\n上一页末尾（仅用于确定条件）：\n{previous}'
    catalog = load_scenario_catalog()
    present = matching_scenarios(previous + '\n' + source, catalog)
    prompt_labels = ' | '.join(present) or '-'
    request = f'{rules}\n当前页组可参考的场景规范标签：{prompt_labels}\n{reference}\n本次待抽取正文：\n{body}\n正文结束。'
    rows = request_rows(request)
    accepted, rejected = check_evidence(rows, source, previous, clauses, present)
    if rejected:
        questions = '\n'.join(row['q'] for row in rejected)
        retry = f'{request}\n只修复下列候选问题，请定位完整原句或整组原列表，把它原样用作答案及依据；仅补可核对的适用范围，不能复述、截掉并列内容或例外：\n{questions}'
        retry += '\n一个问题含两项独立问法时拆开，分别给出支持每一项的完整原文。'
        repaired, still_rejected = check_evidence(request_rows(retry), source, previous, clauses, present)
        repaired_questions = {_compact(r['q']) for r in repaired}
        pending = [r['q'] for r in rejected + still_rejected if _compact(r['q']) not in repaired_questions]
        if pending:
            logging.warning('Wayfair 文档候选待原文复核 file=%s pages=%s 题答或完整原文依据未能逐条核实=%s',
                            filename, pages, list(dict.fromkeys(pending)))
        accepted.extend(repaired)

    # If a scoped fee clause was hidden in an unrelated answer (or omitted),
    # extract the document sentence directly. Only the scope and question
    # topic are fixed; every policy answer and citation comes from this file.
    for quote, anchors, terms, scope, topic, from_previous in clauses:
        if any(all(_compact(word) in _compact(row['source_quote']) and _compact(word) in _compact(row['a'])
                   for word in anchors)
               and any(word in row['q'] for word in (('承运商',) if '批准的承运商' in anchors
                                                      else FEE_TERMS + ('结算', '账户', '凭单')))
               and all(_compact(term) in _compact(row['q']) and _compact(term) in _compact(row['a'])
                       for term in terms) for row in accepted):
            continue
        start, end = pages
        citation_pages = [start - 1, end] if from_previous and start > 1 else list(pages)
        readable_quote = re.sub(r'(?<=[\u3400-\u9fff])\s+(?=[\u3400-\u9fff])', '', quote)
        accepted.append({'q': f'{scope}，{topic}？', 'a': f'{scope}，{readable_quote}',
                         'from_file_name': filename, 'from_page': citation_pages, 'source_quote': quote,
                         '_source_conditions': list(terms), '_clause_conditions': list(terms),
                         '_scenario_markers': {'场景': '-', '焦点': topic, '短问': topic + '？'}})
    if data_json:
        for page in range(pages[0], pages[1] + 1):
            page_text = '\n'.join(item.get('text_content') or '' for item in data_json.get(str(page), [])
                                  if item.get('type') == 'text')
            candidates = responsibility_rows(page_text, filename, page, accepted)
            verified, _ = check_evidence(candidates, page_text, catalog=present)
            accepted.extend(verified)
        complete_policy_list(accepted, data_json, filename, pages)
    if rows and not accepted:
        logging.warning('Wayfair 文档页组未产出有据问答 file=%s pages=%s 首轮候选=%s',
                        filename, pages, [r['q'][:100] for r in rows[:8]])
    seen = set()
    result = []
    for row in accepted:
        key = (_compact(row['q']), _compact(row['a']))
        if key not in seen:
            result.append(row)
            seen.add(key)
    annotate_scenarios(result, catalog, request_rows)
    logging.info('Wayfair 文档抽取 file=%s pages=%s 候选=%d 初次未通过=%d 重点条款=%d 最终通过=%d',
                 filename, pages, len(rows), len(rejected), len(clauses), len(result))
    return result
