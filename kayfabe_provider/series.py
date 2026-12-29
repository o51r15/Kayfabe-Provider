"""The TV provider: shows, seasons and episodes as Plex wants them.

Implements the provider contract documented at
https://developer.plex.tv/pms/  (API Info -> Metadata Providers).

Two episode orders, offered in Plex's own Episode ordering menu:

* aired: seasons 1, 2, 3, numbered the way TheTVDB numbers weekly
  wrestling. Files named from Sonarr or TheTVDB use this.
* year: the same episodes with the calendar year as the season, for files
  sorted into Season 1993 folders. A season match for a number like 1993
  is answered in this order whatever the setting.

After the show request Plex fetches seasons and episodes by key alone, so
the order is part of the key:

    show-<show>                     e.g. show-smw
    season-<show>-<order>-<no>      e.g. season-smw-aired-2
    ep-<show>-<date>-<order>        e.g. ep-smw-19930102-aired
"""
import datetime
import logging
import re
import time

from flask import Blueprint, jsonify, request

from . import cards, catalog, mapping, matching, sources, web
from .config import config, truthy

log = logging.getLogger(__name__)

SHOW, SEASON, EPISODE = 2, 3, 4
AIRED, YEAR = 'aired', 'year'
ORDERS = ((AIRED, 'kayfabeAiring', 'Aired'),
          (YEAR, 'kayfabeYear', 'By Year'))
NO_KEY = (None, None, None, None)

_SEASON_RE = re.compile(r'^season-([a-z0-9]+)-(aired|year)-(\d+)$')
_EPISODE_RE = re.compile(r'^ep-([a-z0-9]+)-(\d{8})-(aired|year)$')
_SHOW_RE = re.compile(r'^show-([a-z0-9]+)$')


# --------------------------------------------------------------- keys / guids

def show_key(key):
    return 'show-%s' % key


def season_key(key, season, order=AIRED):
    return 'season-%s-%s-%s' % (key, order, season)


def episode_key(key, day, order=AIRED):
    return 'ep-%s-%s-%s' % (key, day.replace('-', ''), order)


def parse_key(rating_key):
    """-> (kind, show, season number or episode date, order)."""
    rating_key = mapping.text_of(rating_key)
    found = _SHOW_RE.match(rating_key)
    if found:
        return 'show', found.group(1), None, AIRED
    found = _SEASON_RE.match(rating_key)
    if found:
        return 'season', found.group(1), int(found.group(3)), found.group(2)
    found = _EPISODE_RE.match(rating_key)
    if found:
        day = found.group(2)
        return ('episode', found.group(1),
                '%s-%s-%s' % (day[:4], day[4:6], day[6:]), found.group(3))
    return NO_KEY


# ------------------------------------------------------------------- ordering

def from_plex_order(value):
    """Plex's episodeOrder -> 'aired', 'year' or None. Any '...Airing'
    value is aired: a library moved over from another provider keeps that
    setting, and it means the same everywhere."""
    low = mapping.text_of(value).strip().lower()
    if low == 'aired' or low.endswith('airing'):
        return AIRED
    if low in ('year', 'kayfabeyear'):
        return YEAR
    return None


def requested_order(source):
    """Plex's docs say `episodeOrdering`; Plex sends `episodeOrder`."""
    if hasattr(source, 'get'):
        for name in ('episodeOrder', 'episodeOrdering'):
            if source.get(name) not in (None, ''):
                return source.get(name)
    return None


def season_types():
    return [{'id': plex_id, 'source': 'kayfabe', 'tag': label,
             'title': '%s (%s)' % (config.title, label)}
            for _, plex_id, label in ORDERS]


def number_of(row, order):
    """The season a row is in, in an order."""
    return row['year'] if order == YEAR else row['season']


def in_season(key, season, order):
    return [r for r in catalog.rows(key) if number_of(r, order) == season]


# -------------------------------------------------------------------- mapping

