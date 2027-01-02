"""TVmaze: which weeks a show was on, and what the wrestling sites lack.

The match cards come from people who write about wrestling (sources.py).
TVmaze fills in around them: the list of air dates, so a new episode turns
up by itself, a poster, and titles and summaries for shows nobody reviews
match by match, such as documentaries.

Its data is CC BY-SA and needs no key. https://www.tvmaze.com/api
"""
import html
import logging
import re

from . import cache_store, web
from .cache_core import Cache, MISSING, NEGATIVE
from .config import config

log = logging.getLogger(__name__)

_cache = Cache(max_entries=1000, store=cache_store.shared(config),
               namespace='tvmaze')

# What makes a show on TVmaze one of ours. The names first, since many
# have no genre; the words in a summary only count beside a promotion's or
# the word itself.
WRESTLING_RE = re.compile(
    r"\b(?:pro(?:fessional)? wrestling|wrestling(?! with\b)|wrestlers?|sports entertainment|wrestlemania|wwe|"
    r"wwf|wwwf|wcw|ecw|nwa|awa|aew|tna|roh|njpw|nxt|smackdown|uswa|uwf|wccw|"
    r"luchadore?s?|lucha (?:libre|underground)|ring of honor|cmll|mlw|"
    r"all elite|monday night raw)\b", re.I)


class Unavailable(Exception):
    """TVmaze didn't answer and nothing is kept: not the same as 'no'."""


def plain(text):
    """A summary without its markup."""
    text = re.sub(r'<[^>]+>', ' ', text or '')
    return re.sub(r'\s+', ' ', html.unescape(text)).strip()


def _ask(path, params, key, ttl):
    """-> the answer, or None when TVmaze has no such thing."""
    if not config.tvmaze:
        return None
    found = _cache.get(key, ttl)
    if found is NEGATIVE:
        return None
    if found is not MISSING:
        return found
    resp = web.get(config.tvmaze_base + path, params)
    if resp is not None and resp.status_code == 404:
        _cache.put(key, NEGATIVE)
        return None
    data = None
    if resp is not None and resp.status_code == 200:
        try:
            data = resp.json()
        except ValueError:
            log.warning('TVmaze sent something that is not JSON')
    if data is None:
        # An old answer beats none: Plex drops what stops being sent.
        kept = _cache.get(('kept',) + tuple(key), config.card_ttl)
        if kept in (MISSING, NEGATIVE):
            raise Unavailable(path)
        return kept
    return data


def _keep(key, value):
    _cache.put(key, value)
    _cache.put(('kept',) + tuple(key), value)
    return value


def _show(row):
    """What is used of a show."""
    channel = row.get('network') or row.get('webChannel') or {}
    image = row.get('image') or {}
    ids = row.get('externals') or {}
    return {'id': row['id'], 'name': row.get('name') or '',
            'premiered': row.get('premiered') or '',
            'ended': row.get('ended') or '',
            'status': row.get('status') or '',
            'studio': channel.get('name') or '',
            'genres': row.get('genres') or [], 'type': row.get('type') or '',
            'summary': plain(row.get('summary')),
            'poster': image.get('original') or '',
            'tvdb': ids.get('thetvdb'), 'imdb': ids.get('imdb'),
            'url': row.get('url') or ''}


def is_wrestling(show):
    return bool(WRESTLING_RE.search(' '.join(
        [show['name'], show['studio'], show['summary']])))


def show(number):
    key = ('show', int(number))
    row = _ask('/shows/%d' % int(number), None, key, config.show_ttl)
    return row if row is None or 'poster' in row else _keep(key, _show(row))


def search(title):
    """Wrestling shows with a name like `title`."""
    key = ('search', title.casefold())
    rows = _ask('/search/shows', {'q': title}, key, config.show_ttl)
    if rows is None or not rows or 'poster' in rows[0]:
        return rows or []
    found = [_show(r['show']) for r in rows if r.get('show')]
    return _keep(key, [s for s in found if is_wrestling(s)])


def lookup(kind, value):
    """The show with an id of another site's: 'imdb' or 'thetvdb'."""
    key = ('lookup', kind, str(value))
    row = _ask('/lookup/shows', {kind: value}, key, config.show_ttl)
    return row if row is None or 'poster' in row else _keep(key, _show(row))


def episodes(number):
    """[{id, season, number, date, title, summary, image}], in order."""
    key = ('episodes', int(number))
    rows = _ask('/shows/%d/episodes' % int(number), {'specials': 1}, key,
                config.episodes_ttl)
    if not rows or 'date' in rows[0]:
        return rows or []
    return _keep(key, [
        {'id': r['id'], 'season': r.get('season'), 'number': r.get('number'),
         'date': r['airdate'], 'title': (r.get('name') or '').strip(),
         'summary': plain(r.get('summary')),
         'image': (r.get('image') or {}).get('original') or ''}
        for r in rows if r.get('airdate')])


def stats():
    return _cache.stats()


def clear():
    _cache.clear()
