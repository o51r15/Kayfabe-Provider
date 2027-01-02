"""The endpoints: everything, by what may be done with it, and by source.

    /kayfabe                everything, which is what Plex needs
    /kayfabe/public         only what may be shown in public
    /kayfabe/private        only what may not
    /kayfabe/tvmaze ...     one source and nothing else

They are for programs that collect metadata and want to keep sources
apart. All of them have the same shows, seasons, numbers and air dates, so
an episode is the same one everywhere. What a source hasn't got is left
out, never filled in from another.

Public is TVmaze (CC BY-SA), photos from Wikimedia Commons (each under its
own licence, see /kayfabe/credits), what this project wrote itself, and the
match cards: who wrestled whom, when and where are facts, put into words
here. TMDB is private: it allows showing its data in public, but only
without making money from it and with its logo and notice.
"""
from flask import g, has_app_context

# The sites match cards come from.
SITES = ('historyofwwe', 'crazymax', 'wrestlingrecaps', '411mania')


class View(object):
    def __init__(self, name, title, sources):
        self.name, self.title = name, title
        self.sources = frozenset(sources)
        cards = tuple(s for s in SITES if s in self.sources)
        # None: all of them, as sources.read() takes it.
        self.sites = None if cards == SITES else cards
        # On its own, Commons needs the names off the cards to have a photo
        # for, and gives nobody without one.
        self.only_photos = self.sources == {'commons'}
        if self.only_photos:
            self.sites = None

    def has(self, source):
        return source in self.sources

    def covers(self, show):
        """Whether there can be anything of a show here. One source without
        the show doesn't match it; the rest take every show."""
        if len(self.sources) > 1 or self.only_photos:
            return True
        source, = self.sources
        pages = show.get('pages') or {}
        return bool({
            'tvmaze': show.get('tvmaze'),
            'historyofwwe': pages.get('history'),
            'crazymax': pages.get('crazymax'),
            'wrestlingrecaps': show.get('recaps'),
            '411mania': show.get('reviews411')}.get(source, True))


ALL = View('', '', SITES + ('own', 'tvmaze', 'tmdb', 'commons'))
VIEWS = (
    ALL,
    View('public', 'public', SITES + ('own', 'tvmaze', 'commons')),
    View('private', 'private', ('tmdb',)),
    View('tvmaze', 'TVmaze', ('tvmaze',)),
    View('tmdb', 'TMDB', ('tmdb',)),
    View('commons', 'Wikimedia Commons', ('commons',)),
    View('historyofwwe', 'The History of WWE', ('historyofwwe',)),
    View('crazymax', 'CrazyMax', ('crazymax',)),
    View('wrestlingrecaps', 'Wrestling Recaps', ('wrestlingrecaps',)),
    View('411mania', '411mania', ('411mania',)),
)


def now():
    """The endpoint being asked."""
    return g.get('view', ALL) if has_app_context() else ALL


def use(view):
    g.view = view
