"""Where the match cards come from, and when they're fetched.

* Wrestling Recaps (wrestlingrecaps.com) is a WordPress site with its
  public API open. A search of post titles lists every recap of a show,
  100 at a time, and the recaps themselves come 20 to a request, so a
  season costs three or four requests rather than fifty.
* 411mania's API answers nothing, so its Mid-South Wrestling reviews are
  read page by page. Their addresses follow the air date.

Seasons are read in the background. A Plex request waits for its season up
to WRESTLING_WAIT seconds, then answers with what there is; the reading
carries on and the next refresh gets the rest.

What is kept is the card (see cards.py), never the page.
"""
import collections
import datetime
import html
import logging
import re
import threading

from . import cache_store, cards, catalog, web
from .cache_core import Cache, MISSING, NEGATIVE
from .config import config

log = logging.getLogger(__name__)

BATCH = 20
PAGE = 100
MAX_PAGES = 30

_cache = Cache(max_entries=config.cache_max_entries,
               store=cache_store.shared(config), namespace='wrestling')

DATE_RE = re.compile(r'^[\s:\u2013-]*(\d{1,2})/(\d{1,2})/(\d{4})\b')


def cache_stats():
    stats = _cache.stats()
    store = _cache.store
    stats['file'] = store.stats() if store is not None else {'enabled': False}
    return stats


# --------------------------------------------------------- Wrestling Recaps

def _api(params):
    """-> (rows, page count), or (None, 0) when there was no answer."""
    resp = web.get(config.recaps_base + '/wp-json/wp/v2/posts', params)
    if resp is None or resp.status_code != 200:
        if resp is not None:
            log.warning('Wrestling Recaps answered %s', resp.status_code)
        return None, 0
    try:
        rows = resp.json()
        pages = int(resp.headers.get('X-WP-TotalPages') or 1)
    except ValueError:
        log.warning('Wrestling Recaps sent something that is not JSON')
        return None, 0
    return (rows, pages) if isinstance(rows, list) else (None, 0)


def dated_title(title, prefix):
    """"SMW TV 5/13/1995" -> '1995-05-13' for the prefix "SMW TV"."""
    title = html.unescape(title or '').strip()
    if not title.lower().startswith(prefix.lower()):
        return None
    found = DATE_RE.match(title[len(prefix):])
    if not found:
        return None
    month, day, year = (int(g) for g in found.groups())
    try:
        return datetime.date(year, month, day).isoformat()
    except ValueError:
        return None


def index(prefix):
    """[[date, slug], ...] of a show's recaps, or None if unknown.

    A failed read falls back on the last list there was: Plex drops a
    summary the provider stops sending, so a site being down for a day
    mustn't look like it has no recaps.
    """
    key, kept = ('index', prefix), ('index-kept', prefix)
    found = _cache.get(key, config.index_ttl)
    if found not in (MISSING, NEGATIVE):
        return found
    out, page, pages = [], 1, 1
    while page <= min(pages, MAX_PAGES):
        rows, pages = _api({'search': prefix, 'search_columns': 'post_title',
                            'per_page': PAGE, 'page': page,
                            '_fields': 'slug,title'})
        if rows is None:
            old = _cache.get(kept, config.card_ttl)
            return None if old in (MISSING, NEGATIVE) else old
        for row in rows:
            day = dated_title((row.get('title') or {}).get('rendered'),
                              prefix)
            if day and row.get('slug'):
                out.append([day, row['slug']])
        page += 1
    out.sort()
    _cache.put(key, out)
    _cache.put(kept, out)
    log.info('Wrestling Recaps has %d dated recaps of %r', len(out), prefix)
    return out


def _recap_slugs(show):
    """episode date -> [slug] over all of a show's titles, or None when a
    list couldn't be read at all."""
    out = {}
    for prefix in show.get('recaps') or []:
        found = index(prefix)
        if found is None:
            return None
        for day, slug in found:
            row = catalog.slot(show['key'], day)
            if row:
                out.setdefault(row['date'], []).append(slug)
    return out


def _fetch_recaps(slugs):
    """Read recaps that aren't cached yet. -> False when the site failed."""
    todo = [s for s in slugs
            if _cache.get(('recap', s), config.card_ttl) is MISSING]
    for start in range(0, len(todo), BATCH):
        batch = todo[start:start + BATCH]
        rows, _ = _api({'slug': ','.join(batch), 'per_page': PAGE,
                        '_fields': 'slug,content'})
        if rows is None:
            return False
        got = set()
        for row in rows:
            slug = row.get('slug')
            card = cards.from_recap((row.get('content') or {})
                                    .get('rendered'))
            card['source'] = 'Wrestling Recaps'
            _cache.put(('recap', slug), card)
            got.add(slug)
        for slug in set(batch) - got:
            _cache.put(('recap', slug), NEGATIVE)
    return True


# ----------------------------------------------------------------- 411mania

