"""TMDB: episode pictures, summaries, and old shows TVmaze doesn't have.

Asked two ways, and the answers are the same either way:

    TMDB_API_KEY set      TMDB itself, with your key.
    KAYFABE_METAMIRROR    metamirror, a server that keeps a copy of what it
                          has read from TMDB and serves it at
                          /api/v1/tmdb/3 in TMDB's own form. Off unless
                          switched on.

With neither, nothing here is used.

METAMIRROR_KEY is one key shared by every install. It only gives TMDB's
data and isn't a secret. It goes in a header, never in an address, and is
kept out of the log all the same, since somebody may put in their own.

Sources number the same episodes differently, but they agree on the day it
was on. So everything from here is joined to a show by air date
(catalog.py).
"""
import collections
import concurrent.futures
import functools
import logging
import re
import threading
import time

import requests

from . import cache_store, maze
from .cache_core import Cache, MISSING, NEGATIVE
from .config import config

log = logging.getLogger(__name__)

MIRROR_PATH = '/api/v1/tmdb/3'
IMAGES = 'https://image.tmdb.org/t/p/original'
PHOTOS = 'https://image.tmdb.org/t/p/w300'
PICTURES = 12  # of each kind
SELF_RE = re.compile(r'^(?:Self|Himself|Herself|Themselves)\b|\(?uncredited\)?',
                     re.I)
# Seasons asked for in one call, and calls at once. A season of Raw with
# everybody in it is half a megabyte.
AT_ONCE, CALLS = 5, 3
PAUSE, PAUSE_MAX = 30, 300

_cache = Cache(max_entries=3000, store=cache_store.shared(config),
               namespace='tmdb')
_lock = threading.Lock()
_local = threading.local()
_pause = {'until': 0.0, 'refused': 0.0}
_counts = {'calls': 0, 'cached': 0, 'failed': 0}
_warned = set()
# Show -> (its seasons, their episodes as one list). The same list comes
# back while nothing was read anew, which is how catalog.py knows.
_joined = collections.OrderedDict()


class Unavailable(Exception):
    """TMDB didn't answer and nothing is kept: not the same as 'no'."""


class Refused(Unavailable):
    """The key was turned down, which waiting a minute won't change. What
    was read before is still used, and the rest goes on without TMDB."""


def route():
    """'direct', 'metamirror' or None."""
    if not config.tmdb:
        return None
    if config.tmdb_key:
        return 'direct'
    if config.metamirror and config.metamirror_url and config.metamirror_key:
        return 'metamirror'
    return None


def enabled():
    return route() is not None


def refused():
    """The key was turned down in the last five minutes."""
    return time.time() < _pause['refused']


def busy_for():
    left = _pause['until'] - time.time()
    return int(left) + 1 if left > 0 else 0




def _warn(what, *args):
    if what not in _warned:
        _warned.add(what)
        log.warning(what, *args)


def _stop(resp=None):
    try:
        wait = float(resp.headers.get('Retry-After'))
    except (AttributeError, TypeError, ValueError):
        wait = PAUSE
    _pause['until'] = time.time() + max(1, min(wait, PAUSE_MAX))


def _get(path, params):
    """-> JSON, or None when TMDB has no such thing. Raises Unavailable."""
    if refused():
        raise Refused(path)
    if busy_for():
        raise Unavailable(path)
    params, headers = dict(params or {}), {'Accept': 'application/json'}
    if route() == 'direct':
        base = config.tmdb_base
        if config.tmdb_key.startswith('eyJ'):  # a v4 read access token
            headers['Authorization'] = 'Bearer ' + config.tmdb_key
        else:
            params['api_key'] = config.tmdb_key
    else:
        base = config.metamirror_url.rstrip('/') + MIRROR_PATH
        headers['X-Api-Key'] = config.metamirror_key
    session = getattr(_local, 'session', None)
    if session is None:
        session = _local.session = requests.Session()
        session.headers['User-Agent'] = config.user_agent
    with _lock:
        _counts['calls'] += 1
    try:
        ask = functools.partial(session.get, base + path, params=params,
                                headers=headers, timeout=config.timeout)
        try:
            resp = ask()
        except requests.Timeout:
            raise
        except requests.ConnectionError:
            # Mostly an idle connection the other end had closed. A new one
            # settles it, and only a second failure means TMDB is away.
            resp = ask()
        status = resp.status_code
        data = resp.json() if status in (200, 404) else None
    except (requests.RequestException, ValueError) as exc:
        # Not the error's text: it can hold the address, key and all.
        log.warning('TMDB %s: %s', path, type(exc).__name__)
        data, resp, status = None, None, 0
    if status == 200 and isinstance(data, dict):
        if (resp.headers.get('X-Metamirror-Cache') or '') in ('hit',
                                                              'archive'):
            with _lock:
                _counts['cached'] += 1
        return data
    if status == 404 and isinstance(data, dict) and 'status_code' in data:
        return None  # TMDB's own 'not found'
    with _lock:
        _counts['failed'] += 1
    if status in (401, 403):
        _warn('%s refused the key; going on with what is kept, and asking '
              'again every five minutes',
              'TMDB' if route() == 'direct' else 'metamirror')
        _pause['refused'] = time.time() + PAUSE_MAX
        raise Refused(path)
    _stop(resp)
    log.warning('TMDB %s answered %s; asking again in %d seconds', path,
                status or 'nothing', busy_for())
    raise Unavailable(path)


