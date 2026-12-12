"""Use the Wayfair scenario vocabulary only as document-backed retrieval metadata."""
from difflib import SequenceMatcher
from functools import lru_cache
import json
import logging
import re

from kdb.shared.config.paths import resource_path


@lru_cache(maxsize=2)
def load_scenario_catalog(dimension_id=None):
    path = resource_path('prompts', 'mining', 'document_qa', 'wayfair_scenarios.json')
    with path.open(encoding='utf-8') as stream:
        dimensions = json.load(stream)['dimensions']
    return {value['label']: (value['label'], *value['aliases'])
            for dimension in dimensions if dimension_id is None or dimension['id'] == dimension_id
            for value in dimension['values']}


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


def leading_condition(question, verified_terms=()):
    """Return an independent leading qualifier and the remainder of a question."""
    parts = re.split('[，,]', question, maxsplit=1)
    if len(parts) != 2:
        return '', question
    prefix, rest = parts
    if (re.search(r'什么情况|什么情形|哪些情况|何种情况', prefix)
            or re.search(r'^(?:关于|至于)|(?:费用|运费|费率|成本|供货价|附加费|仓储费|取件费)$', prefix)):
        return '', question
    if any(''.join(word.split()).casefold() in ''.join(prefix.split()).casefold() for word in verified_terms):
        return prefix, rest.strip()
    if (re.match(r'^(如果|若|如选择|当|除非|未经|仅限|只有|对于|针对|与.+不同|在.+(?:中|下|内|时|后|期间))', prefix)
                or re.search(r'(?:情况下|场景下|情形下|时|后|期间|前提下|服务中)$', prefix)
                or re.match(r'^(?:if|when|for|in)\s', prefix, re.I)):
        return prefix, rest.strip()
    return '', question


