"""Keep Wayfair document answers extractive while questions remain freely searchable."""

import bisect
import logging
import re


def original_page_text(pages):
    for items in pages.values():
        for item in items:
            if item.get('type') == 'text' and (item.get('is_translate') in (1, '1') or item.get('ori_text_content')):
                item['text_content'] = item.get('ori_text_content') or ''
    return pages


def extractive_answer(question, answer, quote, body, previous, terms):
    """Copy complete policy statements from the parsed source, including their qualifiers."""
    # The model may join PDF lines. Map that match back to actual source characters;
    # case, punctuation, units and the stored evidence come from the document.
    needle = ''.join(quote.split())
    compact = ''.join(body.split())
    if not needle or compact.count(needle) != 1:
        return None
    pos = body.find(quote)
    if pos >= 0:
        end = pos + len(quote)
    else:
        offsets = [i for i, c in enumerate(body) if not c.isspace()]
        index = compact.index(needle)
        pos, end = offsets[index], offsets[index + len(needle) - 1] + 1

    # Do not trust a model's answer merely because it supplied a real quotation.
    # A shortened answer copied from the right quotation can have its omitted
    # clauses restored. An unaligned free rewrite goes through normal re-extraction.
    key = ''.join(quote.split()).strip('。.!！')
    proposed = ''.join(answer.split()).strip('。.!！')
    # The heading verifier may already have corrected a generic parcel-type
    # prefix. Compare the remaining assertion when that exact type is in evidence.
    if '按' in answer and '运输政策，' in answer and any(t in key for t in ('大型包裹', '小型包裹')):
        proposed = proposed.split('运输政策，', 1)[-1].removeprefix('所有')
    if not key or not proposed or not (key in proposed or proposed in key):
        return None

    # Require each independently asked part to have its own source clause.
    # A single citation about pickup must not answer a second question about
    # transportation accounts just because both concern the same order.
    asks = r'谁|何种|如何|怎么|什么|哪些|哪(?:个|一?[种类方])|是否|为何|多少|\b(?:who|what|when|why|how|which)\b'
    parts = [part for part in re.split(r'[，,；;？?]|以及|同时', question)
             if re.search(asks, part, re.I)]
    if len(parts) > 1:
        clauses = [c for c in re.split(r'[。！？!?]|(?<=\.)\s+', quote) if c.strip()]
        used = set()
        for part in parts:
            words = set(re.findall(r'(?=([\u3400-\u9fff]{2}))', re.sub(asks, ' ', part)))
            words.update(re.findall(r'[A-Za-z]{3,}', part.lower()))
            matches = [(sum(word in c.lower() for word in words), i) for i, c in enumerate(clauses) if i not in used]
            score, i = max(matches, default=(0, -1))
            if score < 2:
                return None
            used.add(i)

    # Locate physical list markers before looking for sentence punctuation. A
    # marker may occupy its own PDF line and never belongs to the preceding item.
    marker = r'(?m)^[ \t]*(?:[•●▪]|(?=\|[^\n]*\|)|\d{1,3}[.)、](?!\d))[ \t]*'
    items = list(re.finditer(marker, body))
    # Non-blank lines sometimes wrap mid-word or mid-clause. Only an actual
    # sentence end, a hard paragraph break or a new item limits expansion.
    # A period inside a decimal, abbreviation or URL is not a terminator.
    stops = list(re.finditer(r'(?m)[。！？!?]|\.(?=\s|$)(?<!\b[A-Z]\.)|\n[ \t]*\n|^[ \t\xa0]*(?=(?:注意|注|备注|Note|Important)[：:])', body))
    left = max([0] + [m.end() for m in stops if m.end() <= pos]
               + [m.end() for m in items if m.end() <= pos])
    end_at = min([len(body)] + [m.start() for m in items if m.start() >= end]
                 + [(m.start() if m[0].startswith('\n') else m.end()) for m in stops if m.end() >= end])
    # Ignore any preceding section title on its own line when the quoted text
    # already starts on a fresh line. Keep a preceding soft wrap unless it can
    # actually be recognized as a heading.
    header = re.search(r'(?:^|\n)[^\n。！？!?]{1,100}[：:]\s*\n\s*$', body[left:pos])
    if header:
        left += header.end()
    elif re.fullmatch(r'[^\n。！？!?]{1,34}(?:政策|账户设置|操作指南|概览|常见问题|指南|Overview|Policy)\s*\n\s*', body[left:pos], re.I):
        left = pos
    pos, end = left, end_at

    # Admit full groups for an enumeration question. If another adjacent list
    # member lies outside the cited source, request a complete extraction instead
    # of guessing how far across sections or pages the list extends.
    asks_set = re.search(r'哪些|哪几|全部|所有.*(?:要求|项目|步骤)|what (?:are|steps|requirements)|which (?:items|steps)', question, re.I)
    if asks_set and items and not re.search(r'、[^。]{1,100}(?:或|及|和)|\b(?:and|or)\b[^.]*,', quote, re.I):
        current = next((i for i, m in reversed(list(enumerate(items))) if m.start() <= pos), None)
        if current is not None:
            if current > 0:
                preceding_item = body[items[current - 1].end():items[current].start()].strip()
                if not re.search(r'\n\s*\n|[。.!?！？]\s*\n[^\n]+[：:]\s*$', preceding_item):
                    return None
            later = next((m for m in items[current + 1:] if m.start() >= end), None)
            if later and not body[end:later.start()].strip():
                return None
        elif any(not body[end:m.start()].strip() for m in items if m.start() >= end):
            return None

    # A contiguous qualifying exception or footnote may follow a sentence.
    # Copy its complete statement, never the next bullet's marker.
    tail = re.compile(r'\s*(?:但(?:是)?|除非|例外[：:]|注[：:]|\*|except\b|unless\b|however\b|note\s*:)', re.I)
    while tail.match(body, end):
        more = min([len(body)] + [m.start() for m in items if m.start() >= end]
                   + [m.end() for m in stops if m.start() >= end and not m[0].startswith('\n')])
        if more <= end:
            break
        end = more
    exact = body[pos:end].strip().rstrip('•●▪').strip()
    if not exact:
        return None
    readable = re.sub(r'(?<=[\u3400-\u9fff])[^\S\n]*\n\s*(?=[\u3400-\u9fff])', '', exact)
    missing = [term for term in terms if ''.join(term.split()).casefold() not in ''.join(exact.split()).casefold()]
    # A scope prefix supplies only names seen in the source and independently
    # checked against both formal fields. Do not retain extra model assertions.
    if re.search(r'示例|假设|例如', question) and re.search(r'示例|假设|例如', answer) and not re.search(r'示例|假设|例如', exact):
        missing.append('示例')
    if missing:
        nearby = (previous + '\n' + body[:pos])[-900:]
        context = ''.join((nearby + exact).split()).casefold()
        if any(''.join(t.split()).casefold() not in context for t in missing):
            return None
        prefix = '适用范围：' if re.search(r'[\u3400-\u9fff]', question) else 'Scope: '
        readable = prefix + ' / '.join(missing) + '\n' + readable
    return readable, exact


