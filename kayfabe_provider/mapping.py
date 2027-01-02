"""Reading what Plex sends.

Carried over from the TheTVDB and TVmaze providers, because these are about
Plex rather than the source:

* **Hint keys are not consistent.** The same field arrives as `title` or
  `name`, `filename` or `file`. Reading one spelling makes lookups answer
  an empty container and Plex quietly reverts to its built-in agent.
* **Values are not reliably strings**, so text_of never raises.
"""
import re

TITLE_KEYS = ('title', 'name', 'showTitle', 'parentTitle')
SHOW_TITLE_KEYS = ('parentTitle', 'grandparentTitle', 'showTitle')
FILE_KEYS = ('filename', 'file', 'path', 'originalFilename')
YEAR_KEYS = ('year', 'releaseYear', 'originallyAvailableAt')
GUID_KEYS = ('guid', 'guids', 'Guid')

TVDB_HINT_RE = re.compile(r'\{?\s*tvdb[-_: ]+(\d+)\s*\}?', re.I)
IMDB_HINT_RE = re.compile(r'\bimdb[-_:/ ]+(tt\d+)|^(tt\d+)$', re.I)
TVMAZE_HINT_RE = re.compile(r'\{?\s*tvmaze[-_: ]+(\d+)\s*\}?', re.I)
TVMAZE_GUID_RE = re.compile(
    r'^(?:tvmaze://|tv\.plex\.agents\.custom\.tvmaze://show/show-)(\d+)', re.I)
TMDB_HINT_RE = re.compile(r'\{?\s*tmdb[-_: ]+(\d+)\s*\}?', re.I)
TMDB_GUID_RE = re.compile(r'(?:themoviedb|tmdb)(?:_tv)?://(?:tv/)?(\d+)', re.I)
ANY_HINT_RE = re.compile(r'\{(?:tvdb|tmdb|imdb|tvmaze)[^{}]*\}', re.I)
# TheTVDB ids in the guids other agents leave, TheTVDB-Provider's included.
TVDB_GUID_RE = re.compile(
    r'^(?:(?:tvdb|com\.plexapp\.agents\.thetvdb)://(\d+)'
    r'|tv\.plex\.agents\.custom\.tvdb://(?:show|season)/'
    r'(?:show|season)-(\d+))', re.I)

YEAR_RE = re.compile(r'(?<!\d)(19\d{2}|20\d{2})(?!\d)')
BRACKET_YEAR_RE = re.compile(r'[(\[](19\d{2}|20\d{2})[)\]]')
SEASON_FOLDER_RE = re.compile(r'^(season\s*\d+|specials|s\d{1,4})$', re.I)
FILE_EXT_RE = re.compile(r'\.[A-Za-z0-9]{2,4}$')


def text_of(value):
    """Whatever came back, as a string. Never raises."""
    if isinstance(value, str):
        return value
    if value is None:
        return ''
    return '%s' % value


def hint(hints, keys):
    """First populated value among Plex's several spellings."""
    if not hasattr(hints, 'get'):
        return ''
    for key in keys:
        value = hints.get(key)
        if value not in (None, '', [], {}):
            return value
    return ''


def guid_values(hints):
    """Every guid the hints carry, as strings, from every field that has
    any: `guid` can hold one id and `Guid` the rest."""
    out = []
    for key in GUID_KEYS:
        raw = hint(hints, (key,))
        for item in raw if isinstance(raw, (list, tuple)) else [raw]:
            value = text_of(item.get('id') if hasattr(item, 'get')
                            else item).strip()
            if value and value not in out:
                out.append(value)
    return out


def outside_ids(hints):
    """-> [(kind, id, from_guid)], kind being 'thetvdb', 'imdb',
    'tvmaze' or 'tmdb'. An id written into a folder or file name was put there on
    purpose; one in a guid was left by an agent."""
    out = []
    for keys in (TITLE_KEYS, SHOW_TITLE_KEYS, FILE_KEYS):
        text = text_of(hint(hints, keys))
        for kind, pattern in (('thetvdb', TVDB_HINT_RE),
                              ('imdb', IMDB_HINT_RE),
                              ('tvmaze', TVMAZE_HINT_RE),
                              ('tmdb', TMDB_HINT_RE)):
            found = pattern.search(text)
            if found:
                out.append((kind, next(g for g in found.groups() if g),
                            False))
    for value in guid_values(hints):
        bare = '://' not in value
        for kind, pattern in (
                ('thetvdb', TVDB_HINT_RE if bare else TVDB_GUID_RE),
                ('imdb', IMDB_HINT_RE),
                ('tvmaze', TVMAZE_HINT_RE if bare else TVMAZE_GUID_RE),
                ('tmdb', TMDB_HINT_RE if bare else TMDB_GUID_RE)):
            found = pattern.search(value)
            if found:
                out.append((kind, next(g for g in found.groups() if g),
                            True))
    return out


def looks_like_path(text):
    text = text_of(text)
    if '\\' in text or text.count('/') >= 2:
        return True
    return '/' in text and bool(FILE_EXT_RE.search(text))


def show_folder(path):
    """The show's folder out of a file path, or ''.

    'TV\\Nitro (1995)\\Season 1\\x.mkv' -> 'Nitro (1995)'.
    """
    parts = [p for p in re.split(r'[\\/]', text_of(path)) if p]
    for i in range(len(parts) - 1, 0, -1):
        if SEASON_FOLDER_RE.match(parts[i].strip()):
            return parts[i - 1]
    return parts[-2] if len(parts) >= 2 else ''


def clean_title(text):
    """A show title out of a title or filename hint, for comparing.

    Release names (Smoky.Mountain.Wrestling.1992-05-30.SMW.TV.18.mkv) are
    cut at the first date or episode number.
    """
    text = text_of(text)
    if looks_like_path(text):
        text = re.split(r'[\\/]', text)[-1]
        text = FILE_EXT_RE.sub('', text)
    text = re.sub(r'\.(mkv|mp4|avi|m4v|ts|mov|wmv|flv|mpg|mpeg)$', '', text,
                  flags=re.I)
    text = ANY_HINT_RE.sub(' ', text)
    if ' ' not in text.strip():
        text = re.sub(r'[._]+', ' ', text)
    text = re.sub(r'\s*\bS\d{1,4}\s*E\d{1,4}\b.*$', '', text, flags=re.I)
    text = re.sub(r'\s*-?\s*\b(?:19|20)\d{2}[-. ]\d{1,2}[-. ]\d{1,2}\b.*$',
                  '', text)
    text = BRACKET_YEAR_RE.sub(' ', text)
    return re.sub(r'\s{2,}', ' ', text).strip(' -')


def hint_year(hints):
    """The show's year: the one Plex sent, else a bracketed one in the
    title or the show's folder."""
    for key in YEAR_KEYS:
        found = YEAR_RE.search(text_of(hints.get(key)
                                       if hasattr(hints, 'get') else ''))
        if found:
            return int(found.group(1))
    for text in (text_of(hint(hints, TITLE_KEYS)),
                 show_folder(hint(hints, FILE_KEYS))):
        found = BRACKET_YEAR_RE.search(text)
        if found:
            return int(found.group(1))
    return None