def show_to_item(show, identifier):
    key = show_key(show['key'])
    rows = catalog.rows(show['key'])
    item = {
        'ratingKey': key,
        'key': '/library/metadata/%s' % key,
        'guid': '%s://show/%s' % (identifier, key),
        'type': 'show',
        'title': show['title'],
        'originallyAvailableAt': rows[0]['date'],
        'year': int(show.get('year') or rows[0]['date'][:4]),
        'Genre': [{'tag': g} for g in
                  show.get('genres') or ('Wrestling', 'Sport')],
        'Country': [{'tag': show.get('country') or
                     'United States of America'}],
        'SeasonType': season_types(),
    }
    for field in ('summary', 'studio'):
        if show.get(field):
            item[field] = show[field]
    if config.guid_tvdb and show.get('tvdb'):
        item['Guid'] = [{'id': 'tvdb://%s' % show['tvdb']}]
    return item


def make_season(show, season, rows, identifier, order):
    key, parent = season_key(show['key'], season, order), show_key(show['key'])
    return {
        'ratingKey': key,
        'key': '/library/metadata/%s' % key,
        'guid': '%s://season/%s' % (identifier, key),
        'type': 'season',
        'title': 'Season %s' % season,
        'index': season,
        'leafCount': len(rows),
        'originallyAvailableAt': rows[0]['date'],
        'year': int(rows[0]['date'][:4]),
        'parentRatingKey': parent,
        'parentKey': '/library/metadata/%s' % parent,
        'parentGuid': '%s://show/%s' % (identifier, parent),
        'parentTitle': show['title'],
        'parentType': 'show',
    }


def spoken_date(day):
    day = datetime.date.fromisoformat(day)
    return '%s %d, %d' % (day.strftime('%B'), day.day, day.year)


def episode_title(row, card):
    if config.episode_titles == 'match' and card and card['matches']:
        # Cards are listed in the order they happened, main event last.
        match = dict(card['matches'][-1], label='')
        return cards.line_for(match)
    return spoken_date(row['date'])


def episode_to_item(show, row, identifier, order, card=None):
    key = episode_key(show['key'], row['date'], order)
    season = number_of(row, order)
    parent = season_key(show['key'], season, order)
    grand = show_key(show['key'])
    item = {
        'ratingKey': key,
        'key': '/library/metadata/%s' % key,
        'guid': '%s://episode/%s' % (identifier, key),
        'type': 'episode',
        'title': episode_title(row, card),
        'index': row['number'],
        'originallyAvailableAt': row['date'],
        'year': int(row['date'][:4]),
        'parentRatingKey': parent,
        'parentKey': '/library/metadata/%s' % parent,
        'parentGuid': '%s://season/%s' % (identifier, parent),
        'parentIndex': season,
        'parentType': 'season',
        'grandparentRatingKey': grand,
        'grandparentKey': '/library/metadata/%s' % grand,
        'grandparentGuid': '%s://show/%s' % (identifier, grand),
        'grandparentTitle': show['title'],
        'grandparentType': 'show',
    }
    summary = cards.summary(card, config.spoilers)
    if summary:
        item['summary'] = summary
    if config.include_cast and card:
        people = cards.cast(card, config.max_cast)
        if people:
            item['Role'] = people
    return item


# ------------------------------------------------------------------- plumbing

def container(items, identifier, offset=0, total=None):
    return jsonify({'MediaContainer': {
        'identifier': identifier,
        'size': len(items),
        'totalSize': len(items) if total is None else total,
        'offset': offset,
        'Metadata': items,
    }})


def paging():
    """Plex sends X-Plex-Container-Start/Size as QUERY PARAMETERS on GETs,
    not only as headers."""
    def _int(name, default):
        raw = request.args.get(name)
        if raw is None:
            raw = request.headers.get(name)
        try:
            return int(raw)
        except (TypeError, ValueError):
            return default
    start = max(0, _int('X-Plex-Container-Start', 0))
    size = _int('X-Plex-Container-Size', config.max_results)
    # Size=0 is Plex reading totalSize cheaply; don't clamp it to 1.
    return start, max(0, min(size, config.max_page_size))


