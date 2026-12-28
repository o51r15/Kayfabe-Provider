"""The shows this provider knows, and which week was which episode.

There is no database of these shows to ask, so the catalog (shows.json)
says when each was on: `runs` of weekly dates, less the weeks it was `off`.
That is enough to number them. A season is a calendar year and episodes
count up from its first week, which is how TheTVDB numbers weekly
wrestling, so files named for TheTVDB line up.

A show's own first season can start late in a year and belong with the
next one (World Class starts on 26 December 1981): `first_season_year`.
"""
import datetime
import json
import logging
import os
import re
import threading

from .config import config

log = logging.getLogger(__name__)

BUILT_IN = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                        'shows.json')
KEY_RE = re.compile(r'^[a-z0-9]+$')
WEEK = datetime.timedelta(days=7)
# A recap can be dated a day or two either side of the broadcast: a show
# that aired on different days in different cities, or a typing slip.
NEAR = datetime.timedelta(days=3)

_lock = threading.Lock()
_state = {'shows': None, 'rows': {}}


def _date(value):
    return datetime.date.fromisoformat(value)


def check(show):
    """What is wrong with a catalog entry, or None."""
    if not isinstance(show, dict):
        return 'not an object'
    if not KEY_RE.match(str(show.get('key') or '')):
        return 'key must be lower-case letters and numbers'
    if not show.get('title'):
        return 'no title'
    try:
        runs = [(_date(a), _date(b)) for a, b in show.get('runs') or []]
        [_date(d) for d in show.get('off') or []]
        span = show.get('reviews411')
        if span:
            _date(span['from']), _date(span['to']), span['slug'] + ''
    except (KeyError, TypeError, ValueError) as exc:
        return 'bad dates (%s)' % exc
    if not runs or any(b < a for a, b in runs):
        return 'runs must be [first date, last date] pairs'
    return None


def _read(path):
    with open(path, encoding='utf-8') as handle:
        data = json.load(handle)
    return data.get('shows') if isinstance(data, dict) else data


def _load():
    found = {}
    for path in (BUILT_IN, config.shows_file):
        if not path:
            continue
        try:
            entries = _read(path) or []
        except (OSError, ValueError) as exc:
            log.error('cannot read %s: %s', path, exc)
            continue
        for show in entries:
            problem = check(show)
            if problem:
                log.error('%s: skipping %r: %s', path,
                          show.get('key') if isinstance(show, dict) else show,
                          problem)
                continue
            found[show['key']] = show
    return found


def shows():
    with _lock:
        if _state['shows'] is None:
            _state['shows'] = _load()
        return _state['shows']


def reload():
    with _lock:
        _state['shows'] = None
        _state['rows'] = {}


def show(key):
    return shows().get(key)


def airdates(entry):
    off = {_date(d) for d in entry.get('off') or []}
    out = []
    for first, last in entry['runs']:
        day, last = _date(first), _date(last)
        while day <= last:
            if day not in off:
                out.append(day)
            day += WEEK
    return sorted(set(out))


def rows(key):
    """Every episode of a show, in order: {date, season, year, number}."""
    entry = show(key)
    if not entry:
        return []
    with _lock:
        if key in _state['rows']:
            return _state['rows'][key]
    dates = airdates(entry)
    first_year = int(entry.get('first_season_year') or dates[0].year)
    out, counts = [], {}
    for day in dates:
        year = max(day.year, first_year)
        counts[year] = counts.get(year, 0) + 1
        out.append({'date': day.isoformat(), 'year': year,
                    'season': year - first_year + 1,
                    'number': counts[year]})
    with _lock:
        _state['rows'][key] = out
    return out


def slot(key, day):
    """The episode row a recap dated `day` belongs to, or None."""
    try:
        day = _date(day) if isinstance(day, str) else day
    except ValueError:
        return None
    best, best_gap = None, None
    for row in rows(key):
        gap = abs(_date(row['date']) - day)
        if gap <= NEAR and (best is None or gap < best_gap):
            best, best_gap = row, gap
    return best
