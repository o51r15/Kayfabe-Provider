"""Is this the show Plex means?

The catalog comes first: a show there is either named like the title (or
by one of its other names) or it isn't. A title it doesn't have is looked
up on TVmaze, and then on TMDB, where only wrestling counts.

Scores are the TheTVDB provider's: a sure match is 100, a show with the
name but the wrong year 60, and Plex's automatic match only ever gets sure
ones, because a wrong match looks right and an unmatched one can be fixed.
"""
import re
import unicodedata

from . import catalog, mapping, maze, tmdb

SCORE_SURE, SCORE_FLOOR = 100, 82
SCORE_YEARS_OFF, SCORE_GUESS = 60, 50

PROMOTION_RE = re.compile(r'^(?:WWE|WWF|AEW|WCW|TNA|NWA)\b[\s:-]*')
ARTICLE_RE = re.compile(r'^\s*(?:the|a|an)\s+', re.I)


def comparable(text):
    """A name reduced to letters and digits."""
    text = unicodedata.normalize('NFKD', mapping.text_of(text))
    text = ''.join(c for c in text if not unicodedata.combining(c))
    return re.sub(r'[\W_]+', '', text.casefold())


def forms(text):
    """The comparable forms of a name: with and without its year, a leading
    article, and with "&" as "and"."""
    text = mapping.text_of(text)
    bare = mapping.BRACKET_YEAR_RE.sub(' ', text)
    out = set()
    for name in (text, bare):
        for spelling in (name, name.replace('&', ' and ')):
            out.add(comparable(spelling))
            out.add(comparable(ARTICLE_RE.sub('', spelling)))
    out.discard('')
    return out


def names(show):
    out = set()
    for name in [show['title']] + list(show.get('aliases') or []):
        out |= forms(name)
        if show.get('numbers'):
            # Sonarr's folders say "All Elite Wrestling - Battle of the
            # Belts" and "The Monday Night War" for TVmaze's "AEW: Battle of
            # the Belts" and "WWE Monday Night War". Only for a name that
            # still says something without the promotion.
            short = PROMOTION_RE.sub('', name)
            if short != name and len(short.split()) >= 3:
                out |= forms(short) | forms('All Elite Wrestling ' + short)
    return out


def score(show, wanted, year=None):
    """How sure it is that `wanted` (forms of a title) is this show. A year
    has to be within one of the show's first, or of any year it ran:
    folders for a long-running show carry all sorts."""
    named = bool(wanted & names(show))
    if not named:
        ours = [comparable(n) for n in
                [show['title']] + list(show.get('aliases') or [])]
        close = any(len(w) >= 5 and (w in n or n in w)
                    for w in wanted for n in ours if len(n) >= 5)
        return SCORE_GUESS if close else 0
    if year and not fits_year(show, year):
        return SCORE_YEARS_OFF
    return SCORE_SURE


def fits_year(show, year):
    if show.get('span') and show['span'][0]:
        first, last = show['span']
        return int(first[:4]) - 1 <= int(year) <= int(last[:4]) + 1
    rows = catalog.rows(show['key'])
    if not rows:
        return abs(int(year) - (show.get('year') or int(year))) <= 1
    dates = [r['date'] for r in rows]
    first, last = int(min(dates)[:4]), int(max(dates)[:4])
    return first - 1 <= int(year) <= last


def search(title):
    """TVmaze for a folder's name. A dash on its own finds nothing there,
    and neither does a promotion's full name."""
    plain = re.sub(r'\s*[:_]\s*|\s+[-\u2013]\s+', ' ', title)
    found = maze.search(plain)
    short = re.sub(r'^All Elite Wrestling\s+', '', plain)
    return found or (maze.search(short) if short != plain else [])


def search_tmdb(title):
    """The entries for a name on TMDB."""
    plain = re.sub(r'\s*[:_]\s*|\s+[-\u2013]\s+', ' ', title)
    rows = [tmdb.show(n) for n in tmdb.search(plain)]
    return [catalog.from_tmdb(r) for r in rows if r and tmdb.is_wrestling(r)]


def _scored(shows, wanted, year):
    found = [(show, score(show, wanted, year)) for show in shows]
    return sorted((f for f in found if f[1]), key=lambda f: -f[1])


def _unique(found):
    """Sure matches with the fuller of the two lists, and each show once."""
    out, seen = [], set()
    for show, points in found:
        if points >= SCORE_FLOOR:
            show = catalog.best(show)
        ids = {show['key']}
        if show.get('tmdb'):
            ids.add(show['tmdb'])
        elif points >= SCORE_FLOOR:
            ids.add(catalog.tmdb_id(show) or show['key'])
        if ids & seen:
            continue
        seen |= ids
        out.append((show, points))
    return out


def find(hints, title_keys=mapping.TITLE_KEYS, by_file=True):
    """-> [(show, score)], best first, for a title or a filename."""
    raw = mapping.text_of(mapping.hint(hints, title_keys))
    path = mapping.text_of(mapping.hint(hints, mapping.FILE_KEYS))
    tries = [mapping.clean_title(raw)] if raw else []
    if by_file and path:
        tries += [mapping.clean_title(mapping.show_folder(path)),
                  mapping.clean_title(path)]
    year = mapping.hint_year(hints)
    for title in tries:
        wanted = forms(title)
        if not wanted:
            continue
        found = _scored(catalog.shows().values(), wanted, year)
        if not found or found[0][1] < SCORE_SURE:
            have = {show['key'] for show, _ in found}
            more = [show for show in map(catalog.from_maze,
                                         search(title))
                    if show['key'] not in have]
            found = sorted(found + _scored(more, wanted, year),
                           key=lambda f: -f[1])
            if not found or found[0][1] < SCORE_SURE:
                found = sorted(found + _scored(search_tmdb(title), wanted,
                                               year), key=lambda f: -f[1])
            found = _unique(found)
        # A title Plex sent is what it means; the filename only helps when
        # there wasn't one.
        if found or raw:
            return found
    return []
