"""Use the Wayfair scenario vocabulary only as document-backed retrieval metadata."""
from difflib import SequenceMatcher
from functools import lru_cache
import json
import logging
import re

from kdb.shared.config.paths import resource_path


@lru_cache(maxsize=1)
def load_scenario_catalog():
    path = resource_path('prompts', 'mining', 'document_qa', 'wayfair_scenarios.json')
    with path.open(encoding='utf-8') as stream:
        dimensions = json.load(stream)['dimensions']
    return {value['label']: (value['label'], *value['aliases'])
            for dimension in dimensions for value in dimension['values']}


def matching_scenarios(text, catalog):
    def matches(term):
        if term.isascii():
            pattern = r'(?<![a-zA-Z0-9])' + re.escape(term) + r'(?![a-zA-Z0-9])'
            return re.search(pattern, text, flags=re.IGNORECASE) is not None
        return term.casefold() in text.casefold()
    return {label: terms for label, terms in catalog.items() if any(matches(word) for word in terms)}


def split_markers(text):
    pieces = re.split(r'【(条件|依据|场景|焦点|短问)】', text)
    return pieces[0].strip(), {key: value.strip() for key, value in zip(pieces[1::2], pieces[2::2])}


def leading_condition(question):
    """Return an independent leading qualifier and the remainder of a question."""
    parts = re.split('[，,]', question, maxsplit=1)
    if len(parts) != 2:
        return '', question
    prefix, rest = parts
    if (re.match(r'^(如果|若|如选择|当|除非|未经|仅限|只有|对于|针对|在.+(?:中|下|内|时|后|期间))', prefix)
                or re.search(r'(?:情况下|场景下|情形下|时|后|期间|前提下|服务中)$', prefix)
                or re.match(r'^(?:if|when|for|in)\s', prefix, re.I)):
        return prefix, rest.strip()
    return '', question


_FILLERS = re.compile(r'应该|应当|需要|必须|可以|能够|仍需|有什么|哪些|哪种|哪个|哪类|什么|如何|怎样|怎么|怎么做'
                      r'|怎么回事|是不是|是否|有没有|满足|符合|遵守|注意|适用|提供|处理|进行|情况|服务|项目|规定|条件'
                      r'|替代选择|其他选择|选择|方式|事情|问题|方面|要求|流程|操作|情况|\b(?:what|is|are|the|how|can|should|do|I|it|this)\b'
                      r'|[这那该其要应当能会的呢吗吗是有在为请问我和或及到从对则，,、？? ]', re.I)


def _has_subject(text):
    return len(_FILLERS.sub('', text).strip()) >= 2


def _short_question(question, alias, focus, selected, preserve=None):
    alias = alias.strip()
    qtext = question.strip().rstrip('？?')
    text = alias.rstrip('？?')
    if re.search(r'(?:修改|设置|使用|启用|查询|计算)的(?:方法|方式|账户|发货)|(?:除非|如果|对于|通过)[，,]', text):
        return ''
    if (len(text) < 4 or text.casefold() == qtext.casefold() or not _has_subject(text)
            or len(text) > max(80, len(qtext) + 12) or re.search(r'[\n【】。！？?]|https?://', text)
            or matching_scenarios(text, selected)):
        return ''
    if preserve and len(matching_scenarios(text, preserve)) != len(preserve):
        return ''
    # Models sometimes name a focus in reversed order, e.g. “发货仓库” when
    # both questions use “仓库发货”. Find a shared business phrase in that case.
    source = qtext.casefold()
    target = text.casefold()
    shared = [word.casefold() for word in re.split(r'\s*[|｜]\s*', focus)]
    shared.extend(source[m.a:m.a + m.size] for m in SequenceMatcher(None, source, target, autojunk=False).get_matching_blocks()
                  if m.size >= 2)
    if not any(len(word) >= 2 and _has_subject(word) and word in source and word in target for word in shared):
        return ''
    asks_payer = r'谁.{0,3}(承担|支付|负担|负责|出|付)|由谁|谁买单|who (pays|bears)'
    payer = re.search(asks_payer, text, re.I)
    original_payer = re.search(asks_payer, qtext, re.I)
    if (payer and not original_payer) or (original_payer and not payer and re.search(r'费用|运费|成本', qtext)):
        return ''
    asks_reason = r'为什么|为何|为啥|什么原因|原因是什么|\bwhy\b'
    if bool(re.search(asks_reason, qtext, re.I)) != bool(re.search(asks_reason, text, re.I)):
        return ''
    if not alias.endswith(('？', '?')) and not re.search(r'谁|什么|哪|如何|何时|何处|何种|为何|怎样|怎么|为什么|是不是|是否|多少|几|能否|吗|么|\b(?:who|what|how|when|where|why|can|is|are|do)\b', text, re.I):
        return ''
    return text + ('?' if question.isascii() else '？')


