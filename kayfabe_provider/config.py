"""Configuration for the wrestling custom metadata provider.

Everything is read from environment variables: the Plex metadata provider
API has no Plex-side preferences UI, so there is nowhere else to put
settings.

Differences from the TheTVDB and TVmaze providers worth knowing:

* What happened on each episode comes from wrestling sites, read slowly
  and kept for a long time. Numbers come from the catalog that ships with
  it (shows.json). TVmaze fills in what those don't have: air dates of
  running shows, posters, and shows nobody reviews match by match.
* Nothing needs a key. TMDB adds episode pictures and old shows, with a
  key of your own or through metamirror (tmdb.py).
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
    # Each can be switched off. With TVmaze off there are only the shows
    # whose dates are in the catalog, and no pictures.
    recaps = _bool('KAYFABE_RECAPS', True)
    recaps_base = _str('KAYFABE_RECAPS_BASE', 'https://wrestlingrecaps.com')
    history = _bool('KAYFABE_HISTORYOFWWE', True)
    history_base = _str('KAYFABE_HISTORYOFWWE_BASE',
                        'https://thehistoryofwwe.com')
    crazymax = _bool('KAYFABE_CRAZYMAX', True)
    crazymax_base = _str('KAYFABE_CRAZYMAX_BASE',
                         'https://crazymax.org/newsite/results')
    reviews_411 = _bool('KAYFABE_411', True)
    reviews_411_base = _str('KAYFABE_411_BASE', 'https://411mania.com')
    tvmaze = _bool('KAYFABE_TVMAZE', True)
    tvmaze_base = _str('KAYFABE_TVMAZE_BASE', 'https://api.tvmaze.com')
    # TMDB: with your own key, or through metamirror, which is off until
    # TMDB has agreed to it (tmdb.py).
    tmdb = _bool('KAYFABE_TMDB', True)
    tmdb_key = _str('TMDB_API_KEY', '').strip()
    tmdb_base = _str('TMDB_BASE', 'https://api.themoviedb.org/3')
    metamirror = _bool('KAYFABE_METAMIRROR', False)
    metamirror_url = _str('METAMIRROR_URL',
                          'https://mmapi.sickbot.org').strip()
    metamirror_key = _str('METAMIRROR_KEY',
                          'mm_bV84Es89e6pTK7_Rz92LqjlNmnzsEl2u').strip()
    user_agent = _str('KAYFABE_USER_AGENT',
                      'kayfabe-provider (+https://github.com/o51r15/'
                      'Kayfabe-Provider)')
    # Seconds between requests to the same site. These are small sites run
    # by a few people; two seconds is the floor, whatever is set.
    request_delay = _int('KAYFABE_REQUEST_DELAY', 3, least=2)
    timeout = _int('KAYFABE_TIMEOUT', 30, least=1)
    retries = _int('KAYFABE_RETRIES', 2, least=1)
    # How long one Plex request waits for a season to be read. Plex gives
    # up after about 90 seconds. What isn't ready goes out with number and
    # date only, reading carries on in the background, and the next
    # Refresh Metadata has the rest.
    wait = _int('KAYFABE_WAIT', 60)

    # --- caching ---
    # What was on a show in 1993 doesn't change, so it is kept half a year.
    card_ttl = _int('KAYFABE_CACHE_TTL', 180 * 86400, least=3600)
    # The list of recaps a site has, which does grow.
    index_ttl = _int('KAYFABE_INDEX_TTL', 7 * 86400, least=3600)
    # The newest page of 411mania's list: last night's review.
    reviews_ttl = _int('KAYFABE_REVIEWS_TTL', 43200, least=3600)
    # TVmaze: shows and searches, and episode lists.
    show_ttl = _int('KAYFABE_SHOW_TTL', 7 * 86400, least=3600)
    episodes_ttl = _int('KAYFABE_EPISODES_TTL', 43200, least=3600)
    cache_max_entries = _int('KAYFABE_CACHE_MAX_ENTRIES', 5000, least=100)
    cache_file = _str('KAYFABE_CACHE_FILE', '').strip()
    cache_file_max_mb = _int('KAYFABE_CACHE_FILE_MAX_MB', 100, least=1)

    # --- provider identity ---
    identifier = _str('KAYFABE_IDENTIFIER',
                      'tv.plex.agents.custom.kayfabe')
    title = _str('KAYFABE_TITLE', 'Wrestling')
    version = _str('KAYFABE_VERSION', '0.1.0')

    # --- the catalog ---
    # Your own shows.json, read after the built-in one. A show with the
    # same key replaces it.
    shows_file = _str('KAYFABE_SHOWS_FILE', '').strip()

    # --- matching ---
    max_results = _int('KAYFABE_MAX_RESULTS', 20, least=1)
    max_page_size = _int('KAYFABE_MAX_PAGE_SIZE', 500, least=1)
    match_by_id_hint = _bool('KAYFABE_MATCH_BY_ID_HINT', True)
    match_by_filename = _bool('KAYFABE_MATCH_BY_FILENAME', True)

    # --- metadata shaping ---
    # Off: "A vs. B". On: "A defeated B" where the source says who won.
    spoilers = _bool('KAYFABE_SPOILERS', False)
    # Episode titles: "date" (January 2, 1993) or "match" (the last match
    # on the card, usually the main event).
    episode_titles = _str('KAYFABE_EPISODE_TITLES', 'date').strip().lower()
    include_cast = _bool('KAYFABE_INCLUDE_CAST', True)
    max_cast = _int('KAYFABE_MAX_CAST', 40)
    # Posters, backgrounds and episode stills.
    images = _bool('KAYFABE_IMAGES', True)
    # Photos of people from Wikimedia Commons, where TMDB has none.
    commons = _bool('KAYFABE_COMMONS', True)
    # TMDB's scores, on shows and episodes.
    ratings = _bool('KAYFABE_RATINGS', True)
    guid_tvdb = _bool('KAYFABE_GUID_TVDB', True)

    # --- service ---
    log_level = _str('KAYFABE_LOG_LEVEL', 'INFO')


config = Config()
