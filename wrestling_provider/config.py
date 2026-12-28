"""Configuration for the wrestling custom metadata provider.

Everything is read from environment variables: the Plex metadata provider
API has no Plex-side preferences UI, so there is nowhere else to put
settings.

Differences from the TheTVDB and TVmaze providers worth knowing:

* There is no API behind this one. Episode numbers and air dates come from
  a small catalog that ships with it (shows.json), and what happened on
  each episode comes from two recap sites, read slowly and kept for a long
  time.
* Nothing needs a key.
* The recaps are other people's writing. Only facts are taken from them
  (who wrestled whom, where), and the text itself is never kept or sent.
"""
import os
import sys


def truthy(value):
    """One definition of true, for env flags and query parameters alike."""
    return str(value).strip().lower() in ('1', 'true', 'yes', 'on')


def _bool(name, default=False):
    raw = os.environ.get(name)
    if raw is None:
        return default
    return truthy(raw)


def _str(name, default=''):
    val = os.environ.get(name)
    return default if val is None else val


def _int(name, default, least=0):
    """An int setting that falls back instead of killing the process."""
    raw = os.environ.get(name)
    if raw is None or raw.strip() == '':
        return default
    try:
        return max(least, int(raw.strip()))
    except ValueError:
        sys.stderr.write(
            '%s=%r is not a number; using %d\n' % (name, raw, default))
        return default


class Config(object):
    # --- sources ---
    # Each can be switched off. With both off, episodes still get their
    # number and air date from the catalog.
    recaps = _bool('WRESTLING_RECAPS', True)
    recaps_base = _str('WRESTLING_RECAPS_BASE', 'https://wrestlingrecaps.com')
    reviews_411 = _bool('WRESTLING_411', True)
    reviews_411_base = _str('WRESTLING_411_BASE', 'https://411mania.com')
    user_agent = _str('WRESTLING_USER_AGENT',
                      'wrestling-provider (+https://github.com/o51r15/'
                      'Wrestling-Provider)')
    # Seconds between requests to the same site. These are small sites run
    # by a few people; two seconds is the floor, whatever is set.
    request_delay = _int('WRESTLING_REQUEST_DELAY', 3, least=2)
    timeout = _int('WRESTLING_TIMEOUT', 30, least=1)
    retries = _int('WRESTLING_RETRIES', 2, least=1)
    # How long one Plex request waits for a season to be read. Plex gives
    # up after about 90 seconds. What isn't ready goes out with number and
    # date only, reading carries on in the background, and the next
    # Refresh Metadata has the rest.
    wait = _int('WRESTLING_WAIT', 60)

    # --- caching ---
    # What was on a show in 1993 doesn't change, so it is kept half a year.
    card_ttl = _int('WRESTLING_CACHE_TTL', 180 * 86400, least=3600)
    # The list of recaps a site has, which does grow.
    index_ttl = _int('WRESTLING_INDEX_TTL', 7 * 86400, least=3600)
    cache_max_entries = _int('WRESTLING_CACHE_MAX_ENTRIES', 5000, least=100)
    cache_file = _str('WRESTLING_CACHE_FILE', '').strip()
    cache_file_max_mb = _int('WRESTLING_CACHE_FILE_MAX_MB', 100, least=1)

    # --- provider identity ---
    identifier = _str('WRESTLING_IDENTIFIER',
                      'tv.plex.agents.custom.wrestling')
    title = _str('WRESTLING_TITLE', 'Wrestling')
    version = _str('WRESTLING_VERSION', '0.1.0')

    # --- the catalog ---
    # Your own shows.json, read after the built-in one. A show with the
    # same key replaces it.
    shows_file = _str('WRESTLING_SHOWS_FILE', '').strip()

    # --- matching ---
    max_results = _int('WRESTLING_MAX_RESULTS', 20, least=1)
    max_page_size = _int('WRESTLING_MAX_PAGE_SIZE', 500, least=1)
    match_by_id_hint = _bool('WRESTLING_MATCH_BY_ID_HINT', True)
    match_by_filename = _bool('WRESTLING_MATCH_BY_FILENAME', True)

    # --- metadata shaping ---
    # Off: "A vs. B". On: "A defeated B" where the source says who won.
    spoilers = _bool('WRESTLING_SPOILERS', False)
    # Episode titles: "date" (January 2, 1993) or "match" (the last match
    # on the card, usually the main event).
    episode_titles = _str('WRESTLING_EPISODE_TITLES', 'date').strip().lower()
    include_cast = _bool('WRESTLING_INCLUDE_CAST', True)
    max_cast = _int('WRESTLING_MAX_CAST', 40)
    guid_tvdb = _bool('WRESTLING_GUID_TVDB', True)

    # --- service ---
    log_level = _str('WRESTLING_LOG_LEVEL', 'INFO')


config = Config()
