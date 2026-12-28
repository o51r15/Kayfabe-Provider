"""Is this catalog show the one Plex means?

The catalog is a dozen shows, so there is no search to rank: a show is
either named like the title (or by one of its other names) or it isn't.
Scores are the TheTVDB provider's: a sure match is 100, a show with the
name but the wrong year 60, and Plex's automatic match only ever gets sure
ones, because a wrong match looks right and an unmatched one can be fixed.
"""
import re
import unicodedata

from . import catalog, mapping

SCORE_SURE, SCORE_FLOOR = 100, 82
SCORE_YEARS_OFF, SCORE_GUESS = 60, 50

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
    rows = catalog.rows(show['key'])
    first, last = int(rows[0]['date'][:4]), int(rows[-1]['date'][:4])
    return first - 1 <= int(year) <= last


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
        found = [(show, score(show, wanted, year))
                 for show in catalog.shows().values()]
        found = sorted((f for f in found if f[1]), key=lambda f: -f[1])
        # A title Plex sent is what it means; the filename only helps when
        # there wasn't one.
        if found or raw:
            return found
    return []
