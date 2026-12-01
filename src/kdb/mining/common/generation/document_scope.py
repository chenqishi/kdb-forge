"""Verify source evidence for Wayfair document QA before normal quality grading."""

import logging
import re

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
            nearby = _compact((previous + '\n' + preceding)[-900:] + quote)
            start = nearby.rfind(_compact(heading))
            if start >= 0 and all(_compact(term) in nearby[start:] for term in terms):
                from_previous = _compact(heading) not in _compact(preceding + quote)
                found.append((quote, anchors, terms, scope, topic, from_previous))
    return found


def check_evidence(rows, body, previous='', clauses=()):
    source = _compact(body.removeprefix(IMAGE_PLACEHOLDER_GUIDE))
    context = _compact(previous)
    accepted, rejected = [], []
    for row in rows:
        question = row.get('q', '').strip()
        answer, marker, metadata = row.get('a', '').partition('【条件】')
        terms_text, evidence_marker, quote = metadata.partition('【依据】')
        answer, quote = answer.strip(), quote.strip()
        q, a, proof = map(_compact, (question, answer, quote))
        terms = [] if terms_text.strip() == '-' else [_compact(term) for term in terms_text.split('|')]
        fee_without_scope = not terms and any(word in q or word in a for word in FEE_TERMS)
        for _, anchors, required, _, _, _ in clauses:
            if any(all(_compact(word) in field for word in anchors) for field in (a, proof)):
                terms.extend(map(_compact, required))
        if (not marker or not evidence_marker or not q or not a or not proof or proof not in source
                or fee_without_scope or '【条件】' in question or '【依据】' in question
                or any(not term or term not in q or term not in a or (term not in source and term not in context)
                       for term in terms)):
            rejected.append(row)
            continue
        item = dict(row, a=answer, source_quote=quote)
        if previous and any(term not in source for term in terms):
            start, end = item['from_page']
            item['from_page'] = [max(1, start - 1), end]
        accepted.append(item)
    return accepted, rejected


def extract_scoped_qa(request_rows, body, previous, filename, pages, rules):
    """Run the source check, and re-extract a missing high-risk claim in isolation."""
    source = body.removeprefix(IMAGE_PLACEHOLDER_GUIDE)
    clauses = scoped_clauses(source, previous)
    reference = f'文档名：{filename}\n上一页末尾（仅用于确定条件）：\n{previous}'
    request = f'{rules}\n{reference}\n本次待抽取正文：\n{body}\n正文结束。'
    rows = request_rows(request)
    accepted, rejected = check_evidence(rows, source, previous, clauses)
    if rejected:
        questions = '\n'.join(row['q'] for row in rejected)
        retry = f'{request}\n只修复下列候选问题，按前述规则补全条件和原文依据：\n{questions}'
        repaired, _ = check_evidence(request_rows(retry), source, previous, clauses)
        accepted.extend(repaired)

    # If a scoped fee clause was hidden in an unrelated answer (or omitted),
    # extract the document sentence directly. Only the scope and question
    # topic are fixed; every policy answer and citation comes from this file.
    for quote, anchors, terms, scope, topic, from_previous in clauses:
        if any(all(_compact(word) in _compact(row['source_quote']) and _compact(word) in _compact(row['a'])
                   for word in anchors)
               and any(word in row['q'] for word in FEE_TERMS + ('结算', '账户', '凭单'))
               and all(_compact(term) in _compact(row['q']) and _compact(term) in _compact(row['a'])
                       for term in terms) for row in accepted):
            continue
        start, end = pages
        citation_pages = [start - 1, end] if from_previous and start > 1 else list(pages)
        readable_quote = re.sub(r'(?<=[\u3400-\u9fff])\s+(?=[\u3400-\u9fff])', '', quote)
        accepted.append({'q': f'{scope}，{topic}？', 'a': f'{scope}，{readable_quote}',
                         'from_file_name': filename, 'from_page': citation_pages, 'source_quote': quote})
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
    logging.info('Wayfair 文档抽取 file=%s pages=%s 候选=%d 初次未通过=%d 重点条款=%d 最终通过=%d',
                 filename, pages, len(rows), len(rejected), len(clauses), len(result))
    return result