_FILLERS = re.compile(r'应该|应当|需要|必须|可以|能够|仍需|有什么|哪些|哪种|哪个|哪类|什么|如何|怎样|怎么|怎么做'
                      r'|怎么回事|是不是|是否|有没有|满足|符合|遵守|遵循|注意|适用|提供|处理|进行|情况|服务|项目|规定|条件|准则|原则|规则|标准|事项'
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
    if re.search(r'^(?:但|但是|而且|否则|而|并且)|[（(]\s*[）)]|与\s*不同|(?:通过|运输至|运往|发往|发货至|对于|针对|前往|运至|与|至|向)$', text):
        return ''
    if re.search(r'(?:运往|发货至|发往|运输至)\s*Wayfair\s*[,，]', text, re.I):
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
    asks_payer = r'谁.{0,3}(承担|支付|负担|负责|出|付)|由谁|谁买单|哪一方.{0,3}(?:负责|支付|承担|负担)|who (pays|bears)'
    payer = re.search(asks_payer, text, re.I)
    original_payer = re.search(asks_payer, qtext, re.I)
    if (payer and not original_payer) or (original_payer and not payer and re.search(r'费用|运费|成本', qtext)):
        return ''
    asks_reason = r'为什么|为何|为啥|什么原因|原因是什么|\bwhy\b'
    if bool(re.search(asks_reason, qtext, re.I)) != bool(re.search(asks_reason, text, re.I)):
        return ''
    if not alias.endswith(('？', '?')) and not re.search(r'谁|什么|哪|如何|何时|何处|何种|有何|有无|为何|怎样|怎么|为什么|是不是|是否|多少|多长时间|多久|几|能否|吗|么|\b(?:who|what|how|when|where|why|can|is|are|do)\b', text, re.I):
        return ''
    return text + ('?' if question.isascii() else '？')


def _has_operational_focus(clause):
    return bool(re.search(r'打包|(?:生成|打印|创建|填写)[^，,。]{0,14}(?:标签|提单|装箱单|面单|字段)', clause))


def _without_scenarios(question, selected):
    text = question.strip().rstrip('？?')
    if not selected:
        return text
    # Removing a destination alone can leave “发货至” without its object.
    # Drop a supplementary route as a clause, or retain only a natural verb.
    segments = re.split('[，,]', text)
    if len(segments) > 2:
        segments = [part for index, part in enumerate(segments)
                    if not (0 < index < len(segments) - 1 and re.match(r'^(?:从|由)', part)
                            and re.search(r'(?:发货至|运输至|运往|发往)', part)
                            and matching_scenarios(part, selected))]
        text = '，'.join(segments)
    route_options = re.search(r'(?:从|由)[^，,？?]{1,55}(?:发货至|运输至|运往|发往)[^，,？?]{1,45}?(?=有哪些支持的交叉转运点)', text)
    if route_options and matching_scenarios(route_options[0], selected):
        text = (text[:route_options.start()] + text[route_options.end():]).replace('有哪些支持的交叉转运点', '有哪些可用的交叉转运点')
    prefix, rest = leading_condition(text, selected)
    if (prefix and matching_scenarios(prefix, selected) and _has_subject(rest)
            and not _has_operational_focus(prefix) and not re.match(r'但|而|否则', rest)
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
            head = re.search(r'(项目|活动|发货账户|账户|包裹|接口|系统|配件|整件)$', alias)
            if re.search(r'(交叉转运(?:点)?|CAXD)$', alias, re.I):
                route = r'(?:运输至|运至|发往|运往|发货至)\s*(?:Wayfair\s*)?' + pattern + r'点?'
                text = re.sub(route, '运达', text, flags=re.I)
            text = re.sub(r'(?:发往|运往|发货至|交付至|运输至)\s*' + pattern + '的', '', text, flags=re.I)
            if not head:
                pattern += r'(?:\s*的)?'
            text = re.sub(pattern, head[1] if head else '', text, flags=re.I)
    if not re.match(r'^[和与、]', question):
        text = re.sub(r'^[和与、]\s*', '', text)
    text = re.sub(r'在\s*(?:Wayfair\s*)?(?:包裹)?运输政策下[，,]?', '', text)
    text = re.sub(r'Wayfair\s+(?=(项目|活动|账户|运输政策))', '', text)
    text = re.sub(r'\s*[（(]\s*[）)]', '', text)
    text = re.sub(r'\s+', ' ', text).strip(' ，,')
    text = re.sub(r'(?<=[\u3400-\u9fff]) (?=[\u3400-\u9fff])', '', text)
    text = re.sub(r'^的|(?<=[，,])的', '', text)
    text = re.sub(r'(?:通过|经由|针对|使用|参与|涉及)\s*(?:时)?[，,]\s*', '', text)
    if text.endswith('的') and not re.search(r'何|哪|谁|怎么|怎样|多久|多少|什么', text):
        return ''
    if (re.search(r'(?:涉及|参与|使用|由|通过|为|从|在|属于|设置|是否|费率为)$', text)
            and not re.search(r'(?:如何|怎样|怎么)设置$', text)):
        return ''
    return text


def _same_intent(question, alias, selected, source_derived=False):
    core = _without_scenarios(question, selected).strip('？?')
    alias = alias.strip('？?')
    if not core:
        return False
    if ('如何处' in question and '如哪里' in alias) or re.search(r'会对[^，,？?]{1,35}会(?:带来|产生|造成)', alias):
        return False
    # Preserve the business action and its polarity even when only one
    # character changed (无法控制 cannot become 可以控制).
    negative = r'(?:无法|不能|不得|不可|不应|不需|不会|未能|未获|不属于|不必|未经|不允许)'
    if bool(re.search(negative, core)) != bool(re.search(negative, alias)):
        return False
    if any(term in core and term not in alias for term in ('必须', '除非', '可能', '仅限', '不得超过')):
        return False
    if bool(re.search(r'有几(?:种|个)|多少(?:种|个)|how many', core, re.I)) != bool(re.search(r'有几(?:种|个)|多少(?:种|个)|how many', alias, re.I)):
        return False
    if re.search(r'帮助|以便|以确保', core) and not re.search(r'帮助|以便|以确保', alias):
        return False
    if source_derived:
        # The candidate was composed from this same clause by one of the
        # finite interrogative substitutions; only model prose needs alignment.
        return True
    def normalize(text):
        text = re.sub(r'在什么情况下|什么情况下|在哪些情况下|何时|什么时候', '何时', text)
        text = re.sub(r'怎样|怎么|如何', '如何', text)
        text = re.sub(r'哪种|哪类|何种', '哪种', text)
        return ''.join(ch for ch in text.casefold() if ch.isalnum())
    left, right = normalize(core), normalize(alias)
    if not left or not right:
        return False
    fronted = re.fullmatch(r'(.+?)如何([\u3400-\u9fff]{1,3})', left)
    if fronted and right == '如何' + fronted[2] + fronted[1]:
        return True
    shared = sum(match.size for match in SequenceMatcher(None, left, right, autojunk=False).get_matching_blocks())
    return shared >= 0.78 * max(len(left), len(right))


def _fallback_question(question, selected, preserve=None):
    original = _without_scenarios(question, selected)
    if not original:
        return ''
    duration = re.search(r'(?:可(?:以)?|能)延长多久的([^，,？?]+时间)$', original)
    if duration:
        candidate = _short_question(question, original[:duration.start()] + duration[1] + '可以延长多久',
                                    duration[1], selected, preserve)
        if candidate:
            return candidate
    reduced = _short_question(question, original, original, selected, preserve)
    if reduced:
        return reduced
    # Keep the field, operation and requirement in place. Restrict question
    # substitutions to the named object rather than rewriting every “什么”.
    info = re.search(r'(包含|显示|输入|填写|列出)什么信息$', original)
    if info:
        wording = original[:info.start()] + info[1] + '哪些信息'
        candidate = _short_question(question, wording, info[1], selected, preserve)
        if candidate:
            return candidate
    eligibility = re.fullmatch(r'(.*?)谁有资格(.+)', original)
    if eligibility:
        candidate = _short_question(question, eligibility[1] + '谁符合' + eligibility[2] + '的条件',
                                    eligibility[2], selected, preserve)
        if candidate:
            return candidate
    forward_definition = re.fullmatch(r'什么是(.+)', original)
    if forward_definition:
        subject = forward_definition[1]
        candidate = _short_question(question, subject + '是指什么', subject, selected, preserve)
        if candidate:
            return candidate
    if original.endswith('是什么'):
        topic = original[:-3]
        explicit_definition = topic.endswith('的定义')
        subject = topic.removesuffix('的定义')
        known_name = any(subject.casefold() == term.casefold()
                         for aliases in load_scenario_catalog().values() for term in aliases)
        if explicit_definition or known_name:
            wording = '什么算' + subject
        elif topic.endswith(('地点', '地址', '位置')):
            wording = topic + '在哪里'
        elif topic.endswith(('条件', '影响', '要求', '好处', '措施')):
            wording = topic + '有哪些'
        else:
            wording = topic + '具体是什么'
        candidate = _short_question(question, wording, subject, selected, preserve)
        if candidate:
            return candidate
    awkward = re.fullmatch(r'(.+?)(?:应|要)注意什么关于(.+)', original)
    if awkward:
        candidate = _short_question(question, f'{awkward[1]}，{awkward[2]}需要注意什么', awkward[2], selected, preserve)
        if candidate:
            return candidate
    replacers = (
        ('字段应确保什么', '字段应符合哪些要求'), ('信息应确保什么', '信息应符合哪些要求'),
        ('电话是多少', '电话号码是什么'), ('手机号是多少', '手机号码是什么'), ('应注意什么', '应注意哪些事项'),
        ('发送什么报告', '发送哪种报告'), ('需要提供什么', '须提供什么'), ('什么原则', '哪些原则'),
        ('受什么影响', '受哪些因素影响'), ('产生什么影响', '产生哪些影响'), ('采取什么措施', '采取哪些措施'),
        ('何种', '哪种'), ('多少天', '几天'), ('多长时间', '多久'), ('取决于什么', '由什么决定'), ('有何', '有哪些'), (r'(?<!如)何处', '哪里'), ('需要注意什么', '有哪些注意事项'),
        ('在什么情况下', '在哪些情况下'), ('什么情况下', '在什么情形下'), ('哪项', '哪一项'), ('多久', '多长时间'),
        ('基于什么确定', '根据什么来确定'), ('怎样的变化', '哪些变化'), ('需要多长时间', '要多久'), ('提供什么信息', '提供哪些信息'), ('承担什么成本', '承担哪些成本'), ('是什么', '是指什么'), ('怎么办', '怎样处理'), ('如何', '怎样'), ('怎样', '如何'), ('怎么', '如何'),
        ('是否', '是不是'), ('有哪些', '有什么'), ('哪些类型', '哪几类'), ('哪些规定', '什么规定'), ('哪些', '哪些具体'), ('哪个', '哪一个'), ('哪类', '哪种'),
        ('什么步骤', '哪些步骤'), ('什么准则', '哪些准则'), ('什么条件', '哪些条件'),
        ('哪两种', '哪两类'), ('哪种', '何种'), ('什么方式', '哪种方式'), ('什么功能', '哪些功能'), ('什么作用', '哪些作用'), ('什么帮助', '哪些帮助'), ('什么要求', '哪些要求'),
        ('什么操作', '哪些操作'), ('有什么', '有哪些'), ('在哪里', '在哪儿'),
        ('什么时候', '何时'), ('做什么', '做哪些事'), ('哪里', '何处'), ('谁负责', '谁来负责'), ('由谁', '由哪一方'), ('为什么', '为何'), ('谁仍为', '哪一方仍为'),
        (r'\bHow can I\b', 'How do I'), (r'\bWhat are the steps to\b', 'How do I'),
        ('在何时之前', '在什么时间之前'), ('何时', '什么时候'), ('用于什么$', '有什么用途'), ('什么样的', '哪种'),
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


def _preserved_focus(row, selected, catalog):
    preserve = {} if selected else matching_scenarios(row['q'], catalog)
    _, main = leading_condition(row['q'], row['wayfair_source_conditions'])
    fees = matching_scenarios(main, load_scenario_catalog('cost_item'))
    preserve.update(fees)
    if '费率' in main:
        preserve['费率'] = ('费率',)
    for term in row['wayfair_source_conditions']:
        if term in main and matching_scenarios(term, fees):
            preserve[term] = (term,)
    return preserve


def annotate_scenarios(rows, catalog, request_rows):
    """Validate initial annotations and repair incomplete ones with the same workflow."""
    pending = []
    for row in rows:
        terms = row.pop('_source_conditions', [])
        markers = row.pop('_scenario_markers', {})
        required = row.pop('_clause_conditions', [])

        # Ground vocabulary in this excerpt. Both the question
        # and its answer must refer to each value, independent of the model labels.
        evidence = row.pop('_scenario_evidence', row['source_quote'])
        for match in re.finditer(r'(?:^|[，,]\s*)((?:非)?定制\s*SKU)\s*的', row['q'], re.I):
            modifier = ''.join(match[1].split()).casefold()
            if modifier in ''.join(row['a'].split()).casefold() and modifier in ''.join(evidence.split()).casefold():
                terms.append(modifier)
        row['wayfair_source_conditions'] = list(dict.fromkeys(terms))
        grounded = matching_scenarios(evidence + '\n' + '|'.join(terms), catalog)
        candidates = matching_scenarios(row['q'], matching_scenarios(row['a'], grounded))
        # A quoted product/menu name or the object of an eligibility question
        # is the subject. Retain it verbatim, even if it contains a catalog term.
        scope_text = re.sub(r'“[^”]+”(?=工具|功能|页面|选项|栏目|系统)|符合[^，,？?]{1,18}资格', '', row['q'])
        candidates = matching_scenarios(scope_text, candidates)
        prefix, main_clause = leading_condition(row['q'], terms)
        # A fee item being priced or compared is the object of the question;
        # geography, account and fulfilment can still limit that same fee.
        for fee in matching_scenarios(main_clause, load_scenario_catalog('cost_item')):
            candidates.pop(fee, None)
        certain = matching_scenarios(prefix + '|' + '|'.join(required), candidates)
        for path in re.finditer(r'(?:发往|运往|发货至|交付至|运输至|从)\s*([^，,？?]{1,16}?)(?=的|客户|境内|仓库|交叉转运点)', row['q']):
            certain.update(matching_scenarios(path[1], candidates))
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
            topic = re.sub(r'^什么(?:是|算|叫)|(?:的定义(?:是什么)?|是指什么|是什么)$', '', topic).strip()
            quoted = re.fullmatch(r'[“「‘\"](.+?)[”」’\"](?:服务|项目|模式|工具|功能)?', topic)
            subject = quoted[1] if quoted else topic
            for label, aliases in list(candidates.items()):
                if any(subject.casefold() in (term.casefold(), term.casefold() + '服务') for term in aliases):
                    candidates.pop(label)
                    certain.pop(label, None)
        if prefix or required or (terms and (not is_definition or certain)):
            row['scope_qualified'] = True
        unmapped = {word: (word,) for word in required if not matching_scenarios(word, certain)}
        if not is_definition:
            for term in terms:
                # A verified but uncatalogued adjectival qualifier (“试点批次的”)
                # can be removed with its particle.
                for modifier in re.findall(r'(?:^|[，,])([^，,]+?)的', row['q']):
                    if ''.join(modifier.split()).casefold() == term.casefold():
                        unmapped[modifier] = (modifier,)
        if (prefix and not _has_operational_focus(prefix) and _has_subject(main_clause)
                and any(not matching_scenarios(term, candidates)
                        and ''.join(term.split()).casefold() in ''.join(prefix.split()).casefold() for term in terms)):
            # Keep the verified original wording including spaces in SKU codes.
            unmapped[prefix] = (prefix,)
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
        preserve = _preserved_focus(row, selected, catalog)
        alias = metadata.get('短问', '')
        derived = _fallback_question(row['q'], selected, preserve)
        if derived and _same_intent(row['q'], derived, selected, source_derived=True):
            row['synonyms_title'] = [derived]
            row['scope_free_question_verified'] = True
            return True
        if matching_scenarios(alias, {key: terms for key, terms in catalog.items()
                                      if key not in mentioned}):
            return False
        short = _short_question(row['q'], alias, metadata.get('焦点', ''), selected, preserve)
        if short and _same_intent(row['q'], short, selected):
            row['synonyms_title'] = [short]
            row['scope_free_question_verified'] = True
            return True
        return False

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
                short = _fallback_question(row['q'], selected, _preserved_focus(row, selected, catalog))
                if short and _same_intent(row['q'], short, selected, source_derived=True):
                    row['synonyms_title'] = [short]
                    row['scope_free_question_verified'] = True
                else:
                    logging.warning('Wayfair 短问待复核 file=%s pages=%s question=%s',
                                    row['from_file_name'], row['from_page'], row['q'])
