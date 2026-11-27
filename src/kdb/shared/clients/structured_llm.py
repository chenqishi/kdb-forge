"""Explicit direct LLM calls with JSON validation and measured usage."""
import hashlib
import json

import requests


class StructuredResponseError(ValueError):
    def __init__(self, message, content=None, finish_reason=None):
        raw = content if isinstance(content, str) else ''
        self.response_excerpt = raw[:512]
        self.finish_reason = finish_reason
        self.response_sha256 = hashlib.sha256(raw.encode('utf-8')).hexdigest()
        super().__init__(f'{message}; finish_reason={finish_reason}; response_chars={len(raw)}; '
                         f'sha256={self.response_sha256[:16]}')


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('duplicate JSON object key')
        result[key] = value
    return result


def _reject_constant(value):
    raise ValueError('non-standard JSON constant: ' + value)


def parse_response(content, finish_reason=None):
    try:
        if finish_reason not in (None, 'stop'):
            raise ValueError('LLM response did not finish normally')
        if not isinstance(content, str) or not content.strip():
            raise ValueError('LLM returned an empty result')
        text = content.strip()
        if text.startswith('```') and text.endswith('```'):
            header, separator, text = text.partition('\n')
            if not separator or header.lower() not in ('```', '```json'):
                raise ValueError('invalid JSON code fence')
            text = text[:-3].strip()
        parsed = json.loads(text, object_pairs_hook=_unique_object, parse_constant=_reject_constant)
        if not isinstance(parsed, dict):
            raise ValueError('LLM response must be a JSON object')
        return parsed
    except ValueError as exc:
        raise StructuredResponseError(str(exc), content, finish_reason) from exc


def record_usage(usage, raw):
    if usage is None:
        return
    usage['calls'] = usage.get('calls', 0) + 1
    raw = raw or {}
    for key, alias in [('input_tokens', 'prompt_tokens'), ('output_tokens', 'completion_tokens')]:
        value = raw.get(key, raw.get(alias))
        if value is not None:
            usage[key] = usage.get(key, 0) + int(value)
    total = raw.get('total_tokens')
    if total is None and ('input_tokens' in raw or 'prompt_tokens' in raw) and ('output_tokens' in raw or 'completion_tokens' in raw):
        total = raw.get('input_tokens', raw.get('prompt_tokens')) + raw.get('output_tokens', raw.get('completion_tokens'))
    if total is None:
        usage['unknown_usage_calls'] = usage.get('unknown_usage_calls', 0) + 1
    else:
        usage['total_tokens'] = usage.get('total_tokens', 0) + int(total)


def request_json(system, payload, config=None, usage=None):
    config = config or {}
    query = json.dumps(payload, ensure_ascii=False)
    raw_usage = {}
    finish_reason = None
    try:
        if config.get('endpoint'):
            if not config.get('api_key') or not config.get('model'):
                raise ValueError('LLM api_key and model are required')
            response = requests.post(config['endpoint'],
                headers={'Authorization': 'Bearer ' + config['api_key']},
                json={'model': config['model'], 'temperature': 0,
                      **({'response_format': {'type': 'json_object'}} if config.get('json_mode', True) else {}),
                      **({'enable_thinking': config['enable_thinking']} if 'enable_thinking' in config else {}),
                      'max_tokens': config.get('max_tokens', 1500),
                      'messages': [{'role': 'system', 'content': system}, {'role': 'user', 'content': query}]},
                timeout=config.get('timeout', 90))
            response.raise_for_status()
            body = response.json()
            raw_usage = body.get('usage') or {}
            content = body['choices'][0]['message']['content']
            finish_reason = body['choices'][0].get('finish_reason')
        else:
            from kdb.shared.clients.local_llm_adapter import request_knowledge_llm
            content = request_knowledge_llm(query=query, system_message=system,
                model_name=config.get('model'), provider=config.get('provider'),
                temperature=0, max_tokens=config.get('max_tokens', 1500), usage_out=raw_usage)
        return parse_response(content, finish_reason)
    finally:
        record_usage(usage, raw_usage)
