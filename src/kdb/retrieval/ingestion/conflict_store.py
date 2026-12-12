"""Index-scoped storage boundary for deduplication jobs (Elasticsearch 8.17)."""
import copy
import hashlib
import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path

from elasticsearch import NotFoundError


def validate_index(index):
    if not isinstance(index, str) or not re.fullmatch(r'[a-z0-9][a-z0-9_.-]*', index):
        raise ValueError('one explicit index is required; wildcards and index lists are forbidden')
    return index


def fingerprint(record):
    fields = {key: record.get(key) for key in ('data_type', 'title', 'content', 'keywords', 'ext_info', 'task_id')}
    return hashlib.sha256(json.dumps(fields, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


class KnowledgeStore:
    def __init__(self, interface, index, journal=None):
        self.interface = interface
        self.index = validate_index(index)
        self.journal = Path(journal) if journal else None
        self._refresh_pending = False

    def scan(self, kind, *, since=None, until=None, unaudited=False, task_id=None, only_unchecked=True,
             quality_level=None, from_type=None, missing_similarity_info=False):
        if kind not in {'qa', 'segment'}:
            raise ValueError('data_type must be qa or segment')
        query = {'attribute': {'data_type': kind, 'del_flag': 0}}
        if unaudited:
            query['attribute']['audit_result'] = -1
        if task_id:
            query['attribute']['task_id'] = task_id
        for key, value in (('quality_level', quality_level), ('from_type', from_type)):
            if value is not None:
                if not isinstance(value, str) or not value.strip():
                    raise ValueError(key + ' must be a nonempty string or None')
                query['attribute'][key] = value
        if since or until:
            query['insert_time'] = [since, until]
        rows = self.interface.engine.scroll_search(query, index_names=self.index, batch_size=200)
        try:
            for row in rows:
                if (row.get('data_type') != kind or row.get('del_flag', 0) != 0
                        or row.get('_index', self.index) != self.index):
                    raise ValueError('scan returned an out-of-scope record')
                if (unaudited and row.get('audit_result') != -1
                        or quality_level is not None and row.get('quality_level') != quality_level
                        or from_type is not None and row.get('from_type') != from_type):
                    continue
                # This object is stored with enabled=false; ES exists cannot distinguish [] from absent.
                if missing_similarity_info and any(key in row for key in ('similarity_info', 'simility_info')):
                    continue
                previous = row.get('dedup_check') or {}
                if only_unchecked and previous.get('status') == 'complete' and previous.get('fingerprint') == fingerprint(row):
                    continue
                yield row
        finally:
            if hasattr(rows, 'close'):
                rows.close()

    def recall(self, record, limit=60):
        kind = record.get('data_type')
        if kind not in {'qa', 'segment'}:
            raise ValueError('data_type must be qa or segment')
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 60:
            raise ValueError('candidate limit must be 1..60')
        text = str(record.get('title') or '') + '\n' + str(record.get('content') or '')
        vector = self.interface.embedding_tools.text2embedding(text)
        if vector is None:
            raise RuntimeError('embedding unavailable for candidate recall')
        attributes = [
            {'data_type': kind, 'del_flag': 0, 'audit_result': [0, 1, 2]},
            {'data_type': kind, 'del_flag': 0, 'quality_level': 'high'},
        ]
        routes = [
            {'query': text, 'attribute': attributes},
            {'vector': {'value': vector.tolist() if hasattr(vector, 'tolist') else list(vector)},
             'attribute': attributes},
        ]
        candidates, scores = {}, {}
        for query in routes:
            query['score_filters'] = False
            query['source_excludes'] = ['title_embedding', 'content_embedding',
                                        'indexes.embedding', 'image_indexes.embedding']
            # Keep route failures visible; a partial recall cannot complete a check.
            rows = self.interface.search_data(query, size=limit + 1, index_names=self.index)
            seen = set()
            for row in rows:
                if row.get('data_type') != kind or row.get('_index', self.index) != self.index:
                    raise ValueError('recall returned an out-of-scope candidate')
                identifier = row.get('_id')
                if not identifier:
                    raise ValueError('recall returned a candidate without an ID')
                if (identifier == record.get('_id') or row.get('del_flag', 0) != 0
                        or identifier in seen or len(seen) >= limit):
                    continue
                seen.add(identifier)
                candidates.setdefault(identifier, row)
                # RRF avoids comparing BM25 and vector scores on different scales.
                scores[identifier] = scores.get(identifier, 0.0) + 1.0 / (60 + len(seen))
        ordered = sorted(candidates, key=lambda identifier: (-scores[identifier], identifier))
        return [candidates[identifier] for identifier in ordered[:limit]]

    def read(self, identifier):
        client = self.interface.engine.get_client_by_index(self.index)
        try:
            raw = client.get(index=self.index, id=str(identifier))
        except NotFoundError:
            return None
        return {**raw['_source'], '_id': raw['_id'], '_seq_no': raw['_seq_no'],
                '_primary_term': raw['_primary_term']}

    def patch(self, expected, fields):
        identifier = expected['_id']
        fresh = self.read(identifier)
        if (not fresh or fresh.get('del_flag', 0) != 0 or fingerprint(fresh) != fingerprint(expected)
                or fresh.get('audit_result') != expected.get('audit_result')
                or any(key in expected and fresh.get(key) != expected[key] for key in ('quality_level', 'from_type'))):
            raise RuntimeError('knowledge changed since comparison; rerun required: ' + str(identifier))
        destructive = any(key in fields for key in ('title', 'content', 'del_flag'))
        if destructive and not self.journal:
            raise ValueError('a journal path is required for content changes')
        if self.journal:
            self.journal.parent.mkdir(parents=True, exist_ok=True)
            with self.journal.open('a', encoding='utf-8') as handle:
                handle.write(json.dumps({'time': datetime.now(timezone.utc).isoformat(), 'index': self.index,
                    'id': identifier, 'before': fresh, 'patch': fields}, ensure_ascii=False) + '\n')
                handle.flush()
                os.fsync(handle.fileno())
        client = self.interface.engine.get_client_by_index(self.index)
        result = client.update(index=self.index, id=identifier, doc=fields,
            if_seq_no=fresh['_seq_no'], if_primary_term=fresh['_primary_term'], refresh=destructive)
        if result.get('result') not in {'updated', 'noop'}:
            raise RuntimeError('ES did not confirm the update')
        if not destructive:
            self._refresh_pending = True
        return {**fresh, **fields}

    def refresh_pending(self):
        if not self._refresh_pending:
            return
        client = self.interface.engine.get_client_by_index(self.index)
        result = client.indices.refresh(index=self.index)
        if result.get('_shards', {}).get('failed') != 0:
            raise RuntimeError('ES did not confirm the dedup result refresh')
        self._refresh_pending = False

    def insert(self, record):
        data = copy.deepcopy(record)
        for key in ('_offline', '_id', '_seq_no', '_primary_term', '_index', 'score', 'dedup_action', 'dedup_plan'):
            data.pop(key, None)
        if not self.interface.process_one_data(data, index_name=self.index):
            raise RuntimeError('knowledge preparation failed')
        if not self.interface.engine.insert(data, index_names=self.index, refresh_imm=True):
            raise RuntimeError('new knowledge insertion failed; old records were preserved')
        return data

    def file_names(self):
        query = {'attribute': {'from_type_norm': ['document', 'html', 'manual'], 'del_flag': 0}}
        names = set()
        for row in self.interface.engine.scroll_search(query, batch_size=200, index_names=self.index):
            name = (row.get('ext_info') or {}).get('from_file_name')
            if name:
                names.add(name)
        return sorted(names)

    def file_records(self, name):
        if not name or len(name) > 256:
            raise ValueError('file name cannot be matched by keyword (empty or over 256 characters)')
        query = {'attribute': {'ext_info.from_file_name.keyword': name,
                 'from_type_norm': ['document', 'html', 'manual'], 'data_type': ['qa', 'segment'], 'del_flag': 0}}
        return list(self.interface.engine.scroll_search(query, batch_size=200, index_names=self.index))