def children_block(items):
    """Plex wants Children as a container object, never a bare array."""
    return {'size': len(items), 'Metadata': items}


def wants_children():
    return truthy(request.args.get('includeChildren'))


# --------------------------------------------------------------- the provider

def make_provider(name, identifier, title):
    bp = Blueprint(name, __name__)

    def box(items, offset=0, total=None):
        return container(items, identifier, offset, total)

    def not_found():
        # Never an empty 200: Plex takes an empty container as final.
        return jsonify({'error': 'not found'}), 404

    def unavailable():
        resp = jsonify({'error': 'upstream unavailable',
                        'detail': 'a recap site did not answer; '
                                  'try again'})
        busy = web.busy_for()
        if busy:
            resp.headers['Retry-After'] = str(busy)
        return resp, 503

    def choose(source=None):
        """-> the order to serve, or None when Plex asked for one that
        isn't ours (Plex's docs: return no seasons then)."""
        asked = requested_order(source) or requested_order(request.args)
        return AIRED if asked is None else from_plex_order(asked)

    def cards_for(show, rows):
        """-> (episode date -> card, failed). Rows of one or more seasons;
        failed only when a site was down and nothing is known at all, so
        Plex is told to try again rather than given bare episodes that
        would wipe the summaries it has."""
        found, failed = {}, False
        # One wait for the lot, however many seasons a page spans.
        deadline = time.monotonic() + config.wait
        for season in sorted({r['season'] for r in rows}):
            some, state = sources.read(show['key'], season,
                                       max(0, deadline - time.monotonic()))
            found.update(some)
            failed = failed or (state == 'failed' and not some)
        return found, failed

    def season_items(show, order):
        out = []
        for no in sorted({number_of(r, order)
                          for r in catalog.rows(show['key'])}):
            out.append(make_season(show, no,
                                   in_season(show['key'], no, order),
                                   identifier, order))
        return out

    @bp.before_request
    def log_request():
        log.debug('[%s] %s %s args=%s body=%s', name, request.method,
                  request.path, request.args.to_dict(),
                  request.get_json(silent=True) if request.method == 'POST'
                  else None)

    @bp.route('', methods=['GET'])
    @bp.route('/', methods=['GET'])
    def manifest():
        schemes = [{'scheme': identifier}]
        return jsonify({'MediaProvider': {
            'identifier': identifier,
            'title': title,
            'version': config.version,
            'Types': [
                {'type': SHOW, 'Scheme': schemes},
                {'type': SEASON, 'Scheme': schemes},
                {'type': EPISODE, 'Scheme': schemes},
            ],
            'Feature': [
                {'type': 'metadata', 'key': '/library/metadata'},
                {'type': 'match', 'key': '/library/metadata/matches'},
            ],
        }})

    # ------------------------------------------------------------- matching

    def show_from_ids(hints, check):
        """A show from our own guid or a TheTVDB id, else None. With
        `check`, an id out of a guid has to agree with the item's title:
        ids left behind by a wrong match brought it straight back
        otherwise (TheTVDB-Provider)."""
        found = []
        for value in mapping.guid_values(hints):
            if value.startswith(identifier + '://'):
                kind, key, _, _ = parse_key(value.rsplit('/', 1)[-1])
                if kind and catalog.show(key):
                    found.append((catalog.show(key), True))
        if config.match_by_id_hint:
            for tvdb, from_guid in mapping.tvdb_ids(hints):
                for show in catalog.shows().values():
                    if mapping.text_of(show.get('tvdb')) == tvdb:
                        found.append((show, from_guid))
        for show, from_guid in found:
            raw = mapping.clean_title(mapping.hint(hints,
                                                   mapping.TITLE_KEYS))
            if check and from_guid and raw and \
                    not matching.score(show, matching.forms(raw)):
                log.info('[%s] %s from the item\'s ids is not named like '
                         '%r; not using it', name, show['title'], raw)
                continue
            return show
        return None

    def match_show(hints):
        show = show_from_ids(hints, check=True)
        if show:
            found = [(show, matching.SCORE_SURE)]
        else:
            found = matching.find(hints, by_file=config.match_by_filename)
        if not truthy(hints.get('manual')):
            # Only a sure match is applied automatically.
            found = [f for f in found if f[1] >= matching.SCORE_FLOOR]
        out = []
        for show, score in found[:config.max_results]:
            item = show_to_item(show, identifier)
            item['score'] = score
            out.append(item)
        return out

    def match_season(hints):
        show = show_from_ids(hints, check=False)
        if not show:
            for keys in (('parentGuid',), ('grandparentGuid',)):
                show = show or show_from_ids(
                    {'guid': mapping.hint(hints, keys)}, check=False)
        if not show:
            # The show was matched by another agent and Plex sent only
            # titles. Not the season's own year: that isn't the show's.
            best = matching.find(
                {'title': mapping.hint(hints, mapping.SHOW_TITLE_KEYS),
                 'filename': mapping.hint(hints, mapping.FILE_KEYS),
                 'year': mapping.hint(hints, ('parentYear',
                                              'grandparentYear'))},
                by_file=config.match_by_filename)
            if best and best[0][1] >= matching.SCORE_FLOOR:
                show = best[0][0]
        if not show:
            return box([])
        try:
            season = int(mapping.hint(hints, ('index', 'season',
                                              'seasonNumber')))
        except (TypeError, ValueError):
            return box([])
        order = choose(hints)
        if order is None:
            return box([])
        if season >= 1900:
            order = YEAR
        elif order == YEAR and not in_season(show['key'], season, order):
            order = AIRED
        rows = in_season(show['key'], season, order)
        if not rows:
            return box([])
        item = make_season(show, season, rows, identifier, order)
        item['score'] = 100
        # Plex sends includeChildren=1 on the season match and binds files
        # to the children; a season without them binds nothing.
        if truthy(hints.get('includeChildren')) or wants_children():
            found, failed = cards_for(show, rows)
            if failed:
                return unavailable()
            item['Children'] = children_block(
                [episode_to_item(show, r, identifier, order,
                                 found.get(r['date'])) for r in rows])
        return box([item])

    def match_episode(hints):
        # Plex does not currently send a type 4 match; implemented so the
        # route is not a silent hole. By our guid, or by show and date.
        for value in mapping.guid_values(hints):
            if value.startswith(identifier + '://'):
                kind, key, day, order = parse_key(value.rsplit('/', 1)[-1])
                if kind == 'episode':
                    return one_episode(key, day, order, score=100)
        show = show_from_ids({'guid': mapping.hint(
            hints, ('grandparentGuid', 'parentGuid'))}, check=False)
        if not show:
            best = matching.find(
                {'title': mapping.hint(hints, ('grandparentTitle',
                                               'showTitle')),
                 'filename': mapping.hint(hints, mapping.FILE_KEYS)},
                by_file=config.match_by_filename)
            if best and best[0][1] >= matching.SCORE_FLOOR:
                show = best[0][0]
        day = mapping.text_of(mapping.hint(
            hints, ('originallyAvailableAt', 'date')))[:10]
        row = catalog.slot(show['key'], day) if show and day else None
        if not row:
            return box([])
        return one_episode(show['key'], row['date'], AIRED, score=100)

    def one_episode(key, day, order, score=None):
        show = catalog.show(key)
        row = next((r for r in catalog.rows(key) if r['date'] == day), None)
        if not show or not row:
            return not_found()
        found, failed = cards_for(show, [row])
        if failed:
            return unavailable()
        item = episode_to_item(show, row, identifier, order,
                               found.get(day))
        if score:
            item['score'] = score
        return box([item])

    @bp.route('/library/metadata/matches', methods=['POST'])
    def matches():
        hints = request.get_json(silent=True) or {}
        if not isinstance(hints, dict):
            return jsonify({'error': 'match hints must be a JSON object'}), \
                400
        if not hints:
            hints = request.form.to_dict() or request.args.to_dict()
        try:
            kind = int(hints.get('type') or 0)
        except (TypeError, ValueError):
            kind = 0
        if kind == SHOW:
            items = match_show(hints)
            start, size = paging()
            return box(items[start:start + size], offset=start,
                       total=len(items))
        if kind == SEASON:
            return match_season(hints)
        if kind == EPISODE:
            return match_episode(hints)
        return box([])

    # ------------------------------------------------------------- metadata

    @bp.route('/library/metadata/<rating_key>', methods=['GET'])
    def metadata(rating_key):
        kind, key, what, order = parse_key(rating_key)
        show = catalog.show(key) if kind else None
        if not show:
            return not_found()
        if kind == 'show':
            item = show_to_item(show, identifier)
            if wants_children():
                order = choose()
                item['Children'] = children_block(
                    season_items(show, order) if order else [])
            return box([item])
        if kind == 'season':
            rows = in_season(key, what, order)
            if not rows:
                return not_found()
            item = make_season(show, what, rows, identifier, order)
            if wants_children():
                found, failed = cards_for(show, rows)
                if failed:
                    return unavailable()
                item['Children'] = children_block(
                    [episode_to_item(show, r, identifier, order,
                                     found.get(r['date'])) for r in rows])
            return box([item])
        return one_episode(key, what, order)

    @bp.route('/library/metadata/<rating_key>/children', methods=['GET'])
    def children(rating_key):
        kind, key, what, order = parse_key(rating_key)
        show = catalog.show(key) if kind else None
        if not show:
            return not_found()
        start, size = paging()
        if kind == 'show':
            order = choose()
            seasons = season_items(show, order) if order else []
            return box(seasons[start:start + size], offset=start,
                       total=len(seasons))
        if kind == 'season':
            rows = in_season(key, what, order)
            if not rows:
                return not_found()
            return episodes_page(show, rows, order, start, size)
        return box([], total=0)

    def episodes_page(show, rows, order, start, size):
        page = rows[start:start + size]
        found, failed = cards_for(show, page)
        if failed:
            return unavailable()
        return box([episode_to_item(show, r, identifier, order,
                                    found.get(r['date'])) for r in page],
                   offset=start, total=len(rows))

    @bp.route('/library/metadata/<rating_key>/grandchildren',
              methods=['GET'])
    def grandchildren(rating_key):
        kind, key, _, _ = parse_key(rating_key)
        show = catalog.show(key) if kind else None
        if not show:
            return not_found()
        order = choose()
        if kind != 'show' or order is None:
            return box([], total=0)
        start, size = paging()
        return episodes_page(show, catalog.rows(key), order, start, size)

    @bp.route('/library/metadata/<rating_key>/extras', methods=['GET'])
    def extras(rating_key):
        # Plex asks every show for extras; an empty container beats a 404.
        return box([], total=0)

    @bp.route('/library/metadata/<rating_key>/images', methods=['GET'])
    def images(rating_key):
        """None: the recap sites' pictures aren't theirs to give away.
        Plex asks for this on every show and retries a 404 eight times, so
        it is an empty list."""
        if parse_key(rating_key)[0] is None:
            return not_found()
        return jsonify({'MediaContainer': {
            'identifier': identifier, 'size': 0, 'totalSize': 0,
            'offset': 0, 'Image': []}})

    @bp.route('/selftest', methods=['GET'])
    def selftest_route():
        from . import selftest
        report = selftest.run(request.args.get('q') or
                              'Smoky Mountain Wrestling', identifier)
        return jsonify(report), 200 if report['status'] == 'ok' else 503

    return bp
