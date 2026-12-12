"""Industry-organized vocabulary; every knowledge record can use every group."""
import json
import re
import unicodedata
from functools import lru_cache

from kdb.shared.config.paths import resource_path


def normalize_term(value):
    return re.sub(r'\s+', ' ', unicodedata.normalize('NFKC', value).casefold().replace('’', "'")).strip()


@lru_cache(maxsize=1)
def load_vocabulary():
    with resource_path('knowledge_dedup', 'topic_vocabulary.json').open(encoding='utf-8') as handle:
        document = json.load(handle)
    if document['version'] != 1:
        raise ValueError('unsupported topic vocabulary version')
    generic = frozenset(normalize_term(word) for word in document['generic_terms'])
    aliases = {}
    for industry in document['industries']:
        for item in industry['terms']:
            canonical = normalize_term(item['term'])
            for value in [item['term'], *item['aliases']]:
                alias = normalize_term(value)
                if not canonical or not alias or canonical in generic or alias in generic:
                    raise ValueError('empty or generic topic vocabulary term')
                if alias in aliases and aliases[alias] != canonical:
                    raise ValueError('ambiguous topic vocabulary alias: ' + alias)
                aliases[alias] = canonical
    patterns = []
    for alias in sorted(aliases, key=lambda value: (-len(value), value)):
        left = r'(?<![a-z0-9_])' if re.match(r'[a-z0-9_]', alias[0]) else ''
        right = r'(?![a-z0-9_])' if re.match(r'[a-z0-9_]', alias[-1]) else ''
        patterns.append(left + re.escape(alias) + right)
    return aliases, re.compile('|'.join(patterns) if patterns else r'(?!)'), generic
