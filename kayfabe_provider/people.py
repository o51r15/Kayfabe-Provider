"""Who was in it: the match card's names with TMDB's people on them.

A card says "Hangman Page" and has no picture of him. TMDB lists the
guests of an episode, with a photo, under the person's own name and the
ring names they used. Where the two are the same person, Plex gets one
entry with the photo. Somebody on the card TMDB doesn't list for that
night is looked for among everybody who was ever on the show.

Without TMDB, and for those it has no photo of, there is wrestlers.json:
names from Wikidata (public domain) with their photos on Wikimedia Commons,
as [[names], file, licence, photographer]. A name two wrestlers have used is
left out of it. /credits lists the photographers.
"""
import functools
import json
import os
import re
import unicodedata

from . import cards
from .config import config

PHOTOS = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                      'wrestlers.json')
COMMONS = 'https://%s.wikimedia.org/wikipedia/commons/'

CREW = {'Director': 'Director', 'Writer': 'Writer', 'Teleplay': 'Writer',
        'Story': 'Writer', 'Screenplay': 'Writer', 'Producer': 'Producer',
        'Executive Producer': 'Producer'}


def plain(name):
    name = unicodedata.normalize('NFKD', name)
    name = ''.join(c for c in name if not unicodedata.combining(c))
    return re.sub(r'[\W_]+', '', name.casefold())


@functools.lru_cache(maxsize=None)
def free_photos():
    with open(PHOTOS, encoding='utf-8') as handle:
        return json.load(handle)


def _bare(name):
    return plain(re.sub(r'^the\s+', '', name, flags=re.I))


@functools.lru_cache(maxsize=None)
def _free():
    return {_bare(name): path for names, path, _, _ in free_photos()
            for name in names}


def free_photo(*names):
    """The address of a photo on Commons of somebody by one of these names,
    or ''."""
    if config.commons:
        for name in names:
            path = _free().get(_bare(name))
            if path:
                return COMMONS % ('thumb' if path.startswith('thumb/')
                                  else 'upload') + path
    return ''


def by_name(people):
    """Comparable name -> person. Somebody's own name counts before a ring
    name, which more than one person may have used."""
    out = {}
    for person in people:
        out.setdefault(plain(person['name']), person)
    for person in people:
        for name in person['as']:
            out.setdefault(plain(name), person)
    out.pop('', None)
    return out


def _entry(person, order, ring='', free=True):
    entry = {'tag': person['name'], 'order': order}
    role = ring if ring and plain(ring) != plain(person['name']) else \
        next(iter(person['as']), '')
    if role:
        entry['role'] = role
    photo = person['photo'] or (
        free_photo(person['name'], ring or role) if free else '')
    if photo:
        entry['thumb'] = photo
    return entry


def cast(card, guests, known, limit, free=True):
    """Plex Role entries: the card's people in its order, then the rest of
    TMDB's guests. `known` is by_name() of the whole show; `free` is
    whether photos from Commons may be used."""
    here, out, seen = by_name(guests), [], set()
    for role in cards.cast(card, limit):
        name = role['tag']
        person = here.get(plain(name)) or known.get(plain(name))
        entry = _entry(person, len(out) + 1, name, free) if person else \
            _entry({'name': name, 'as': [], 'photo': ''}, len(out) + 1,
                   free=free)
        if plain(entry['tag']) not in seen:
            seen.add(plain(entry['tag']))
            out.append(entry)
    for person in guests:
        if len(out) >= limit:
            break
        if plain(person['name']) not in seen:
            seen.add(plain(person['name']))
            out.append(_entry(person, len(out) + 1, free=free))
    return out


def regulars(people, limit, free=True):
    """A show's cast: who was on it most."""
    return [_entry(p, n + 1, free=free) for n, p in enumerate(people[:limit])]


def crew(rows):
    """Plex's Director, Writer and Producer arrays."""
    out, seen = {}, set()
    for person in rows:
        kind = CREW.get(person['job'])
        if not kind or (kind, person['name']) in seen:
            continue
        seen.add((kind, person['name']))
        entry = {'tag': person['name']}
        if person['photo']:
            entry['thumb'] = person['photo']
        out.setdefault(kind, []).append(entry)
    return out