def _without_scenarios(question, selected):
    text = question.strip().rstrip('？?')
    if not selected:
        return text
    prefix, rest = leading_condition(text)
    if (prefix and matching_scenarios(prefix, selected) and _has_subject(rest)
            and not re.search(r'(?:向|从|通过|与|在|为|对于|针对)$', rest.strip('？?'))):
        text = rest
    # A policy attribution can introduce a complete question even without “时”.
    attribution = re.match(r'^([^，,]{2,50}(?:运输政策|项目政策|政策)(?:规定|要求|建议)?)[，,]\s*(.+)$', text)
    if attribution and matching_scenarios(attribution[1], selected) and _has_subject(attribution[2]):
        text = attribution[2]
    for label, aliases in sorted(selected.items(), key=lambda x: max(map(len, x[1])), reverse=True):
        for alias in sorted(aliases, key=len, reverse=True):
            pattern = re.escape(alias)
            if alias.isascii():
                pattern = r'(?<![a-zA-Z0-9])' + pattern + r'(?![a-zA-Z0-9])'
            # A project, account or campaign can itself be the object of a verb.
            # Retain its noun when removing a qualifying proper name.
            head = re.search(r'(项目|活动|账户|包裹|接口|系统)$', alias)
            if not head:
                pattern += r'(?:\s*的)?'
            text = re.sub(pattern, head[1] if head else '', text, flags=re.I)
    text = re.sub(r'在\s*(?:Wayfair\s*)?(?:包裹)?运输政策下[，,]?', '', text)
    text = re.sub(r'Wayfair\s+(?=(项目|活动|账户|运输政策))', '', text)
    text = re.sub(r'\s+', ' ', text).strip(' ，,')
    text = re.sub(r'(?<=[\u3400-\u9fff]) (?=[\u3400-\u9fff])', '', text)
    text = re.sub(r'^的|(?<=[，,])的', '', text)
    text = re.sub(r'(?:通过|经由|针对|使用|参与|涉及)\s*(?:时)?[，,]\s*', '', text)
    if re.search(r'(?:涉及|参与|使用|由|通过|为|的|从|在|属于|设置|是否|费率为)$', text):
        return ''
    return text


def _fallback_question(question, selected, preserve=None):
    original = _without_scenarios(question, selected)
    if not original:
        return ''
    reduced = _short_question(question, original, original, selected, preserve)
    if reduced:
        return reduced
    awkward = re.fullmatch(r'(.+?)(?:应|要)注意什么关于(.+)', original)
    if awkward:
        candidate = _short_question(question, f'{awkward[1]}，{awkward[2]}需要注意什么', awkward[2], selected, preserve)
        if candidate:
            return candidate
    replacers = (
        ('是什么', '是指什么'), ('怎么办', '怎样处理'), ('如何', '怎样'), ('怎样', '如何'), ('怎么', '如何'),
        ('是否', '是不是'), ('有哪些', '有什么'), ('哪些类型', '哪几类'), ('哪些规定', '什么规定'), ('哪些', '哪些具体'), ('哪个', '哪一个'), ('哪类', '哪种'),
        ('什么步骤', '哪些步骤'), ('什么准则', '哪些准则'), ('什么条件', '哪些条件'),
        ('哪两种', '哪两类'), ('哪种', '何种'), ('什么方式', '哪种方式'), ('什么功能', '哪些功能'), ('什么作用', '哪些作用'), ('什么帮助', '哪些帮助'), ('什么要求', '哪些要求'),
        ('什么操作', '哪些操作'), ('有什么', '有哪些'), ('在哪里', '在哪儿'),
        ('什么时候', '何时'), ('做什么', '做哪些事'), ('哪里', '何处'), ('谁负责', '谁来负责'), ('由谁', '由哪一方'), ('为什么', '为何'), ('谁仍为', '哪一方仍为'),
        (r'\bHow can I\b', 'How do I'), (r'\bWhat are the steps to\b', 'How do I'),
    )
    for old, new in replacers:
        match = re.search(old, original, re.I)
        if match:
            before, after = original[:match.start()], original[match.end():]
            for focus in (before.strip('，, '), after.strip('，, ')):
                candidate = _short_question(question, before + new + after, focus, selected, preserve)
                if candidate:
                    return candidate
    return ''