def complete_policy_list(rows, pages_data, filename, window):
    """Retain coverage of enumerated, explicitly scoped requirements in the original."""
    page_numbers, offsets, pieces = [], [], []
    length = 0
    for page in sorted(map(int, pages_data)):
        text = '\n'.join(x.get('text_content', '') for x in pages_data[str(page)] if x.get('type') == 'text')
        offsets.append(length)
        page_numbers.append(page)
        pieces.append(text)
        length += len(text) + 1
    document = '\n'.join(pieces)
    compact_document = ''.join(document.split())
    complete_question_lists(rows, document, offsets, page_numbers, filename, window)
    scope_header = re.compile(r'(?im)^[ \t]*(?:以下|下列)(?:要求|规定|条款|规则)[^。！？\n]{0,18}?适用于'
                              r'(?P<zh>[^：:。！？\n]{2,100})[：:]\s*(?=\n\s*[●•▪])|'
                              r'^[ \t]*the following (?:requirements|terms|rules|policies) apply to '
                              r'(?P<en>[^:\n]{2,110}):\s*(?=\n\s*[●•▪])')
    marker = re.compile(r'(?m)^[ \t]*[●•▪][ \t]*')
    for heading in scope_header.finditer(document):
        scope = (heading['zh'] or heading['en']).strip()
        # A new paragraph after a blank line closes this list. Blank lines
        # between markers are layout only and do not start a new section.
        section = document[heading.end():]
        stop = re.search(r'\n[ \t\xa0]*\n(?!\s*[●•▪])|(?<=[。！？.!?])\s*\n[^\n：:。！？.!?]{2,60}\s*\n(?=\s*[●•▪])|\n[^\n]{1,60}示例\s*\n', section)
        if stop:
            section = section[:stop.start()]
        marks = list(marker.finditer(section))
        parent = ''
        for index, mark in enumerate(marks):
            end = marks[index + 1].start() if index + 1 < len(marks) else len(section)
            text = section[mark.end():end].strip()
            if not text:
                continue
            topic = re.match(r'([^。！？\n:：]{1,65})[:：]\s*', text)
            if topic and not text[topic.end():]:
                parent = topic[1].strip()
                continue
            start = heading.end() + mark.end() + len(section[mark.end():end]) - len(section[mark.end():end].lstrip())
            item_page = page_numbers[bisect.bisect_right(offsets, start) - 1]
            if not window[0] <= item_page <= window[1]:
                continue
            if not topic:
                topic = re.search(r'[“「"]([^”」"\n]{2,45})[”」"]', text)
            short_topic = topic[1].strip() if topic else ''
            copied = re.sub(r'(?<=[\u3400-\u9fff])[^\S\n]*\n\s*(?=[\u3400-\u9fff])', '', text)
            prefix = heading[0].strip()
            if parent:
                prefix += '\n' + parent + ('：' if heading['zh'] else ':')
            scope_start = page_numbers[bisect.bisect_right(offsets, heading.start()) - 1]
            item_end = page_numbers[bisect.bisect_right(offsets, start + len(text) - 1) - 1]
            canonical = ''.join(text.split())
            matched = []
            for row in rows:
                # Identical sentences may occur in multiple sections. Only
                # update an existing question when its actual source is unique.
                proof = ''.join(row['source_quote'].split()).lstrip('●•▪')
                if proof and proof in canonical and compact_document.count(proof) == 1:
                    matched.append(row)
            if not matched and short_topic:
                title = (f'{parent}中，{short_topic}有哪些要求？' if parent and heading['zh']
                         else f'{short_topic}有哪些要求？' if heading['zh'] else f'What are the requirements for {short_topic}?')
                row = dict(q=title, from_file_name=filename, _source_conditions=[], _scenario_markers={})
                rows.append(row)
                matched.append(row)
            elif not matched:
                logging.warning('Wayfair 文档列表条款待原文复核 file=%s page=%s 条目缺少可核题名=%s',
                                filename, item_page, text[:100])
            for row in matched:
                subject = short_topic if short_topic and short_topic not in row['q'] else ''
                if scope not in row['q']:
                    if heading['zh']:
                        scope_text = scope + ('中的' + subject if subject else '')
                        row['q'] = f'对于{scope_text}，' + row['q']
                    else:
                        scope_text = scope + (' (' + subject + ')' if subject else '')
                        row['q'] = f'For {scope_text}, ' + row['q']
                elif subject:
                    row['q'] = (f'关于{subject}，' if heading['zh'] else f'For {subject}, ') + row['q']
                row.update(a=prefix + '\n' + copied, source_quote=text, from_page=[scope_start, item_end],
                           _scenario_evidence=prefix + '\n' + text)
                if scope not in row['_source_conditions']:
                    row['_source_conditions'].append(scope)


