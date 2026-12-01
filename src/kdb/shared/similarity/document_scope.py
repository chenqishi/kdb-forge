"""Source conditions used in both mining and ingestion of Wayfair document QA."""


def wayfair_document_scope(metadata, title=''):
    """Read the scope from an extraction row or its stored ES metadata."""
    if not isinstance(metadata, dict):
        return None
    conditions = metadata.get('wayfair_source_conditions')
    tags = metadata.get('scenario_tags', [])
    if not (isinstance(conditions, list) and isinstance(tags, list)
            and all(isinstance(value, str) for value in (*conditions, *tags))):
        return None
    # A recognized conditional heading can lack any individually verified terms.
    # Such a row is safe to compare only with the same qualified question.
    title_guard = None
    if metadata.get('scope_qualified') is True and not conditions:
        title_guard = ' '.join((metadata.get('q') or title).split()).casefold()
    return frozenset(conditions), frozenset(tags), title_guard
