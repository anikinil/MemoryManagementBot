"""Small JSON-backed memory store for the Telegram bot."""

import json
import os
import tempfile
from datetime import datetime
from pathlib import Path
from threading import RLock
from uuid import uuid4


MEMORY_FILE = Path(os.environ.get(
    'MEMORY_BOT_MEMORY_FILE', str(Path(__file__).with_name('memory.json'))
))
_LOCK = RLock()


def _write_json(path, value):
    """Replace a JSON file atomically rather than partially overwriting it."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(
            mode='w', encoding='utf-8', dir=path.parent, delete=False
        ) as stream:
            temporary = Path(stream.name)
            json.dump(value, stream, indent=2, ensure_ascii=False)
            stream.write('\n')
        os.replace(temporary, path)
    finally:
        if temporary is not None and temporary.exists():
            temporary.unlink()


def _strings(value, label, lowercase=False):
    if value is None:
        return []
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise ValueError(f'{label} must be a list of strings.')
    items = [item.strip().casefold() if lowercase else item.strip() for item in value]
    return list(dict.fromkeys(item for item in items if item))


def _load():
    if not MEMORY_FILE.exists():
        _write_json(MEMORY_FILE, [])
    original = json.loads(MEMORY_FILE.read_text(encoding='utf-8'))
    if not isinstance(original, list):
        raise ValueError('Memory must contain a JSON array of entries.')
    entries = []
    ids = set()
    for item in original:
        if not isinstance(item, dict) or not isinstance(item.get('content'), str):
            raise ValueError('Every memory entry must contain text content.')
        entry = dict(item)
        entry['id'] = str(item.get('id') or uuid4())
        if entry['id'] in ids:
            raise ValueError('Memory entry IDs must be unique.')
        ids.add(entry['id'])
        entry['tags'] = _strings(item.get('tags', []), 'tags', lowercase=True)
        entry['dates'] = _strings(item.get('dates', []), 'dates')
        entry['times'] = _strings(item.get('times', []), 'times')
        entries.append(entry)
    if entries != original:
        _write_json(MEMORY_FILE, entries)
    return entries


def _history_path():
    return MEMORY_FILE.with_name(MEMORY_FILE.stem + '_log.json')


def _history():
    path = _history_path()
    history = json.loads(path.read_text(encoding='utf-8')) if path.exists() else []
    if not isinstance(history, list) or not all(isinstance(state, list) for state in history):
        raise ValueError('Memory history must contain an array of snapshots.')
    return history


def _commit(previous, updated):
    _write_json(_history_path(), (_history() + [previous])[-50:])
    _write_json(MEMORY_FILE, updated)


def init_memory():
    with _LOCK:
        return _load()


def get_last_state():
    with _LOCK:
        return _load()


def get_tags():
    return sorted({tag for entry in get_last_state() for tag in entry['tags']})


def get_displayed_tags():
    return sorted({
        tag for entry in get_last_state() if entry.get('displayed')
        for tag in entry['tags']
    })


def save(content, tags, date='', time=''):
    if not isinstance(content, str) or not content.strip():
        raise ValueError('A memory entry must have nonempty text content.')
    if not isinstance(date, str) or not isinstance(time, str):
        raise ValueError('Date and time must be strings; use an empty string when unspecified.')
    if date:
        datetime.strptime(date, '%d.%m.%Y')
    if time:
        datetime.strptime(time, '%H:%M')
    entry = {
        'id': str(uuid4()),
        'content': content.strip(),
        'tags': _strings(tags, 'tags', lowercase=True),
        'dates': [date] if date else [],
        'times': [time] if time else [],
    }
    with _LOCK:
        entries = _load()
        _commit(entries, entries + [entry])
    return {'status': 'saved', 'entry': entry}


def _select(entries, tags=None, dates=None, time=None, additive=False, exclude_tags=None):
    if not isinstance(additive, bool):
        raise ValueError('additive must be true or false.')
    tags = set(_strings(tags, 'tags', lowercase=True))
    excluded = set(_strings(exclude_tags, 'exclude_tags', lowercase=True))
    dates = set(_strings(dates, 'dates'))
    times = set(_strings(time, 'time'))
    selected = []
    for entry in entries:
        entry_tags = set(entry['tags'])
        matches_tags = not tags or (tags <= entry_tags if additive else bool(tags & entry_tags))
        if (matches_tags and not excluded & entry_tags
                and (not dates or dates & set(entry['dates']))
                and (not times or times & set(entry['times']))):
            selected.append(entry)
    return selected


def read(tags=None, dates=None, time=None, additive=False, exclude_tags=None):
    with _LOCK:
        return _select(_load(), tags, dates, time, additive, exclude_tags)


def display(tags, additive=False, exclude_tags=None):
    with _LOCK:
        entries = _load()
        selected = _select(entries, tags=tags, additive=additive, exclude_tags=exclude_tags)
        selected_ids = {entry['id'] for entry in selected}
        updated = [dict(entry, displayed=entry['id'] in selected_ids) for entry in entries]
        # Display changes are not recorded as undoable edits.
        _write_json(MEMORY_FILE, updated)
        return {'status': 'displayed', 'entries': selected}


def delete(ids):
    ids = set(_strings(ids, 'ids'))
    if not ids:
        raise ValueError('Provide at least one entry ID to delete.')
    with _LOCK:
        entries = _load()
        if not ids <= {entry['id'] for entry in entries}:
            raise ValueError('One or more entry IDs do not exist; nothing was deleted.')
        deleted = [entry for entry in entries if entry['id'] in ids]
        _commit(entries, [entry for entry in entries if entry['id'] not in ids])
    return {'status': 'deleted', 'entries': deleted}


def undo(n=1):
    if isinstance(n, bool) or not isinstance(n, int) or n < 1:
        raise ValueError('The number of changes to undo must be a positive integer.')
    with _LOCK:
        history = _history()
        if n > len(history):
            raise ValueError('There are not enough saved changes to undo.')
        restored = history[-n]
        _write_json(MEMORY_FILE, restored)
        _write_json(_history_path(), history[:-n])
    return {'status': 'undone', 'changes': n, 'entries': restored}