def _ask(key, ttl, read):
    """What is kept under a key, or read() and keep it. An old answer beats
    none: Plex drops what stops being sent."""
    found = _cache.get(key, ttl)
    if found is NEGATIVE:
        return None
    if found is not MISSING:
        return found
    try:
        value = read()
    except Unavailable:
        kept = _cache.get(('kept',) + key, config.card_ttl)
        if kept in (MISSING, NEGATIVE):
            if refused():
                return None
            raise
        return kept
    _put(key, value)
    return value


def _put(key, value):
    if value is None:
        _cache.put(key, NEGATIVE)
        return
    _cache.put(key, value)
    _cache.put(('kept',) + key, value)


def _image(path):
    return IMAGES + path if path else ''


def _photo(path):
    return PHOTOS + path if path else ''


def _rated(row):
    """TMDB's score, or None before anybody has voted."""
    score = row.get('vote_average')
    return round(float(score), 1) if row.get('vote_count') and score else None


def _roles(person):
    """The names somebody appears under, without TMDB's "Self"."""
    told = [person.get('character')] + [
        r.get('character') for r in person.get('roles') or []]
    out = []
    for text in told:
        for name in re.split(r'\s*/\s*', text or ''):
            name = SELF_RE.sub('', name).strip(' -()')
            if name and name not in out and name != person.get('name'):
                out.append(name)
    return out


def _people(rows):
    return [{'name': p['name'], 'as': _roles(p),
             'photo': _photo(p.get('profile_path'))}
            for p in rows or [] if p.get('name')]


def _crew(rows):
    return [{'name': p['name'], 'job': p['job'],
             'photo': _photo(p.get('profile_path'))}
            for p in rows or [] if p.get('name') and p.get('job')]


def _pictures(row):
    """Every poster, background and logo in English or without words,
    best liked first."""
    found = row.get('images') or {}
    return {kind: [_image(i['file_path']) for i in sorted(
        (i for i in found.get(kind) or [] if i.get('file_path')),
        key=lambda i: (-(i.get('vote_average') or 0),
                       -(i.get('vote_count') or 0)))][:PICTURES]
        for kind in ('posters', 'backdrops', 'logos')}


def _show(row):
    ids = row.get('external_ids') or {}

    def listed(part, field):
        return [x[field] for x in (row.get(part) or {}).get('results') or []
                if x.get(field)]
    return {
        'id': row['id'], 'name': row.get('name') or '',
        'first': row.get('first_air_date') or '',
        'last': row.get('last_air_date') or '',
        'summary': maze.plain(row.get('overview')),
        'studio': next((n['name'] for n in row.get('networks') or []
                        if n.get('name')), ''),
        'aliases': listed('alternative_titles', 'title'),
        # What tells a show about wrestling from the rest, when its name and
        # summary don't.
        'about': listed('keywords', 'name') + [
            c['name'] for c in row.get('production_companies') or []
            if c.get('name')],
        'tagline': (row.get('tagline') or '').strip(),
        'rating': _rated(row),
        'certificate': next(
            (r['rating'] for r in (row.get('content_ratings') or {}).get(
                'results') or []
             if r.get('iso_3166_1') == 'US' and r.get('rating')), ''),
        'original': row.get('original_name') or '',
        'pictures': _pictures(row),
        # Most episodes first.
        'people': _people(sorted(
            (row.get('aggregate_credits') or {}).get('cast') or [],
            key=lambda p: -(p.get('total_episode_count') or 0))),
        'country': next(iter(row.get('origin_country') or []), ''),
        'poster': _image(row.get('poster_path')),
        'background': _image(row.get('backdrop_path')),
        'episodes': row.get('number_of_episodes') or 0,
        'tvdb': ids.get('tvdb_id'), 'imdb': ids.get('imdb_id') or None,
        'seasons': [
            {'number': s['season_number'], 'date': s.get('air_date') or '',
             'count': s.get('episode_count') or 0,
             'name': s.get('name') or '',
             'summary': maze.plain(s.get('overview')),
             'poster': _image(s.get('poster_path'))}
            for s in row.get('seasons') or []
            if isinstance(s.get('season_number'), int)]}


