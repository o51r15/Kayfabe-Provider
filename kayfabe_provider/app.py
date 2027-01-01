"""Plex custom metadata provider for professional wrestling.

One provider, at /kayfabe. Who was on each episode comes from wrestling
sites; TVmaze fills in around them.

Implements the provider contract documented at
https://developer.plex.tv/pms/  (API Info -> Metadata Providers).
"""
import logging
import re

from flask import Flask, jsonify

from . import catalog, maze, series, sources, web
from .config import config

log = logging.getLogger(__name__)

PATH = '/kayfabe'
IDENTIFIER_RE = re.compile(r'^tv\.plex\.agents\.custom\.[A-Za-z0-9.]+$')


def identifier_problems():
    """What's wrong with KAYFABE_IDENTIFIER, as log lines; [] when
    nothing. Plex takes a malformed one without complaint and then fails
    every match, which is hard to trace back to the setting."""
    if IDENTIFIER_RE.match(config.identifier or ''):
        return []
    return ['KAYFABE_IDENTIFIER=%r: Plex needs tv.plex.agents.custom. '
            'followed by letters, numbers and dots only' % config.identifier]


def create_app():
    logging.basicConfig(
        level=getattr(logging, config.log_level.upper(), logging.INFO),
        format='%(asctime)s %(levelname)s %(name)s: %(message)s')

    app = Flask(__name__)
    app.register_blueprint(
        series.make_provider('kayfabe', config.identifier, config.title),
        url_prefix=PATH)

    @app.route('/health')
    def health():
        return jsonify({
            'status': 'ok',
            'provider': {'path': PATH, 'identifier': config.identifier,
                         'title': config.title, 'version': config.version},
            'shows': len(catalog.shows()),
            'sources': {'wrestlingRecaps': config.recaps,
                        '411mania': config.reviews_411,
                        'tvmaze': config.tvmaze},
            'requests': web.stats(),
            'seasonsBeingRead': sources.reader.waiting(),
            'cache': sources.cache_stats(),
            'tvmazeCache': maze.stats(),
            'selftest': '%s/selftest?q=<show>' % PATH,
        })

    @app.route('/shows')
    def shows():
        out = []
        for show in catalog.shows().values():
            row = {'key': show['key'], 'title': show['title'],
                   'tvdb': show.get('tvdb'), 'tvmaze': show.get('tvmaze')}
            try:
                rows = catalog.rows(show['key'])
            except maze.Unavailable:
                rows = []
            if rows:
                row.update(first=rows[0]['date'], last=rows[-1]['date'],
                           seasons=rows[-1]['season'], episodes=len(rows))
            out.append(row)
        return jsonify({'status': 'ok', 'shows': out})

    @app.errorhandler(404)
    def missing(err):
        return jsonify({'error': 'not found'}), 404

    @app.errorhandler(500)
    def server_error(err):
        log.exception('unhandled error')
        return jsonify({'error': 'internal error'}), 500

    store = sources._cache.store
    if store is not None and store.enabled:
        log.info('cache file %s: %d entries kept from before', store.path,
                 store.rows())
    elif store is not None:
        log.error('KAYFABE_CACHE_FILE is set but not in use, so the cache '
                  'is in memory only: %s', store.error)
    else:
        log.warning('no KAYFABE_CACHE_FILE: every restart reads the recap '
                    'sites again')
    for problem in identifier_problems():
        log.error(problem)
    log.info('provider %s registered at %s, %d shows', config.identifier,
             PATH, len(catalog.shows()))
    return app