def annotate_scenarios(rows, catalog, request_rows):
    """Validate initial annotations and repair incomplete ones with the same workflow."""
    pending = []
    for row in rows:
        terms = row.pop('_source_conditions', [])
        markers = row.pop('_scenario_markers', {})
        required = row.pop('_clause_conditions', [])
        row['wayfair_source_conditions'] = list(dict.fromkeys(terms))
        # Ground vocabulary in this excerpt. Both the question
        # and its answer must refer to each value, independent of the model labels.
        evidence = row.pop('_scenario_evidence', row['source_quote'])
        grounded = matching_scenarios(evidence + '\n' + '|'.join(terms), catalog)
        candidates = matching_scenarios(row['q'], matching_scenarios(row['a'], grounded))
        prefix, _ = leading_condition(row['q'])
        certain = matching_scenarios(prefix + '|' + '|'.join(required), candidates)
        # Validated condition tokens can supply canonical values even when the
        # extra annotation was omitted. The words occur in the question, answer
        # and source independently (check_evidence).
        certain.update(matching_scenarios('|'.join(terms), candidates))
        # The object of a definition is not a qualifier (e.g. "什么是补发配件").
        is_definition = bool(re.search(r'^什么(?:是|算|叫)|(?:的定义|是指什么|是什么)[？?]?$', row['q']) and not prefix)
        if is_definition:
            # Explicit locations or other modifiers still apply to definitions
            # (e.g. a country-specific definition of "eligible products").
            topic = row['q'].strip('？?')
            topic = re.sub(r'^什么(?:是|算|叫)|(?:是指什么|是什么|的定义)$', '', topic).strip()
            for label, aliases in list(candidates.items()):
                if any(topic.casefold() == term.casefold() for term in aliases):
                    candidates.pop(label)
                    certain.pop(label, None)
        if prefix or required or (terms and (not is_definition or certain)):
            row['scope_qualified'] = True
        unmapped = {word: (word,) for word in required if not matching_scenarios(word, certain)}
        pending.append((row, candidates, certain, markers, unmapped))

    def apply(row, candidates, certain, metadata, unmapped):
        raw = metadata.get('场景', '')
        keys = [term.strip() for term in re.split(r'[|｜]', raw) if term.strip() and term.strip() != '-']
        previous = row.get('scenario_tags', [])
        tags = list(dict.fromkeys([*certain, *previous, *(key for key in keys if key in candidates)]))
        selected = {**unmapped, **{key: candidates[key] for key in tags}}
        # Keep established conditions even if a repair for the alias has incomplete labels.
        row['scenario_tags'] = tags
        if tags:
            row['scope_qualified'] = True
        if not raw:
            return False
        # A generic synonym keeps its topic, including any named product,
        # workflow or project. Only a genuinely scoped alias can drop it.
        mentioned = matching_scenarios(row['q'], catalog)
        preserve = {} if selected else mentioned
        alias = metadata.get('短问', '')
        if matching_scenarios(alias, {key: terms for key, terms in catalog.items()
                                      if key not in mentioned}):
            return False
        short = _short_question(row['q'], alias, metadata.get('焦点', ''), selected, preserve)
        if short:
            row['synonyms_title'] = [short]
        return bool(short)

    missing = []
    for row, candidates, certain, markers, unmapped in pending:
        row['synonyms_title'] = []
        if not apply(row, candidates, certain, markers, unmapped):
            missing.append((row, candidates, certain, unmapped))

    start = 0
    while start < len(missing):
        batch = []
        keys = set()
        for entry in missing[start:start + 4]:
            question = entry[0]['q']
            if question in keys:
                break
            batch.append(entry)
            keys.add(question)
        start += len(batch)
        questions = [f"题目：{row['q']}\n原答：{row['a']}\n原文：{row['source_quote']}\n"
                     f"候选标签：{' | '.join(candidates) or '-'}\n已核实的场景：{' | '.join(certain) or '-'}"
                     for row, candidates, certain, _ in batch]
        prompt = resource_path('prompts', 'mining', 'document_qa', 'wayfair_alias.md').read_text(encoding='utf-8')
        try:
            response = request_rows(prompt + '\n' + '\n\n'.join(questions))
        except Exception:
            logging.exception('Wayfair 短问复核未返回，保留已核对的文档问答')
            response = []
        fixed = {item['q'].strip(): split_markers(item['a'])[1] for item in response}
        for row, candidates, certain, unmapped in batch:
            metadata = fixed.get(row['q'])
            if metadata:
                apply(row, candidates, certain, metadata, unmapped)
            if not row['synonyms_title']:
                selected = {**unmapped, **{key: candidates[key] for key in row['scenario_tags']}}
                short = _fallback_question(row['q'], selected, {} if selected else matching_scenarios(row['q'], catalog))
                if short:
                    row['synonyms_title'] = [short]
                else:
                    logging.warning('Wayfair 短问待复核 file=%s pages=%s question=%s',
                                    row['from_file_name'], row['from_page'], row['q'])
