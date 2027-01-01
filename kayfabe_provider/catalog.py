"""The shows this provider knows, and which week was which episode.

The catalog (shows.json) names the shows, what each wrestling site calls
them, and where their air dates come from: either `runs` of weekly dates
(no last date: still on), less the weeks a show was `off`, or the show's list on TVmaze, which is
how a new episode of a running show turns up by itself.

Either way this is what numbers them. A season is a calendar year and
episodes count up from its first week, which is how TheTVDB numbers weekly
wrestling, so files named for TheTVDB line up. What doesn't fit that:

* `first_season_year`: a first season that starts late in a year and
  belongs with the next one (World Class starts on 26 December 1981).
* `season_starts`: seasons that weren't years. NXT had six before 2013.
  The years after the last one each get a season.
* `moved`, `extra`, `off`, `twice`: dates TheTVDB has on another day, has
  and TVmaze doesn't, the other way round, and nights with two episodes.

Any other wrestling show on TVmaze gets an entry made up on the spot, with
TVmaze's own numbers and m<its id> for a key.
"""
import datetime
import json
import logging
import os
import re
import threading

from . import maze
from .config import config

log = logging.getLogger(__name__)

BUILT_IN = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                        'shows.json')
KEY_RE = re.compile(r'^(?!m\d+$)[a-z0-9]+$')
MADE_UP_RE = re.compile(r'^m(\d+)$')
WEEK = datetime.timedelta(days=7)
# A recap can be dated a day or two either side of the broadcast: a show
# that aired on different days in different cities, or a typing slip.
NEAR = 3
NOTHING = []

_lock = threading.Lock()
_state = {'shows': None, 'rows': {}}


def _date(value):
    return datetime.date.fromisoformat(value)


def _runs(entry):
    """[(first, last)]. A run without a last date is still going."""
    return [(_date(a), _date(b) if b else datetime.date.today())
            for a, b in entry.get('runs') or []]


def check(show):
    """What is wrong with a catalog entry, or None."""
    if not isinstance(show, dict):
        return 'not an object'
    if not KEY_RE.match(str(show.get('key') or '')):
        return 'key must be lower-case letters and numbers'
    if not show.get('title'):
        return 'no title'
    try:
        runs = _runs(show)
        for name in ('off', 'extra', 'twice', 'season_starts'):
            [_date(d) for d in show.get(name) or []]
        for a, b in (show.get('moved') or {}).items():
            _date(a), _date(b)
    except (AttributeError, TypeError, ValueError) as exc:
        return 'bad dates (%s)' % exc
    for name in show.get('reviews411') or []:
        try:
            re.compile(name)
        except (TypeError, re.error) as exc:
            return 'reviews411: %r (%s)' % (name, exc)
    if any(b < a for a, b in runs):
        return 'runs must be [first date, last date] pairs'
    if not runs and not isinstance(show.get('tvmaze'), int):
        return 'needs runs or a tvmaze id to have air dates'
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
            if not show.get('runs') and not config.tvmaze:
                continue  # no dates without TVmaze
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


def made_up(row):
    """An entry for a TVmaze show that isn't in the catalog."""
    return {'key': 'm%d' % row['id'], 'title': row['name'],
            'year': int(row['premiered'][:4]) if row['premiered'] else None,
            'tvmaze': row['id'], 'tvdb': row['tvdb'],
            'studio': row['studio'], 'summary': row['summary'],
            'genres': ['Wrestling'] + [g for g in row['genres']
                                       if g != 'Wrestling'],
            'numbers': 'tvmaze'}


def from_maze(row):
    """The entry for a show on TVmaze: ours if it's listed."""
    for entry in shows().values():
        if entry.get('tvmaze') == row['id']:
            return entry
    return made_up(row)


def show(key):
    """May raise maze.Unavailable for a show that isn't listed."""
    found = MADE_UP_RE.match(key or '')
    if not found:
        return shows().get(key)
    row = maze.show(int(found.group(1)))
    return made_up(row) if row and maze.is_wrestling(row) else None


def details(entry):
    """What TVmaze knows of a show (see maze.show), or {}. Extra, so not
    worth failing over."""
    if not entry.get('tvmaze'):
        return {}
    try:
        return maze.show(entry['tvmaze']) or {}
    except maze.Unavailable:
        return {}


