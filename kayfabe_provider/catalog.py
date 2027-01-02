"""The shows this provider knows, and which week was which episode.

The catalog (shows.json) names the shows, what each wrestling site calls
them, and where their air dates come from: either `runs` of weekly dates
(no last date: still on), less the weeks a show was `off`, or the show's
list on TVmaze, which is how a new episode of a running show turns up by
itself.

Either way this is what numbers them. A season is a calendar year and
episodes count up from its first week, which is how TheTVDB numbers weekly
wrestling, so files named for TheTVDB line up. What doesn't fit that:

* `first_season_year`: a first season that starts late in a year and
  belongs with the next one (World Class starts on 26 December 1981).
* `season_starts`: seasons that weren't years. NXT had six before 2013.
  The years after the last one each get a season.
* `moved`, `extra`, `off`, `twice`: dates to put on another day, to add, to
  leave out, and nights with two episodes.

Any other wrestling show on TVmaze gets an entry made up on the spot, with
TVmaze's own numbers and m<its id> for a key. One that only TMDB has, or
that TVmaze has few episodes of, gets TMDB's numbers and d<its id>.

TMDB also fills in the rest: pictures, summaries, and weeks TVmaze missed.
It is joined on the air date, since no two sites number alike.
"""
import bisect
import datetime
import json
import logging
import os
import re
import threading

from . import maze, tmdb
from .config import config

log = logging.getLogger(__name__)

BUILT_IN = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                        'shows.json')
KEY_RE = re.compile(r'^(?![md]\d+$)[a-z0-9]+$')
MADE_UP_RE = re.compile(r'^([md])(\d+)$')
WEEK = datetime.timedelta(days=7)
# A recap can be dated a day or two either side of the broadcast: a show
# that aired on different days in different cities, or a typing slip.
NEAR = 3
NOTHING = []
# A week TVmaze missed is taken from TMDB when it is this many days from any
# it has, between the show's first and now, and on the same weekday as the
# ones around it. Without the weekday a one-off special gets in and every
# number after it is wrong.
GAP = 4
# TVmaze's list is used when it is at least this much of TMDB's.
ENOUGH = .9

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
    try:
        for listed in (show.get('pages') or {}).values():
            for name, first, last in listed:
                name.format(first + last)
    except (AttributeError, TypeError, ValueError, LookupError):
        return 'pages must be {"history": [["raw-{}", 1993, 2001]]}'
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


COUNTRIES = {'US': 'United States of America', 'GB': 'United Kingdom',
             'CA': 'Canada', 'JP': 'Japan', 'MX': 'Mexico',
             'AU': 'Australia', 'DE': 'Germany', 'FR': 'France',
             'AR': 'Argentina', 'PR': 'Puerto Rico', 'IN': 'India'}


def from_tmdb(row):
    """The entry for a show on TMDB: ours if it's listed."""
    for entry in shows().values():
        if entry.get('tmdb') == row['id'] or (
                row['tvdb'] and entry.get('tvdb') == row['tvdb']):
            return entry
    return {'key': 'd%d' % row['id'], 'title': row['name'],
            'year': int(row['first'][:4]) if row['first'] else None,
            'span': (row['first'], row['last'] or row['first']),
            'tmdb': row['id'], 'tvdb': row['tvdb'],
            'studio': row['studio'], 'summary': row['summary'],
            'country': COUNTRIES.get(row['country']),
            'aliases': row.get('aliases') or [],
            'genres': ['Wrestling'], 'numbers': 'tmdb'}


def tmdb_id(entry):
    """TMDB's id for an entry, looked up by its other ids, or None."""
    if entry.get('tmdb') or not tmdb.enabled():
        return entry.get('tmdb')
    more = details(entry)
    return tmdb.find('imdb', more.get('imdb')) or \
        tmdb.find('tvdb', entry.get('tvdb') or more.get('tvdb'))


def best(entry):
    """The same show with TMDB's list, where TVmaze's is a fragment."""
    if entry.get('numbers') != 'tvmaze':
        return entry
    found = tmdb_id(entry)
    row = tmdb.show(found) if found else None
    if row and len(maze.episodes(entry['tvmaze'])) < ENOUGH * row['episodes']:
        return from_tmdb(row)
    return entry


def show(key):
    """May raise Unavailable (maze's or tmdb's) for a show that isn't
    listed."""
    found = MADE_UP_RE.match(key or '')
    if not found:
        return shows().get(key)
    if found.group(1) == 'd':
        row = tmdb.show(int(found.group(2)))
        if not row and tmdb.refused():
            # Not 'no such show': Plex keeps what it has of it.
            raise tmdb.Unavailable(key)
        # Only wrestling, by its number too: this isn't a way to read the
        # rest of TMDB.
        return from_tmdb(row) if row and tmdb.is_wrestling(row) else None
    row = maze.show(int(found.group(2)))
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