def complete_question_lists(rows, document, offsets, page_numbers, filename, window):
    """Recover a source question followed by an explicit, possibly cross-page list."""
    header = re.compile(r'(?im)^[ \t]*(?P<question>[^\n。！？!?]{2,150}[?？])[ \t\xa0]*\n'
                        r'[ \t]*(?P<intro>[^\n。！？!?]{1,180}(?:下列|以下|如下|following)[^\n:：]{0,60}[:：])'
                        r'[ \t\xa0]*\n(?=[ \t]*[•●▪])')
    for h in header.finditer(document):
        first_page = page_numbers[bisect.bisect_right(offsets, h.start('question')) - 1]
        if not window[0] <= first_page <= window[1]:
            continue
        section = document[h.end():]
        stop = re.search(r'\n[ \t\xa0]*\n|\n[ \t\xa0]*(?:注意|注|备注|说明|Note|Important)\s*[:：]|'
                         r'\n[^\n]{2,100}[？?]\s*\n', section, re.I)
        if stop:
            section = section[:stop.start()]
        if len(re.findall(r'(?m)^[ \t]*[•●▪]', section)) < 2:
            continue
        exact = document[h.start('intro'):h.end() + len(section)].strip()
        if any(''.join(exact.split()) in ''.join(row['a'].split()) for row in rows):
            continue
        q = h['question'].strip()
        last_page = page_numbers[bisect.bisect_right(offsets, h.end() + len(section) - 1) - 1]
        rows.append(dict(q=q, a=exact, from_file_name=filename, from_page=[first_page, last_page],
                         source_quote=exact, _source_conditions=[], _scenario_markers={}))