def still_on(entry):
    return any(not last for _, last in entry.get('runs') or [])


def _weekly(entry):
    off = {_date(d) for d in entry.get('off') or []}
    out = list(entry.get('extra') or [])
    for day, last in _runs(entry):
        while day <= last:
            if day not in off:
                out.append(day.isoformat())
            day += WEEK
    return sorted(set(out))


def _dated(entry, listed):
    """Air date -> TVmaze's episode, or None where it has none."""
    moved = entry.get('moved') or {}
    off = set(entry.get('off') or [])
    found = {}
    for ep in listed:
        # Without a number it's a special: a clip show, a talk show after.
        if ep['number'] is None or ep['date'] in off:
            continue
        found.setdefault(moved.get(ep['date'], ep['date']), ep)
    for day in entry.get('extra') or []:
        found.setdefault(day, None)
    return found


def _filled(row, ep):
    if ep:
        row.update({k: ep[k] for k in ('title', 'summary', 'image')
                    if ep[k]})
    return row


def _by_year(entry, listed):
    found = _dated(entry, listed)
    days = _weekly(entry) if entry.get('runs') else sorted(found)
    if not days:
        return []
    starts = sorted(entry.get('season_starts') or [])
    first_year = int(entry.get('first_season_year') or days[0][:4])
    twice = set(entry.get('twice') or [])
    out, counts = [], {}
    for day in days:
        year = int(day[:4])
        if starts:
            last = int(starts[-1][:4])
            season = len(starts) + year - last if year > last else \
                max(1, sum(day >= s for s in starts))
        else:
            year = max(year, first_year)
            season = year - first_year + 1
        for mark in ('', 'b') if day in twice else ('',):
            counts[season] = counts.get(season, 0) + 1
            out.append(_filled({
                'id': day.replace('-', '') + mark, 'date': day, 'year': year,
                'season': season, 'number': counts[season]},
                found.get(day)))
    return out


def _as_listed(listed):
    """TVmaze's own numbers, with its specials as season 0."""
    out, specials = [], 0
    for ep in listed:
        number, season = ep['number'], ep['season']
        if number is None:
            specials += 1
            season, number = 0, specials
        out.append(_filled({'id': 't%d' % ep['id'], 'date': ep['date'],
                            'year': int(ep['date'][:4]), 'season': season,
                            'number': number}, ep))
    return sorted(out, key=lambda r: (r['season'], r['number']))


def _table(key):
    """-> (rows, air date -> row). Worked out again only when TVmaze's list
    has been read again."""
    entry = show(key)
    if not entry:
        return [], {}
    listed = NOTHING
    if entry.get('tvmaze'):
        try:
            listed = maze.episodes(entry['tvmaze'])
        except maze.Unavailable:
            if not entry.get('runs'):
                raise
    today = datetime.date.today()
    with _lock:
        have = _state['rows'].get(key)
        if have and have[0] is listed and (
                have[3] == today or not still_on(entry)):
            return have[1], have[2]
    rows = _as_listed(listed) if entry.get('numbers') == 'tvmaze' else \
        _by_year(entry, listed)
    days, years = {}, {}
    for row in sorted(rows, key=lambda r: r['date']):
        # Its number when the calendar year is the season.
        years[row['year']] = years.get(row['year'], 0) + 1
        row['in_year'] = years[row['year']]
        days.setdefault(row['date'], row)
    with _lock:
        _state['rows'][key] = (listed, rows, days, today)
    return rows, days


def rows(key):
    """Every episode of a show, in order: {id, date, season, year, number}
    and, where TVmaze has them, title, summary and image.

    Raises maze.Unavailable when its dates are TVmaze's and TVmaze is down.
    """
    return _table(key)[0]


def slot(key, day):
    """The episode row a recap dated `day` belongs to, or None."""
    try:
        day = _date(day) if isinstance(day, str) else day
    except ValueError:
        return None
    days = _table(key)[1]
    for gap in range(NEAR + 1):
        for sign in (1, -1):
            row = days.get((day + datetime.timedelta(
                days=gap * sign)).isoformat())
            if row:
                return row
    return None