def more_details(entry):
    """What TMDB knows of a show (see tmdb.show), or {}."""
    try:
        found = tmdb_id(entry)
        return (tmdb.show(found) if found else None) or {}
    except (maze.Unavailable, tmdb.Unavailable):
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


def _ordinal(day):
    return _date(day).toordinal()


def _missed(listed, more):
    """TMDB's episodes of weeks TVmaze doesn't list, in TVmaze's form."""
    have = sorted({_ordinal(e['date']) for e in listed
                   if e['number'] is not None})
    out, today = [], datetime.date.today().isoformat()
    if not have:
        return out
    last = have[-1]
    for ep in sorted(more, key=lambda e: e['date']):
        if not ep['season'] or ep['date'] > today:
            continue
        day = _ordinal(ep['date'])
        at = bisect.bisect_left(have, day)
        if at == 0 or day - have[at - 1] < GAP or (
                at < len(have) and have[at] - day < GAP):
            continue
        if day % 7 not in {d % 7 for d in have[max(0, at - 2):at + 2]}:
            continue
        # TMDB has both of Ring of Honor's shows as one. What comes over a
        # year after a show's end is another show's.
        if at == len(have):
            if day - last > 366:
                continue
            last = day
        out.append(dict(ep, id=None))
    return out


def _fill_in(rows, more):
    """TMDB's words and pictures on the rows that lack them, by date: the
    same day, else the nearest within a few."""
    by_day = {}
    for ep in more:
        by_day.setdefault(ep['date'], []).append(ep)
    left = []
    for row in rows:
        # Two episodes in one night are taken in order.
        found = by_day.get(row['date'])
        if found:
            _take(row, found.pop(0))
        else:
            left.append(row)
    for row in left:
        day = _date(row['date'])
        for gap in range(1, NEAR + 1):
            found = next((f for f in (by_day.get((
                day + datetime.timedelta(days=gap * sign)).isoformat())
                for sign in (1, -1)) if f), None)
            if found:
                _take(row, found.pop(0))
                break


def said(row, name, sources):
    """An episode's title, summary or image from the first of some sources
    that has one."""
    for source in sources:
        value = (row.get(source) or {}).get(name)
        if value:
            return value
    return ''


def _take(row, ep):
    row['tmdb_season'], row['tmdb'] = ep['season'], ep
    for name in ('title', 'summary', 'image'):
        if ep[name] and not row.get(name):
            row[name] = ep[name]


def _filled(row, ep):
    if ep:
        # An episode TMDB filled a gap with has no id of TVmaze's.
        if ep.get('id'):
            row['tvmaze'] = ep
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


def _as_tmdb(more):
    """TMDB's own numbers."""
    return sorted([_filled({
        'id': 'd%dx%d' % (ep['season'], ep['number']), 'date': ep['date'],
        'year': int(ep['date'][:4]), 'season': ep['season'],
        'number': ep['number'], 'tmdb_season': ep['season'], 'tmdb': ep},
        ep)
        for ep in more], key=lambda r: (r['season'], r['number']))


def _table(key):
    """-> (rows, air date -> row). Worked out again only when a list has
    been read again."""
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
    found = tmdb_id(entry)
    more = tmdb.episodes(found) if found else NOTHING
    today = datetime.date.today()
    with _lock:
        have = _state['rows'].get(key)
        if have and have[0] is listed and have[4] is more and \
                have[3] == today:
            return have[1], have[2]
    if entry.get('numbers') == 'tmdb':
        rows = _as_tmdb(more)
    elif entry.get('numbers') == 'tvmaze':
        rows = _as_listed(listed)
    else:
        rows = _by_year(entry, listed if entry.get('runs') else
                        listed + _missed(listed, more))
    if more and entry.get('numbers') != 'tmdb':
        _fill_in(rows, more)
    days, years = {}, {}
    for row in sorted(rows, key=lambda r: r['date']):
        # Its number when the calendar year is the season.
        years[row['year']] = years.get(row['year'], 0) + 1
        row['in_year'] = years[row['year']]
        days.setdefault(row['date'], row)
    with _lock:
        _state['rows'][key] = (listed, rows, days, today, more)
    return rows, days


def rows(key):
    """Every episode of a show, in order: {id, date, season, year, number}
    and, where TVmaze or TMDB has them, title, summary and image.

    Raises Unavailable (maze's or tmdb's) when a site it needs is down.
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