def show(number):
    """A show as used here, or None."""
    if not enabled():
        return None
    number = int(number)

    def read():
        row = _get('/tv/%d' % number, {
            'append_to_response':
                'external_ids,keywords,alternative_titles,images,'
                'content_ratings,aggregate_credits',
            'include_image_language': 'en,null'})
        return _show(row) if row else None
    return _ask(('show3', number), config.episodes_ttl, read)


def is_wrestling(row):
    return bool(maze.WRESTLING_RE.search(' '.join(
        [row.get('name') or '', row.get('overview') or '',
         row.get('summary') or '', row.get('studio') or '']
        + list(row.get('about') or []))))


def search(title):
    """Ids of shows with a name like `title`, best first, that are or may
    be about wrestling. A result is short, so the best one and any with
    the very name are for the caller to ask `is_wrestling` about."""
    if not enabled():
        return []

    def read():
        found = _get('/search/tv', {'query': title}) or {}
        return [r['id'] for n, r in enumerate(found.get('results') or [])
                if not n or is_wrestling(r) or
                (r.get('name') or '').casefold() == title.casefold()][:5]
    return _ask(('search2', title.casefold()), config.show_ttl, read) or []


def find(kind, value):
    """The id of the show with another site's id ('imdb' or 'tvdb')."""
    if not enabled() or not value:
        return None

    def read():
        found = _get('/find/%s' % value,
                     {'external_source': '%s_id' % kind}) or {}
        rows = found.get('tv_results') or []
        return rows[0]['id'] if rows else None
    return _ask(('find', kind, str(value)), config.show_ttl, read)


def _season(data):
    return [{'season': e.get('season_number'), 'number': e['episode_number'],
             'date': e['air_date'], 'title': (e.get('name') or '').strip(),
             'summary': maze.plain(e.get('overview')),
             'image': _image(e.get('still_path')),
             'rating': _rated(e), 'minutes': e.get('runtime') or None,
             'people': _people(e.get('guest_stars')),
             'crew': _crew(e.get('crew'))}
            for e in data.get('episodes') or []
            if e.get('air_date') and e.get('episode_number') is not None]


def _ttl(season):
    """A season that ended a while ago is read again once a month, for the
    pictures and words people still add."""
    ended = season['date'] and season['date'] < time.strftime(
        '%Y-%m-%d', time.gmtime(time.time() - 400 * 86400))
    return 30 * 86400 if ended else config.episodes_ttl


def _read_seasons(number, seasons):
    parts = ['season/%d' % s['number'] for s in seasons]
    data = _get('/tv/%d' % number, {'append_to_response': ','.join(parts)})
    for season, part in zip(seasons, parts):
        if data is not None:
            _put(('season2', number, season['number']),
                 _season(data.get(part) or {}))


def episodes(number):
    """[{season, number, date, title, summary, image}] of every season, in
    TMDB's order, specials first. The same list while nothing is new."""
    found = show(number)
    if not found:
        return []
    number, seasons = int(number), found['seasons']
    want = [s for s in seasons if _cache.get(
        ('season2', number, s['number']), _ttl(s)) is MISSING]
    groups = [want[i:i + AT_ONCE] for i in range(0, len(want), AT_ONCE)]
    failed = None
    if groups:
        with concurrent.futures.ThreadPoolExecutor(CALLS) as pool:
            for job in [pool.submit(_read_seasons, number, g)
                        for g in groups]:
                try:
                    job.result()
                except Unavailable as exc:
                    failed = exc
    parts = []
    for season in seasons:
        key = ('season2', number, season['number'])
        part = _cache.get(key, _ttl(season))
        if part is MISSING:
            part = _cache.get(('kept',) + key, config.card_ttl)
        if part is MISSING and failed and not isinstance(failed, Refused):
            raise failed
        parts.append([] if part in (MISSING, NEGATIVE) else part)
    with _lock:
        have = _joined.get(number)
        if have and len(have[0]) == len(parts) and \
                all(a == b for a, b in zip(have[0], parts)):
            return have[1]
        rows = [e for part in parts for e in part]
        _joined[number] = (parts, rows)
        while len(_joined) > 200:
            _joined.popitem(last=False)
        return rows


def stats():
    return dict(_counts, route=route(), pausedFor=busy_for(),
                refused=refused())


def clear():
    _cache.clear()
    _joined.clear()
    _pause.update(until=0.0, refused=0.0)
    _warned.clear()
