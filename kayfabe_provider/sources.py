"""Where the match cards come from, and when they're fetched.

* Wrestling Recaps (wrestlingrecaps.com) is a WordPress site with its
  public API open. A search of post titles lists every recap of a show,
  100 at a time, and the recaps themselves come 20 to a request, so a
  season costs three or four requests rather than fifty.
* 411mania has most weeks of everything since 2020, and a good deal from
  before 1990. Its API answers nothing, but its sitemap lists every review
  with the date in the address. Reviews are read one by one, and only for
  weeks Wrestling Recaps doesn't have.

Seasons are read in the background. A Plex request waits for its season up
to KAYFABE_WAIT seconds, then answers with what there is; the reading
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
               store=cache_store.shared(config), namespace='kayfabe')

# After the name: the date, or "#31" or "XXXIII" and the date.
DATE_RE = re.compile(r'^[\s:\u2013-]*(?:(?:#\d+|[IVXL]+)\s+)?'
                     r'(\d{1,2})/(\d{1,2})/(\d{4})\b')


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
                out.setdefault(row['id'], []).append(slug)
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

# The sitemap lists posts newest first, 5,000 to a file. Its index says
# which files there are.
SITEMAP_RE = re.compile(
    r'<loc>\s*(https?://[^<\s]+/sitemap-posts-[^<\s]*wrestling-(\d+)\.xml)')
SLUG_RE = re.compile(r'/wrestling/([a-z0-9-]+)/?\s*</loc>')
SLUG_DATE_RE = re.compile(r'(?<![\d])(\d{1,2})-(\d{1,2})-(\d{4}|\d{2})(?!\d)')
# What was written about the show itself, best first.
KINDS = ('review', 'results', 'report', 'recap', 'coverage')
# ...and what has one of those words but isn't: previews, ratings, and
# what was filmed on other nights.
NOT_A_REVIEW_RE = re.compile(
    r'lineup|rating|viewership|preview|predict|notes|spoiler|reaction|'
    r'attendance|dark-match|live-event|live-results|house-show|supershow|'
    r'producers|backstage|taping|betting|talk-report')
REVIEWS_PER_NIGHT = 3


def dated_slug(slug):
    """"halls-wwe-raw-review-1-12-26" -> ('2026-01-12', 'halls-wwe-raw-
    review-#'), or None."""
    found = list(SLUG_DATE_RE.finditer(slug))
    if not found:
        return None
    month, day, year = (int(g) for g in found[-1].groups())
    if year < 100:
        year += 1900 if year >= 50 else 2000
    try:
        when = datetime.date(year, month, day).isoformat()
    except ValueError:
        return None
    return when, slug[:found[-1].start()] + '#' + slug[found[-1].end():]


def reviews():
    """[slug, ...] of every dated review 411mania has, or None if unknown.

    The first time reads the whole sitemap, some thirty files. After that
    it starts at the newest and stops at the first with nothing new in it.
    """
    key, kept = ('411-index',), ('411-index-kept',)
    found = _cache.get(key, config.reviews_ttl)
    if found not in (MISSING, NEGATIVE):
        return found
    with _cache.key_lock(key):
        found = _cache.get(key, config.reviews_ttl)
        if found not in (MISSING, NEGATIVE):
            return found
        old = _cache.get(kept, config.card_ttl)
        old = [] if old in (MISSING, NEGATIVE) else old
        have, new = set(old), []
        pages = web.get(config.reviews_411_base + '/sitemap_index.xml')
        if pages is None or pages.status_code != 200:
            return old or None
        for _, url in sorted((int(no), url) for url, no in
                             SITEMAP_RE.findall(pages.text)):
            resp = web.get(url)
            if resp is None or resp.status_code != 200:
                log.warning('411mania: cannot read %s', url)
                return old or None
            fresh = [s for s in SLUG_RE.findall(resp.text) if s not in have and
                     any(k in s for k in KINDS) and
                     not NOT_A_REVIEW_RE.search(s) and dated_slug(s)]
            have.update(fresh)
            new += fresh
            if old and not fresh:
                break
        out = new + old
        if not out:
            # A sitemap with no reviews in it has been moved or changed.
            log.warning('411mania: no reviews found in its sitemap')
            return None
        _cache.put(key, out)
        _cache.put(kept, out)
        log.info('411mania has %d dated reviews, %d of them new', len(out),
                 len(new))
        return out


_by_show = {}


def _reviews_of(show, listed):
    """episode id -> [slug], best first."""
    names = show['reviews411']
    rows = catalog.rows(show['key'])
    have = _by_show.get(show['key'])
    if have and have[0] is listed and have[1] is rows:
        return have[2]
    named = re.compile(r'(?:^|-)(?:%s)-(?:tv-|full-|ep(?:isode)?-\d+-)?'
                       r'(?:(?:%s)\b|#)' % ('|'.join(names), '|'.join(KINDS)))
    out = {}
    for slug in listed:
        when = dated_slug(slug)
        if when and named.search(when[1]):
            row = catalog.slot(show['key'], when[0])
            if row:
                out.setdefault(row['id'], []).append(slug)
    for slugs in out.values():
        slugs.sort(key=lambda s: next(n for n, k in enumerate(KINDS)
                                      if k in s))
        del slugs[REVIEWS_PER_NIGHT:]
    _by_show[show['key']] = (listed, rows, out)
    return out


def _fetch_review(slug):
    """-> the card, None when there isn't one, or False when the site
    failed."""
    key = ('411', slug)
    have = _cache.get(key, config.card_ttl)
    if have is NEGATIVE:
        return None
    if have is not MISSING:
        return have
    resp = web.get('%s/wrestling/%s/' % (config.reviews_411_base, slug))
    if resp is None:
        return False
    # A review that isn't there any more redirects somewhere else.
    if resp.status_code != 200 or slug not in (resp.url or ''):
        if resp.status_code in (200, 404, 410):
            _cache.put(key, NEGATIVE)
            return None
        return False
    card = cards.from_411(resp.text)
    if card is None:
        log.warning('411mania: no review text in %s', slug)
        _cache.put(key, NEGATIVE)
        return None
    card['source'] = '411mania'
    _cache.put(key, card)
    return card


# ------------------------------------------------------------------ seasons

def _best(found):
    """Of several cards for one night, the one with most on it."""
    found = [c for c in found if c not in (MISSING, NEGATIVE, None)]
    return max(found, key=lambda c: len(c['matches'])) if found else None


def _aired(row):
    """Long enough ago that what's written about it is finished: live
    coverage is put up while the show is still on."""
    return row['date'] <= (datetime.datetime.now(datetime.timezone.utc).date()
                           - datetime.timedelta(days=2)).isoformat()


def _read_season(key, season):
    """Fetch everything for one season. -> True when nothing failed."""
    show = catalog.show(key)
    rows = [r for r in catalog.rows(key)
            if r['season'] == season and _aired(r)]
    ok = True
    if config.recaps and show.get('recaps') and rows:
        slugs = _recap_slugs(show)
        ok = slugs is not None and _fetch_recaps(
            [s for r in rows for s in slugs.get(r['id'], [])])
    if config.reviews_411 and show.get('reviews411') and rows:
        listed = reviews()
        if listed is None:
            return False
        found = _reviews_of(show, listed)
        have = season_cards(key, season)
        # Newest first: the one somebody is waiting for.
        for row in reversed(rows):
            if (have.get(row['id']) or {}).get('matches'):
                continue
            for slug in found.get(row['id'], []):
                card = _fetch_review(slug)
                if card is False:
                    return False
                if card and card['matches']:
                    break
    return ok


def season_cards(key, season):
    """episode id -> card, from the cache only."""
    show = catalog.show(key)
    slugs, found = {}, {}
    if config.recaps:
        for prefix in show.get('recaps') or []:
            listed = _cache.get(('index', prefix), config.index_ttl)
            if listed in (MISSING, NEGATIVE):
                listed = _cache.get(('index-kept', prefix), config.card_ttl)
            if listed in (MISSING, NEGATIVE):
                continue
            for day, slug in listed:
                row = catalog.slot(key, day)
                if row and row['season'] == season:
                    slugs.setdefault(row['id'], []).append(('recap', slug))
    listed = _cache.get(('411-index-kept',), config.card_ttl)
    if config.reviews_411 and show.get('reviews411') and \
            listed not in (MISSING, NEGATIVE):
        for row, names in _reviews_of(show, listed).items():
            slugs.setdefault(row, []).extend(('411', n) for n in names)
    for row in catalog.rows(key):
        if row['season'] == season:
            card = _best(_cache.get(k, config.card_ttl)
                         for k in slugs.get(row['id'], []))
            if card:
                found[row['id']] = card
    return found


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
    """-> (episode id -> card, state).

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


def warm():
    """Read 411mania's list ahead of time, so the first season asked for
    doesn't wait for thirty pages of sitemap."""
    if config.reviews_411:
        threading.Thread(target=reviews, name='411-index',
                         daemon=True).start()