def review_url(show, day):
    span = show.get('reviews411')
    if not span or not span['from'] <= day <= span['to']:
        return None
    year, month, date = day.split('-')
    return '%s/wrestling/%s-%d-%d-%s-review/' % (
        config.reviews_411_base, span['slug'], int(month), int(date), year)


def _fetch_review(show, day):
    """-> False when the site failed; a missing review is remembered."""
    url = review_url(show, day)
    key = ('411', show['key'], day)
    if not url or _cache.get(key, config.card_ttl) is not MISSING:
        return True
    resp = web.get(url)
    if resp is None:
        return False
    # A review that isn't there redirects somewhere else.
    if resp.status_code != 200 or \
            show['reviews411']['slug'] not in (resp.url or ''):
        if resp.status_code in (200, 404, 410):
            _cache.put(key, NEGATIVE)
            return True
        return False
    card = cards.from_411(resp.text)
    if card is None:
        log.warning('411mania: no review text at %s', url)
        _cache.put(key, NEGATIVE)
        return True
    card['source'] = '411mania'
    _cache.put(key, card)
    return True


# ------------------------------------------------------------------ seasons

def _best(found):
    """Of several cards for one night, the one with most on it."""
    found = [c for c in found if c not in (MISSING, NEGATIVE, None)]
    return max(found, key=lambda c: len(c['matches'])) if found else None


def _read_season(key, season):
    """Fetch everything for one season. -> True when nothing failed."""
    show = catalog.show(key)
    days = [r['date'] for r in catalog.rows(key) if r['season'] == season]
    ok = True
    if config.recaps and show.get('recaps'):
        slugs = _recap_slugs(show)
        if slugs is None:
            ok = False
        else:
            ok = _fetch_recaps([s for d in days for s in slugs.get(d, [])])
    if config.reviews_411 and show.get('reviews411'):
        for day in days:
            if not _fetch_review(show, day):
                ok = False
                break
    return ok


def season_cards(key, season):
    """episode date -> card, from the cache only."""
    show = catalog.show(key)
    slugs = {}
    if config.recaps:
        for prefix in show.get('recaps') or []:
            found = _cache.get(('index', prefix), config.index_ttl)
            if found in (MISSING, NEGATIVE):
                found = _cache.get(('index-kept', prefix), config.card_ttl)
            for day, slug in found if found not in (MISSING, NEGATIVE) \
                    else []:
                row = catalog.slot(key, day)
                if row and row['season'] == season:
                    slugs.setdefault(row['date'], []).append(slug)
    out = {}
    for row in catalog.rows(key):
        if row['season'] != season:
            continue
        day = row['date']
        found = [_cache.get(('recap', s), config.card_ttl)
                 for s in slugs.get(day, [])]
        if config.reviews_411 and review_url(show, day):
            found.append(_cache.get(('411', key, day), config.card_ttl))
        card = _best(found)
        if card:
            out[day] = card
    return out


class Reader(object):
    """A queue of seasons, each queued once, and a few threads to read them.

    More than one thread so a slow show doesn't hold up the rest: a season
    of Mid-South reviews is fifty pages. It isn't more load on a site,
    since web.get lets one request at a time through to each.
    """

    THREADS = 3

    def __init__(self):
        self._lock = threading.Lock()
        self._queue = collections.deque()
        self._jobs = {}
        self._running = 0

    def ask(self, key, season):
        """-> the job for a season: {'done': Event, 'ok': bool}."""
        with self._lock:
            job = self._jobs.get((key, season))
            if job is None:
                job = {'done': threading.Event(), 'ok': None}
                self._jobs[(key, season)] = job
                self._queue.append((key, season))
                if self._running < self.THREADS:
                    self._running += 1
                    threading.Thread(target=self._run, name='recap-reader',
                                     daemon=True).start()
            return job

    def waiting(self):
        with self._lock:
            return len(self._jobs)

    def _run(self):
        while True:
            with self._lock:
                if not self._queue:
                    self._running -= 1
                    return
                key, season = self._queue.popleft()
                job = self._jobs[(key, season)]
            try:
                job['ok'] = _read_season(key, season)
            except Exception:
                log.exception('reading %s season %s failed', key, season)
                job['ok'] = False
            with self._lock:
                self._jobs.pop((key, season), None)
            job['done'].set()


reader = Reader()


def read(key, season, wait=None):
    """-> (episode date -> card, state).

    state is 'ok', 'reading' (not finished within the wait; carrying on in
    the background) or 'failed' (a site didn't answer).
    """
    job = reader.ask(key, season)
    done = job['done'].wait(config.wait if wait is None else wait)
    state = 'ok' if done and job['ok'] else 'failed' if done else 'reading'
    if state != 'ok':
        log.info('%s season %s: %s', key, season,
                 'still being read; the next refresh has the rest'
                 if state == 'reading' else 'a site did not answer')
    return season_cards(key, season), state
