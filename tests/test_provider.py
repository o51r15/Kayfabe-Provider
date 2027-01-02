"""Tests with every site stubbed: no network, no keys.

    python tests/test_provider.py

The recap text in here is made up in the sites' layouts, not copied.
"""
import json
import os
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                '..'))
for name in ('KAYFABE_CACHE_FILE', 'TMDB_API_KEY', 'KAYFABE_METAMIRROR'):
    os.environ.pop(name, None)
os.environ.setdefault('KAYFABE_LOG_LEVEL', 'CRITICAL')

from kayfabe_provider import (app, cards, catalog, mapping,  # noqa: E402
                                matching, maze, pages, people, series, sources,
                                tmdb, views, web)
from kayfabe_provider.config import config  # noqa: E402

IDENT = config.identifier
LIBRARY = '/kayfabe/library/metadata'

NUMBERED = """<p>Written by: Somebody</p><p>SMW TV<br />Date: 1/2/1993<br />
From: Knoxville, TN</p><p>Matches:<br />
1.) Ann Able defeated Bob Baker<br />
2.) SMW Beat The Champ TV Champion Carl Cole defeated Dan Dent to retain the
title<br />
3.) The Eagles defeated SMW Tag Team Champions Fred Frost &#038; Gus Grey by
disqualification</p><p>Angle Developments/Notes:<br />
1.) Ann defeated everybody vs. all odds.</p>""".replace('\n', ' ')

HEADED = """<p><strong>CWA TV<br />Date:</strong> 1/2/1988<br />
<strong>From:</strong> Memphis, TN</p>
<p><strong>MATCH #1: ZED ZIMMER VS. ANN ABLE<br />FINISH:</strong> Zed wins
after a slam.</p><p>Bob's Take: this vs. that, who can say.</p>
<p><strong>MATCH #2: BOB BAKER &amp; CARL COLE VS. THE McCOYS</strong></p>
<p><strong>MAIN EVENT: DAN DENT VS. MR. X III</strong></p>"""

TOLD = """<p>CWA TV</p><p>Date: 1/4/1986</p><p>From: Memphis, TN</p>
<p>Opening Contest: Ann Able vs. The Invader: Able keeps Invader on the mat
early on with a hold, and it goes on like this for a while until she wins.</p>
<p>They talk about Lawler vs. Dundee this coming week and a lot of things are
said about it by everyone who is there on the day.</p>
<p>Main Event: Bob Baker &amp; Carl Cole vs. Rock N&#8217; Roll Express: Cole
starts the match and there is a good deal of running about after that.</p>"""

REVIEW = """<html><div class="content"><p>-Your hosts are Jim Ross and Bill
Watts. This week Ann vs. Bob!</p>
<p>TV TITLE: ANN ABLE (Champion) vs. &#8220;Mad Dog&#8221; BOB BAKER (with
Carl Cole)<br />
-They fight. Ann vs. Bob goes long.</p>
<p>TITLE VS. TITLE: DAN DENT (TV Champion) vs. ED EAST<br />-Fine.</p>
<!-- Legacy HTML --></html>""".replace('BOB BAKER (with\n', 'BOB BAKER (with ')


# The weekly reviews: a dozen writers, a handful of layouts.
WEEKLY = """<html><div class="content"><p>Monday Night Raw</p>
<p>Date: January 4, 2026</p><p>Location: Big Hall, Springfield, Ohio</p>
<p>Commentators: Amy Ace, Bo Bell</p>
<p>Video on Ann Able vs. Bob Baker.</p>
<p>We get Dan Dent vs. Ed East next week and it should be good.</p>
<p>Ann Able/Bob Baker vs. Carl Cole/Dan Dent</p><p>They go at it and the
fans like it a lot. This is Ann vs. Carl for a bit.</p>
<p>Raw Women's Title: Zoe Zed(c) vs. Eve East</p><p>Zed is defending.</p>
<p>Results</p><p>Carl Cole/Dan Dent b. Ann Able/Bob Baker - Slam</p>
<p>Zoe Zed b. Eve East - Rollup</p><!-- Legacy HTML --></html>"""
LIVE = """<html><div class="content"><p>Hey kids!</p>
<p>Match 1: Ann Able (3-1) vs Bob Baker (w/ Carl Cole): They lock up and
Ann was quick.</p><p>Winner: Bob Baker via pinfall at 5:31</p>
<p>Match #2 \u2013 Trios Match: Dan Dent, Ed East, and Fay Fox vs. The
Eagles</p><p>OFFICIAL RESULT: The Eagles won</p>
<!-- Legacy HTML --></html>"""


def maze_show(number, name, summary='', **more):
    return dict({
        'id': number, 'name': name, 'premiered': '2020-01-06',
        'summary': '<p>%s</p>' % summary, 'genres': ['Sports'],
        'network': {'name': 'Channel 9'}, 'url': 'https://x/%d' % number,
        'image': {'original': 'https://img/%d.jpg' % number},
        'externals': {'thetvdb': number + 5000, 'imdb': 'tt%07d' % number}},
        **more)


def maze_episode(number, season, no, day, name='', summary='', image=None):
    return {'id': number, 'season': season, 'number': no, 'airdate': day,
            'name': name, 'summary': summary and '<p>%s</p>' % summary,
            'image': image and {'original': image}}


class Reply(object):
    def __init__(self, body=None, status=200, headers=None, url=''):
        self.body, self.status_code = body, status
        self.headers, self.url = headers or {}, url
        self.text = body if isinstance(body, str) else json.dumps(body)

    def json(self):
        if isinstance(self.body, str):
            raise ValueError('not JSON')
        return self.body


class Sites(object):
    """Stands in for web.get."""

    def __init__(self):
        self.titles = {
            'SMW TV': [('SMW TV 1/2/1993', 'smw-1'),
                       ('SMW TV 1/9/1993', 'smw-2'),
                       ('SMW TV Special 1/16/1993', 'smw-x')],
            'CWA TV': [('CWA TV 1/2/1988', 'cwa-1')]}
        self.posts = {'smw-1': NUMBERED, 'smw-2': TOLD, 'cwa-1': HEADED}
        self.reviews = {
            'mid-south-wrestling-1-7-1984-review': REVIEW,
            'joes-wwe-raw-review-1-5-26': WEEKLY,
            'join-us-live-wwe-raw-coverage-1-12-26': LIVE,
            'wwe-raw-lineup-results-so-far-1-19-26': LIVE,
            'joes-wwe-raw-talk-review-1-19-26': LIVE}
        self.maze = {
            802: maze_show(802, 'WWE Monday Night RAW', 'The flagship.'),
            90: maze_show(90, 'Ring Kings', 'Pro wrestling from Ohio.'),
            91: maze_show(91, 'Firefly', 'A ship in space.')}
        self.episodes = {
            802: [maze_episode(1, 1, 1, '1993-01-11', 'Episode 1 (X)'),
                  maze_episode(2, 1, 2, '1993-01-18'),
                  maze_episode(3, 34, 1, '2026-01-05', 'Somebody wins',
                               'TVmaze on one.', 'https://img/e3.jpg'),
                  maze_episode(4, 34, 2, '2026-01-12', '', 'And on two.'),
                  maze_episode(5, 34, 3, '2026-01-19', '', 'And on three.'),
                  maze_episode(6, 34, None, '2026-01-20', 'A special')],
            90: [maze_episode(11, 1, 1, '2020-01-06', 'The Crown',
                              'They meet.', 'https://img/e11.jpg'),
                 maze_episode(12, 2, 1, '2020-09-07', 'The Return'),
                 maze_episode(13, 1, None, '2020-05-05', 'Backstage')]}
        self.pages = {}  # the end of an address -> a page
        self.down, self.delay, self.calls = set(), 0, []

    def get(self, url, params=None):
        self.calls.append((url, params))
        if self.delay:
            time.sleep(self.delay)
        if 'tvmaze' in url:
            return self.tvmaze(url, params)
        if '411mania' in url:
            if '411' in self.down:
                return None
            if url.endswith('sitemap_index.xml'):
                return Reply(''.join(
                    '<loc>https://411mania.com/sitemap-posts-x_wrestling-%d'
                    '.xml</loc>' % n for n in (2, 1)))
            if 'sitemap' in url:
                return Reply(''.join(
                    '<loc>https://411mania.com/wrestling/%s/</loc>' % slug
                    for slug in self.reviews) if '-1.' in url else '')
            for slug, text in self.reviews.items():
                if '/wrestling/%s/' % slug in url:
                    return Reply(text, url=url)
            return Reply('<html>front page</html>',
                         url='https://411mania.com/wrestling/')
        if 'historyofwwe' in url or 'crazymax' in url:
            if 'pages' in self.down:
                return None
            text = self.pages.get(url.rstrip('/').rsplit('/', 1)[1])
            return Reply(text or '', status=200 if text else 404)
        if 'recaps' in self.down:
            return None
        if 'slug' in params:
            return Reply([{'slug': s, 'content': {'rendered': self.posts[s]}}
                          for s in params['slug'].split(',')
                          if s in self.posts])
        rows = self.titles.get(params['search'], [])
        return Reply([{'slug': s, 'title': {'rendered': t}} for t, s in rows],
                     headers={'X-WP-TotalPages': '1'})

    def tvmaze(self, url, params):
        if 'tvmaze' in self.down:
            return None
        path = url.split('tvmaze.com', 1)[1].strip('/').split('/')
        if path[0] == 'search':
            words = params['q'].casefold().split()
            return Reply([{'show': s} for s in self.maze.values()
                          if all(w in s['name'].casefold() for w in words)])
        if path[0] == 'lookup':
            for row in self.maze.values():
                for kind, value in params.items():
                    if str(row['externals'][kind]) == str(value):
                        return Reply(row)
            return Reply(None, 404)
        number = int(path[1])
        if number not in self.maze:
            return Reply(None, 404)
        return Reply(self.episodes.get(number, []) if len(path) > 2
                     else self.maze[number])


class Base(unittest.TestCase):
    def setUp(self):
        sources._cache.clear()
        maze.clear()
        tmdb.clear()
        catalog.reload()
        web.reset()
        self.sites = Sites()
        patch = mock.patch.object(web, 'get', self.sites.get)
        patch.start()
        self.addCleanup(patch.stop)
        # Runs before the stub comes off: a season still being read would
        # carry on into the next test, or onto the real sites.
        self.addCleanup(self.drain)
        self.client = app.create_app().test_client()

    def drain(self):
        for _ in range(500):
            if not sources.reader.waiting():
                return
            time.sleep(0.01)

    def setting(self, name, value):
        patch = mock.patch.object(config, name, value)
        patch.start()
        self.addCleanup(patch.stop)

    def match(self, **hints):
        return self.client.post(LIBRARY + '/matches', json=hints)

    def items(self, resp):
        self.assertEqual(200, resp.status_code, resp.get_data(as_text=True))
        return resp.get_json()['MediaContainer']['Metadata']


class CardTest(unittest.TestCase):
    def test_comma_before_the_last_partner(self):
        self.assertEqual(['Carl Red', 'Dan Blue', 'Ed Green'],
                         cards.people('Carl Red, Dan Blue, & Ed Green'))

    def test_numbered_results(self):
        card = cards.from_recap(NUMBERED)
        self.assertEqual('Knoxville, TN', card['location'])
        self.assertEqual(3, len(card['matches']))
        # "Beat The Champ" is the name of a title, not a result.
        self.assertEqual(['SMW Beat The Champ TV Champion Carl Cole',
                          'Dan Dent'], card['matches'][1]['sides'])
        self.assertEqual('SMW Tag Team Champions Fred Frost & Gus Grey',
                         card['matches'][2]['sides'][1])

    def test_what_it_was_for(self):
        for line in ('Ann Able (c) vs. Bob Baker for WWF Tag Titles',
                     'Ann Able (c) for the WWF Tag Titles vs. Bob Baker',
                     '[champion] Ann Able vs. Bob Baker \u2013 WWF Tag '
                     'Titles'):
            self.assertEqual(
                {'sides': ['Ann Able', 'Bob Baker'], 'won': None,
                 'label': 'WWF Tag Titles'}, cards.from_versus(line, True))
        self.assertEqual(['Ann Able', 'Waiting for Dawn'], cards.from_versus(
            'Ann Able vs. Waiting for Dawn', True)['sides'])

    def test_capitals(self):
        card = cards.from_recap(HEADED)
        self.assertEqual([['Zed Zimmer', 'Ann Able'],
                          ['Bob Baker & Carl Cole', 'The McCoys'],
                          ['Dan Dent', 'Mr. X III']],
                         [m['sides'] for m in card['matches']])

    def test_told(self):
        card = cards.from_recap(TOLD)
        self.assertEqual([['Ann Able', 'The Invader'],
                          ['Bob Baker & Carl Cole', "Rock N' Roll Express"]],
                         [m['sides'] for m in card['matches']])

    def test_review(self):
        card = cards.from_411(REVIEW)
        self.assertEqual(['Jim Ross', 'Bill Watts'], card['hosts'])
        self.assertEqual('TV Title', card['matches'][0]['label'])
        self.assertEqual('“Mad Dog” Bob Baker (with Carl Cole)',
                         card['matches'][0]['sides'][1])
        self.assertEqual(['Dan Dent', 'Ed East'],
                         card['matches'][1]['sides'])

    def test_review_without_a_score_box(self):
        page = REVIEW.replace('<!-- Legacy HTML --></html>',
                              '</div><div>ANN ABLE vs. THE FOOTER</div>')
        self.assertEqual(2, len(cards.from_411(page)['matches']))

    def test_weekly_review(self):
        card = cards.from_411(WEEKLY)
        self.assertEqual('Big Hall, Springfield, Ohio', card['location'])
        self.assertEqual([['Carl Cole & Dan Dent', 'Ann Able & Bob Baker'],
                          ['Zoe Zed', 'Eve East']],
                         [m['sides'] for m in card['matches']])
        self.assertEqual([0, 0], [m['won'] for m in card['matches']])
        self.assertEqual("Raw Women's Title", card['matches'][1]['label'])

    def test_live_report(self):
        card = cards.from_411(LIVE)
        self.assertEqual([['Bob Baker', 'Ann Able'],
                          ['The Eagles', 'Dan Dent, Ed East, & Fay Fox']],
                         [m['sides'] for m in card['matches']])
        self.assertNotIn('won', cards.summary(card))

    def test_page_without_a_review(self):
        self.assertIsNone(cards.from_411('<html>nothing</html>'))
        self.assertIsNone(cards.from_411(None))

    def test_summary_gives_nothing_away(self):
        """The winner is named first in half the recaps, so their order
        must not be kept either."""
        text = cards.summary(cards.from_recap(HEADED))
        self.assertIn('Ann Able vs. Zed Zimmer', text)
        for card in (cards.from_recap(NUMBERED), cards.from_recap(TOLD)):
            self.assertNotIn('defeat', cards.summary(card))

    def test_spoilers_on_request(self):
        text = cards.summary(cards.from_recap(NUMBERED), spoilers=True)
        self.assertIn('Ann Able defeated Bob Baker', text)

    def test_nothing_but_facts(self):
        """No sentence of a recap may reach the card."""
        for markup in (NUMBERED, HEADED, TOLD, WEEKLY, LIVE):
            read = cards.from_411 if '<html>' in markup else cards.from_recap
            kept = json.dumps(read(markup))
            for prose in ('after a slam', 'who can say', 'running about',
                          'all odds', 'coming week', 'like it', 'lock up',
                          'defending'):
                self.assertNotIn(prose, kept)

    def test_cast(self):
        names = [r['tag'] for r in cards.cast(cards.from_411(REVIEW), 40)]
        self.assertEqual(['Ann Able', 'Bob Baker', 'Dan Dent', 'Ed East'],
                         names)
        names = [r['tag'] for r in cards.cast(cards.from_recap(TOLD), 40)]
        self.assertIn("Rock N' Roll Express", names)

    def test_people(self):
        for side, want in (
                ('WWF Tag Team Champions Money Inc.', ['Money Inc']),
                ('The FBI (Nunzio, Palumbo & Stamboli)',
                 ['Nunzio', 'Palumbo', 'Stamboli']),
                ('Magnum T.A. & Mr. Wrestling II',
                 ['Magnum T.A.', 'Mr. Wrestling II']),
                ('Rough & Ready', ['Rough & Ready']),
                ('Kamala (with Skandar Akbar & Friday)', ['Kamala']),
                ('Unknown', []), ('Two Jobbers', [])):
            self.assertEqual(want, cards.people(side), side)

    def test_rubbish(self):
        for markup in (None, '', '<p></p>', 'vs.', '<p>Matches:</p><p>1.)'):
            self.assertEqual([], cards.from_recap(markup)['matches'])
        self.assertEqual('', cards.summary(None))
        self.assertEqual([], cards.cast(None, 5))


class CatalogTest(unittest.TestCase):
    def setUp(self):
        catalog.reload()
        self.addCleanup(catalog.reload)

    def at(self, key, day):
        row = catalog.slot(key, day)
        return row and (row['season'], row['number'])

    def test_numbers(self):
        """Spot checks: a changed number breaks somebody's library."""
        for key, day, want in (
                ('smw', '1992-02-01', (1, 1)), ('smw', '1992-05-30', (1, 18)),
                ('smw', '1995-11-18', (4, 46)),
                ('cwa', '1988-01-02', (12, 1)),
                ('cwa', '1990-11-17', (14, 46)),
                ('midsouth', '1982-12-25', (4, 52)),
                ('midsouth', '1984-01-14', (6, 2)),
                ('wccw', '1981-12-26', (1, 1)),
                ('wccw', '1983-01-01', (2, 1)),
                ('superstars', '1996-09-22', (11, 38)),
                ('wcwsn', '1997-05-10', (6, 19)),
                ('wcwsn', '2000-01-08', (9, 1))):
            self.assertEqual(want, self.at(key, day), (key, day))

    def test_recap_a_day_out(self):
        self.assertEqual((2, 1), self.at('smw', '1993-01-03'))
        self.assertIsNone(self.at('smw', '1996-06-01'))
        self.assertIsNone(self.at('smw', 'rubbish'))

    def test_every_show_is_sound(self):
        for field in ('tvdb', 'tvmaze'):
            ids = [s[field] for s in catalog.shows().values()
                   if s.get(field)]
            self.assertEqual(len(ids), len(set(ids)), field)
        names = [n for s in catalog.shows().values()
                 for n in matching.names(s)]
        self.assertEqual(sorted(set(names)), sorted(names))
        for show in catalog.shows().values():
            self.assertIsNone(catalog.check(show), show['key'])
            self.assertTrue(show.get('summary') or show.get('tvmaze'),
                            show['key'])

    def test_pages_written_wrong(self):
        show = {'key': 'mine', 'title': 'Mine', 'tvmaze': 1}
        self.assertIsNone(catalog.check(dict(
            show, pages={'history': [['mine-{}', 1990, 1991]]})))
        for bad in ('mine', ['mine'], {'history': ['mine-1990']},
                    {'history': [['mine-{x}', 1990, 1991]]}):
            self.assertIn('pages', catalog.check(dict(show, pages=bad)))

    def test_own_shows_file(self):
        good = {'key': 'mine', 'title': 'My Show',
                'runs': [['2001-01-06', '2001-02-03']]}
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, 'shows.json')
            with open(path, 'w') as handle:
                json.dump({'shows': [good, {'key': 'Bad Key'}, 7]}, handle)
            with mock.patch.object(config, 'shows_file', path):
                self.assertEqual(5, len(catalog.rows('mine')))
                self.assertIn('smw', catalog.shows())
                self.assertNotIn('Bad Key', catalog.shows())


class MatchTest(Base):
    def test_show(self):
        found = self.items(self.match(type=2, title='Smoky Mountain '
                                      'Wrestling', year=1992))
        self.assertEqual('show-smw', found[0]['ratingKey'])
        self.assertEqual(100, found[0]['score'])
        self.assertIn({'id': 'tvdb://379299'}, found[0]['Guid'])

    def test_other_names(self):
        for title, key in (('Smoky Mountain Wrestling (1992)', 'show-smw'),
                           ('Mid South Wrestling', 'show-midsouth'),
                           ('Sunday Night Heat', 'show-heat')):
            self.assertEqual(key, self.items(
                self.match(type=2, title=title))[0]['ratingKey'])

    def test_file_name_only(self):
        for path in ('/tv/Smoky Mountain Wrestling/Season 1/x.mkv',
                     'Smoky.Mountain.Wrestling.1992-05-30.SMW.TV.18.mkv'):
            self.assertEqual('show-smw', self.items(self.match(
                type=2, filename=path))[0]['ratingKey'], path)

    def test_not_ours(self):
        """An automatic match is sure or nothing: WWE Superstars of 2009 is
        another show."""
        self.assertEqual([], self.items(self.match(type=2, title='Firefly')))
        self.assertEqual([], self.items(self.match(
            type=2, title='WWF Superstars', year=2009)))
        self.assertEqual([], self.items(self.match(
            type=2, title='Southeastern Wrestling')))
        manual = self.items(self.match(type=2, title='WWF Superstars',
                                       year=2009, manual=1))
        self.assertEqual(60, manual[0]['score'])

    def test_thetvdb_ids(self):
        for hints in ({'title': 'SMW stuff {tvdb-379299}'},
                      {'title': 'Smoky Mountain Wrestling',
                       'Guid': [{'id': 'tvdb://379299'}]},
                      {'guid': 'tvdb://379299'}):
            self.assertEqual('show-smw', self.items(
                self.match(type=2, **hints))[0]['ratingKey'])

    def test_every_guid_is_read(self):
        # metamirror sends one id in guid and all of them in Guid. Only
        # the first field was read, an IMDb id, and nothing matched.
        found = self.items(self.match(
            type=2, guid='imdb://tt4007576',
            Guid=[{'id': 'imdb://tt4007576'}, {'id': 'tvdb://379299'},
                  {'id': 'tv.plex.agents.custom.tvdb://show/show-379299'}]))
        self.assertEqual(['show-smw'], [i['ratingKey'] for i in found])

    def test_leftover_guid_has_to_fit(self):
        self.assertEqual([], self.items(self.match(
            type=2, title='Firefly', guid='tvdb://379299')))

    def test_season_with_episodes(self):
        for hints in ({'parentGuid': IDENT + '://show/show-smw'},
                      {'parentGuid': 'tvdb://379299'},
                      {'parentTitle': 'Smoky Mountain Wrestling'}):
            season = self.items(self.match(type=3, index=2,
                                           includeChildren=1, **hints))[0]
            self.assertEqual('season-smw-aired-2', season['ratingKey'])
            block = season['Children']
            self.assertIsInstance(block, dict)
            self.assertEqual(52, block['size'])
            first = block['Metadata'][0]
            self.assertEqual((1, '1993-01-02', 'January 2, 1993'),
                             (first['index'], first['originallyAvailableAt'],
                              first['title']))
            # A match only ties files to episodes; the cards come when the
            # season itself is asked for.
            self.drain()
            season = self.items(self.client.get(
                LIBRARY + '/season-smw-aired-2?includeChildren=1'))[0]
            self.assertIn('Ann Able vs. Bob Baker',
                          season['Children']['Metadata'][0]['summary'])

    def test_a_match_waits_for_nothing(self):
        catalog.details(catalog.show('smw')), catalog.rows('smw')
        self.sites.delay = 0.3
        started = time.monotonic()
        self.items(self.match(type=3, index=2, includeChildren=1,
                              parentTitle='Smoky Mountain Wrestling'))
        self.assertLess(time.monotonic() - started, 0.3)

    def test_season_named_by_year(self):
        season = self.items(self.match(
            type=3, index=1993, includeChildren=1,
            parentGuid=IDENT + '://show/show-smw'))[0]
        self.assertEqual('season-smw-year-1993', season['ratingKey'])
        self.assertEqual(1993, season['Children']['Metadata'][0]
                         ['parentIndex'])

    def test_no_such_season(self):
        for index in (9, 0, 'x', None):
            self.assertEqual([], self.items(self.match(
                type=3, index=index,
                parentTitle='Smoky Mountain Wrestling')))

    def test_episode_by_date(self):
        found = self.items(self.match(
            type=4, grandparentTitle='Smoky Mountain Wrestling',
            originallyAvailableAt='1993-01-02'))
        self.assertEqual('ep-smw-19930102-aired', found[0]['ratingKey'])

    def test_bad_input(self):
        self.assertEqual(400, self.client.post(
            LIBRARY + '/matches', json=[1]).status_code)
        for hints in ({'type': 'x'}, {'type': 2, 'title': 12345},
                      {'type': 2, 'title': None, 'guid': [None, 3]},
                      {'type': 3, 'index': [], 'parentTitle': {}}):
            self.assertEqual(200, self.match(**hints).status_code, hints)


class MetadataTest(Base):
    def get(self, path):
        return self.client.get(LIBRARY + '/' + path)

    def test_manifest(self):
        body = self.client.get('/kayfabe').get_json()['MediaProvider']
        self.assertEqual(IDENT, body['identifier'])
        self.assertEqual([2, 3, 4], [t['type'] for t in body['Types']])
        self.assertEqual([], app.identifier_problems())

    def test_show(self):
        item = self.items(self.get('show-smw?includeChildren=1'))[0]
        # The years too: a refresh only reaches the seasons listed here.
        self.assertEqual([1, 2, 3, 4, 1992, 1993, 1994, 1995],
                         [s['index'] for s in item['Children']['Metadata']])
        self.assertEqual(4, self.get(
            'show-smw/children').get_json()['MediaContainer']['size'])
        self.assertEqual(['kayfabeAiring', 'kayfabeYear'],
                         [t['id'] for t in item['SeasonType']])

    def test_orders(self):
        for order, want in (('tvdbAiring', 1), ('kayfabeYear', 1992)):
            rows = self.items(self.get(
                'show-smw/children?X-Plex-Container-Size=50&episodeOrder='
                + order))
            self.assertEqual(want, rows[0]['index'])
        self.assertEqual([], self.items(self.get(
            'show-smw/children?episodeOrder=tvdbDvd')))

    def test_keys_come_back_as_asked(self):
        for key in ('show-smw', 'season-smw-aired-2', 'season-smw-year-1993',
                    'ep-smw-19930102-aired', 'ep-smw-19930102-year'):
            self.assertEqual(key, self.items(self.get(key))[0]['ratingKey'])

    def test_unknown_keys(self):
        """Never an empty 200: Plex takes that as final."""
        for key in ('show-nope', 'season-smw-aired-9', 'ep-smw-19930103-aired',
                    'ep-smw-99999999-aired', 'rubbish', 'season-smw-dvd-1'):
            self.assertEqual(404, self.get(key).status_code, key)

    def test_paging(self):
        seen = []
        for start in range(0, 60, 20):
            box = self.get('season-smw-aired-2/children?X-Plex-Container-'
                           'Start=%d&X-Plex-Container-Size=20' % start
                           ).get_json()['MediaContainer']
            self.assertEqual(52, box['totalSize'])
            seen += [e['index'] for e in box['Metadata']]
        self.assertEqual(list(range(1, 53)), seen)
        self.assertEqual(0, self.get(
            'season-smw-aired-2/children?X-Plex-Container-Size=0'
            ).get_json()['MediaContainer']['size'])

    def test_grandchildren(self):
        box = self.get('show-smw/grandchildren?X-Plex-Container-Size=500'
                       ).get_json()['MediaContainer']
        self.assertEqual((200, 200), (box['size'], box['totalSize']))

    def test_images_and_extras_always_answer(self):
        self.assertEqual(200, self.get('show-smw/images').status_code)
        self.assertEqual(200, self.get('show-smw/extras').status_code)

    def test_titles_can_be_the_main_event(self):
        self.setting('episode_titles', 'match')
        self.assertEqual("Bob Baker & Carl Cole vs. Rock N' Roll Express",
                         self.items(self.get('ep-smw-19930109-aired'))[0]
                         ['title'])

    def test_411_review(self):
        item = self.items(self.get('ep-midsouth-19840107-aired'))[0]
        self.assertIn('Hosted by Jim Ross and Bill Watts.', item['summary'])
        self.assertNotIn('summary', self.items(
            self.get('ep-midsouth-19840114-aired'))[0])


class MazeTest(Base):
    def get(self, path):
        return self.items(self.client.get(LIBRARY + '/' + path))

    def test_raw(self):
        """As Plex asks, its folder and all."""
        found = self.items(self.match(
            type=2, title='WWE Raw', includeChildren=1,
            episodeOrder='tmdbAiring',
            filename='WWE Raw\\Season 34\\WWE.Raw.2026-01-05.mkv'))[0]
        self.assertEqual(('show-raw', 100, 'https://img/802.jpg'),
                         (found['ratingKey'], found['score'],
                          found['thumb']))
        self.assertEqual([1, 34], [s['index'] for s in
                                   found['Children']['Metadata']])
        self.assertIn({'id': 'imdb://tt0000802'}, found['Guid'])

    def test_words_first_then_the_card(self):
        season = self.get('season-raw-aired-34?includeChildren=1')[0]
        one, two, three = season['Children']['Metadata']
        words, card = one['summary'].split('\n\n')
        self.assertEqual('TVmaze on one.', words)
        self.assertIn('From Big Hall, Springfield, Ohio.', card)
        self.assertEqual(('January 5, 2026', 'https://img/e3.jpg'),
                         (one['title'], one['thumb']))
        self.assertIn('Ann Able vs. Bob Baker', two['summary'])
        # A lineup and a talk show aren't reviews.
        self.assertEqual('And on three.', three['summary'])

    def test_sitemap_read_to_what_is_known(self):
        sources.reviews()
        self.assertEqual(3, len(self.sites.calls))
        self.setting('reviews_ttl', -1)
        self.sites.reviews['joes-wwe-raw-review-1-26-26'] = WEEKLY
        self.assertIn('joes-wwe-raw-review-1-26-26', sources.reviews())
        # The index, the page with the new one, and one with nothing new.
        self.assertEqual(6, len(self.sites.calls))
        self.sites.down = {'411'}
        self.assertEqual(5, len(sources.reviews()))

    def test_dated_slugs(self):
        for slug, want in (('a-raw-review-1-12-26', '2026-01-12'),
                           ('nitro-10-28-96', '1996-10-28'),
                           ('ep-5-review-1-02-2021', '2021-01-02'),
                           ('wrestlemania-42', None),
                           ('raw-13-13-26', None)):
            found = sources.dated_slug(slug)
            self.assertEqual(want, found and found[0])

    def test_live_report_has_to_be_finished(self):
        import datetime
        today = datetime.datetime.now(datetime.timezone.utc).date()
        for days, want in ((0, False), (1, False), (3, True)):
            day = (today - datetime.timedelta(days=days)).isoformat()
            self.assertEqual(want, sources._aired({'date': day}))

    def test_a_show_that_is_not_listed(self):
        found = self.items(self.match(type=2, title='Ring Kings',
                                      includeChildren=1))[0]
        self.assertEqual(('show-m90', 'Channel 9'),
                         (found['ratingKey'], found['studio']))
        self.assertEqual(['Specials', 'Season 1', 'Season 2'],
                         [s['title'] for s in found['Children']['Metadata']])
        episode = self.get('season-m90-aired-1/children')[0]
        self.assertEqual(('ep-m90-t11-aired', 'The Crown', 'They meet.'),
                         (episode['ratingKey'], episode['title'],
                          episode['summary']))
        self.assertEqual(episode, self.get('ep-m90-t11-aired')[0])
        # By year the same episodes count through the year.
        self.assertEqual([1, 2, 3], [e['index'] for e in self.get(
            'season-m90-year-2020/children')])

    def test_folder_names(self):
        self.sites.maze[92] = maze_show(92, 'AEW: Battle of the Rings')
        self.sites.maze[93] = maze_show(93, 'WWE Icons')
        for title in ('All Elite Wrestling - Battle of the Rings',
                      'AEW - Battle of the Rings', 'Battle of the Rings'):
            found = self.items(self.match(type=2, title=title))
            self.assertEqual(['show-m92'], [i['ratingKey'] for i in found],
                             title)
        # One word could be anything.
        self.assertEqual([], self.items(self.match(type=2, title='Icons')))

    def test_only_wrestling(self):
        self.assertEqual([], self.items(self.match(type=2, title='Firefly',
                                                   manual=1)))
        self.assertEqual([], self.items(self.match(type=2,
                                                   guid='tvdb://5091')))
        self.assertEqual(404, self.client.get(
            LIBRARY + '/show-m91').status_code)

    def test_ids_from_elsewhere(self):
        for guid in ('imdb://tt0000090', 'tvdb://5090', 'tvmaze://90'):
            self.assertEqual('show-m90', self.items(self.match(
                type=2, title='Ring Kings', guid=guid))[0]['ratingKey'])

    def test_pictures(self):
        def images(key):
            return self.client.get(LIBRARY + '/%s/images' % key).get_json()[
                'MediaContainer']['Image']
        self.assertEqual([('coverPoster', 'https://img/90.jpg')],
                         [(i['type'], i['url']) for i in
                          images('show-m90')])
        self.assertEqual('snapshot', images('ep-m90-t11-aired')[0]['type'])
        self.assertEqual([], images('season-m90-aired-1'))
        self.setting('images', False)
        self.assertEqual([], images('show-m90'))
        self.assertNotIn('thumb', self.get('show-m90')[0])

    def test_tvmaze_down(self):
        self.sites.down = {'tvmaze'}
        for hints in ({'title': 'WWE Raw'}, {'title': 'Ring Kings'}):
            resp = self.match(type=2, includeChildren=1, **hints)
            self.assertEqual(503, resp.status_code, hints)
        # A show whose dates are ours doesn't need it.
        self.assertEqual('show-smw', self.items(self.match(
            type=2, title='Smoky Mountain Wrestling'))[0]['ratingKey'])

    def test_tvmaze_down_later(self):
        self.get('show-raw/children')
        self.sites.down = {'tvmaze'}
        self.setting('show_ttl', -1)
        self.setting('episodes_ttl', -1)
        self.assertEqual(2, len(self.get('show-raw/children')))

    def test_without_tvmaze(self):
        self.setting('tvmaze', False)
        catalog.reload()
        self.assertEqual([], self.items(self.match(type=2, title='WWE Raw')))
        self.assertEqual('show-smw', self.get('show-smw')[0]['ratingKey'])

    def test_dates_put_right(self):
        show = {'key': 'mine', 'title': 'Mine', 'tvmaze': 90,
                'moved': {'2020-01-06': '2020-01-08'},
                'extra': ['2020-02-01'], 'twice': ['2020-02-01'],
                'off': ['2020-09-07']}
        self.assertIsNone(catalog.check(show))
        with mock.patch.dict(catalog.shows(), mine=show):
            rows = catalog.rows('mine')
        self.assertEqual([('20200108', 1), ('20200201', 2),
                          ('20200201b', 3)],
                         [(r['id'], r['number']) for r in rows])
        self.assertEqual('The Crown', rows[0]['title'])


def tmdb_episode(season, number, day, name='', words='', still=None):
    return {'season_number': season, 'episode_number': number,
            'air_date': day, 'name': name or 'Episode %d' % number,
            'overview': words, 'still_path': still}


class TmdbTest(Base):
    """TMDB in place of its answers; TVmaze as in Sites."""

    def setUp(self):
        super(TmdbTest, self).setUp()
        self.setting('metamirror', True)
        self.shows = {
            4656: {'name': 'Raw', 'overview': 'TMDB on Raw.',
                   'first_air_date': '1993-01-11',
                   'poster_path': '/raw.jpg', 'backdrop_path': '/back.jpg',
                   'external_ids': {'tvdb_id': 76779, 'imdb_id': 'tt1'}},
            700: {'name': 'Ring Kings', 'overview': 'Wrestling.',
                  'first_air_date': '2020-01-06',
                  'last_air_date': '2020-02-10',
                  'external_ids': {'imdb_id': 'tt0000090'}},
            701: {'name': 'Lost Coast Wrestling', 'overview': '',
                  'first_air_date': '1984-06-02',
                  'last_air_date': '1985-01-05', 'origin_country': ['CA'],
                  'networks': [{'name': 'Channel 4'}],
                  'external_ids': {'tvdb_id': 99}}}
        self.rows = {
            4656: [tmdb_episode(33, 1, '2026-01-05', words='TMDB on one.',
                                still='/one.jpg'),
                   tmdb_episode(33, 2, '2026-01-13', still='/two.jpg'),
                   tmdb_episode(33, 3, '2026-01-26', words='The lost one.',
                                still='/lost.jpg'),
                   tmdb_episode(33, 4, '2026-02-06', words='One-off.')],
            700: [tmdb_episode(1, 1, '2020-01-06')],
            701: [tmdb_episode(1, 1, '1984-06-02', still='/a.jpg'),
                  tmdb_episode(1, 2, '1984-06-09', 'The Cage', 'A cage.'),
                  tmdb_episode(2, 1, '1985-01-05')]}
        self.asked, self.broken = [], False
        patch = mock.patch.object(tmdb, '_get', self.answer)
        patch.start()
        self.addCleanup(patch.stop)

    def answer(self, path, params):
        self.asked.append((path, params))
        if self.broken:
            raise tmdb.Unavailable(path)
        if path == '/search/tv':
            return {'results': [
                dict(show, id=number) for number, show in self.shows.items()
                if params['query'].casefold() in show['name'].casefold()]}
        if path.startswith('/find/'):
            kind = params['external_source']
            return {'tv_results': [
                {'id': n} for n, s in self.shows.items()
                if str(s['external_ids'].get(kind)) == path[6:]]}
        number = int(path.split('/')[2])
        if number not in self.shows:
            return None
        rows = self.rows[number]
        numbers = sorted({r['season_number'] for r in rows})
        out = dict(self.shows[number], id=number,
                   number_of_episodes=len(rows), seasons=[
                       {'season_number': n, 'air_date': next(
                           r['air_date'] for r in rows
                           if r['season_number'] == n),
                        'overview': 'Season words %d.' % n,
                        'poster_path': '/s%d.jpg' % n} for n in numbers])
        for part in params['append_to_response'].split(','):
            if part.startswith('season/'):
                out[part] = {'episodes': [
                    r for r in rows
                    if r['season_number'] == int(part[7:])]}
        return out

    def get(self, path):
        return self.items(self.client.get(LIBRARY + '/' + path))

    def raw(self):
        season = self.get('season-raw-aired-34?includeChildren=1')[0]
        return season, season['Children']['Metadata']

    def test_fills_in_by_date(self):
        season, rows = self.raw()
        one, two, three, lost = rows
        # TVmaze's own words and picture stay.
        self.assertTrue(one['summary'].startswith('TVmaze on one.'))
        self.assertEqual('https://img/e3.jpg', one['thumb'])
        # A day out is still that week.
        self.assertEqual(tmdb.IMAGES + '/two.jpg', two['thumb'])
        self.assertNotIn('thumb', three)
        self.assertEqual(tmdb.IMAGES + '/s33.jpg', season['thumb'])
        self.assertEqual('Season words 33.', season['summary'])

    def test_adds_a_week_tvmaze_missed(self):
        """A Monday in a gap is an episode. The Friday after it is a
        special, which would put every later number out."""
        rows = self.raw()[1]
        self.assertEqual(['2026-01-05', '2026-01-12', '2026-01-19',
                          '2026-01-26'],
                         [r['originallyAvailableAt'] for r in rows])
        self.assertEqual((4, 'ep-raw-20260126-aired', 'The lost one.'),
                         (rows[3]['index'], rows[3]['ratingKey'],
                          rows[3]['summary']))

    def test_later_show_under_the_same_id(self):
        """TMDB has both of Ring of Honor's shows as one. The first must
        not get an episode of the second, years after it ended."""
        def ep(day, number=1):
            return {'date': day, 'season': 1, 'number': number}
        listed = [ep('2010-12-27'), ep('2011-01-03')]
        self.assertEqual(['2011-01-10', '2011-01-17'], [
            e['date'] for e in catalog._missed(listed, [
                ep('2022-04-04'), ep('2011-01-17'), ep('2011-01-10')])])

    def test_show_pictures(self):
        show = self.get('show-raw')[0]
        self.assertEqual(('https://img/802.jpg', tmdb.IMAGES + '/back.jpg'),
                         (show['thumb'], show['art']))
        self.assertIn({'id': 'tmdb://4656'}, show['Guid'])
        pictures = self.client.get(LIBRARY + '/show-raw/images').get_json()
        self.assertEqual(
            ['coverPoster', 'coverPoster', 'background'],
            [i['type'] for i in pictures['MediaContainer']['Image']])
        for key in ('season-raw-aired-34', 'ep-raw-20260112-aired'):
            self.assertEqual(1, self.client.get(
                LIBRARY + '/%s/images' % key
                ).get_json()['MediaContainer']['size'])

    def test_everything_else_tmdb_has(self):
        self.shows[4656].update({
            'tagline': 'It is Monday.', 'vote_average': 6.666,
            'vote_count': 396, 'content_ratings': {'results': [
                {'iso_3166_1': 'DE', 'rating': '12'},
                {'iso_3166_1': 'US', 'rating': 'TV-PG'}]},
            'images': {'logos': [{'file_path': '/logo.png'}],
                       'posters': [{'file_path': '/raw.jpg'},
                                   {'file_path': '/liked.jpg',
                                    'vote_average': 9}]},
            'aggregate_credits': {'cast': [
                {'name': 'Ann Real', 'profile_path': '/ann.jpg',
                 'total_episode_count': 5,
                 'roles': [{'character': 'Ann Able'}]},
                {'name': 'Hal Host', 'total_episode_count': 900,
                 'roles': [{'character': 'Self - Host'}]}]}})
        self.rows[4656][1].update({
            'vote_average': 7.25, 'vote_count': 3, 'runtime': 120,
            'guest_stars': [
                {'name': 'Bob Baker', 'profile_path': '/bob.jpg',
                 'character': 'Self'},
                {'name': 'Zed Last', 'character': 'The Zed'}],
            'crew': [{'name': 'Kim Cut', 'job': 'Director'},
                     {'name': 'Kim Cut', 'job': 'Editor'}]})
        show = self.get('show-raw')[0]
        self.assertEqual(
            ('It is Monday.', 'TV-PG', 7200000, 6.7),
            (show['tagline'], show['contentRating'], show['duration'],
             show['Rating'][0]['value']))
        photo = tmdb.PHOTOS
        self.assertEqual(
            [{'tag': 'Hal Host', 'order': 1, 'role': 'Host'},
             {'tag': 'Ann Real', 'order': 2, 'role': 'Ann Able',
              'thumb': photo + '/ann.jpg'}], show['Role'])
        # One of each kind on the show, and all of them under Edit.
        self.assertEqual(['coverPoster', 'background', 'clearLogo'],
                         [i['type'] for i in show['Image']])
        pictures = self.client.get(LIBRARY + '/show-raw/images').get_json()
        self.assertEqual(5, pictures['MediaContainer']['size'])
        two = self.raw()[1][1]
        cast = {r['tag']: r for r in two['Role']}
        # On the card under a ring name, with the photo from the show.
        self.assertEqual(('Ann Able', photo + '/ann.jpg'),
                         (cast['Ann Real']['role'],
                          cast['Ann Real']['thumb']))
        self.assertEqual({'tag': 'Bob Baker', 'order': 1,
                          'thumb': photo + '/bob.jpg'}, cast['Bob Baker'])
        self.assertEqual('The Zed', cast['Zed Last']['role'])
        self.assertEqual(
            ([{'tag': 'Kim Cut'}], 7200000, 7.2),
            (two['Director'], two['duration'], two['Rating'][0]['value']))

    def test_show_only_tmdb_has(self):
        for hints in ({'title': 'Lost Coast Wrestling'},
                      {'title': 'x {tmdb-701}'},
                      {'title': 'Lost Coast Wrestling', 'guid': 'tvdb://99'}):
            show = self.items(self.match(type=2, includeChildren=1,
                                         **hints))[0]
            self.assertEqual(('show-d701', 100, 1984, 'Channel 4',
                              [{'tag': 'Canada'}]),
                             (show['ratingKey'], show['score'], show['year'],
                              show['studio'], show['Country']))
            self.assertEqual([1, 2], [s['index'] for s in
                                      show['Children']['Metadata']])
        rows = self.get('season-d701-aired-1?includeChildren=1'
                        )[0]['Children']['Metadata']
        self.assertEqual(['June 2, 1984', 'The Cage'],
                         [r['title'] for r in rows])
        one = self.get(rows[1]['ratingKey'])[0]
        self.assertEqual(('ep-d701-d1x2-aired', 'A cage.', 2),
                         (one['ratingKey'], one['summary'], one['index']))
        # Files in year folders.
        year = self.items(self.match(
            type=3, parentTitle='Lost Coast Wrestling', index=1984,
            includeChildren=1))[0]
        self.assertEqual(2, year['Children']['size'])

    def test_told_by_keywords_and_other_names(self):
        self.shows[703] = {
            'name': 'Real Coast', 'overview': 'A life.',
            'first_air_date': '1984-05-29',
            'alternative_titles': {'results': [
                {'title': 'WWF Tuesday Coast Titans'}]},
            'keywords': {'results': [{'name': 'pro wrestler'}]}}
        self.rows[703] = [tmdb_episode(1, 1, '1984-05-29')]
        self.shows[703]['external_ids'] = {}
        show = self.items(self.match(type=2, title='Real Coast'))[0]
        self.assertEqual('show-d703', show['ratingKey'])

    def test_tvmaze_first(self):
        """One show on both is TVmaze's, unless it has only a part."""
        for hints in ({'title': 'Ring Kings'}, {'guid': 'tvdb://5090'}):
            found = self.items(self.match(type=2, manual=1, **hints))
            self.assertEqual(['show-m90'], [s['ratingKey'] for s in found])
        self.rows[700] = [
            tmdb_episode(1, n, '2020-01-%02d' % (5 + n)) for n in range(1, 9)]
        tmdb.clear()
        for hints in ({'title': 'Ring Kings'}, {'guid': 'tvdb://5090'}):
            found = self.items(self.match(type=2, manual=1, **hints))
            self.assertEqual(['show-d700'], [s['ratingKey'] for s in found])

    def test_not_wrestling(self):
        self.shows[702] = {'name': 'Lost Coast', 'external_ids': {},
                           'overview': 'Surfers.'}
        self.rows[702] = []
        self.assertEqual([], self.items(self.match(
            type=2, title='Lost Coast Surf')))
        found = self.items(self.match(type=2, title='Lost Coast', manual=1))
        self.assertEqual(['show-d701'], [s['ratingKey'] for s in found])

    def test_nothing_but_wrestling(self):
        """Not by name, by TMDB's number, nor by address."""
        self.shows[704] = {
            'name': 'Quiet Town', 'external_ids': {'tvdb_id': 70},
            'overview': 'A detective wrestling with guilt.'}
        self.rows[704] = [tmdb_episode(1, 1, '2020-01-01')]
        for hints in ({'title': 'Quiet Town'}, {'title': 'x {tmdb-704}'},
                      {'title': 'x', 'guid': 'tmdb://704'},
                      {'title': 'x', 'guid': 'tvdb://70'}):
            self.assertEqual([], self.items(self.match(type=2, manual=1,
                                                       **hints)))
        for path in ('show-d704', 'show-d704/children', 'show-d704/images',
                     'season-d704-aired-1', 'ep-d704-d1x1-aired'):
            self.assertEqual(404, self.client.get(
                LIBRARY + '/' + path).status_code, path)

    def test_down(self):
        """Not an empty answer, and what was read before still counts."""
        self.broken = True
        resp = self.client.get(LIBRARY + '/season-raw-aired-34')
        self.assertEqual(503, resp.status_code)
        self.broken = False
        self.raw()
        self.broken = True
        self.setting('episodes_ttl', -1)
        self.assertEqual(4, len(self.raw()[1]))

    def test_key_switched_off(self):
        """What was read stays; a show nothing is kept of isn't 'gone'."""
        self.raw()
        before = self.raw()[1]

        def no(path, params):
            tmdb._pause['refused'] = time.time() + 300
            raise tmdb.Refused(path)
        with mock.patch.object(tmdb, '_get', no):
            self.setting('episodes_ttl', -1)
            self.assertEqual([e.get('thumb') for e in before],
                             [e.get('thumb') for e in self.raw()[1]])
            self.assertEqual(503, self.client.get(
                LIBRARY + '/show-d701').status_code)
            self.assertTrue(self.get('season-smw-aired-2'))

    def test_read_once(self):
        self.raw()
        asked = len(self.asked)
        self.raw()
        self.get('show-raw')
        self.assertEqual(asked, len(self.asked))

    def test_off_unless_switched_on(self):
        self.setting('metamirror', False)
        self.assertIsNone(tmdb.route())
        self.assertEqual(3, len(self.raw()[1]))
        self.assertEqual([], self.asked)
        self.setting('tmdb_key', 'k')
        self.assertEqual('direct', tmdb.route())
        self.setting('tmdb', False)
        self.assertIsNone(tmdb.route())


YEAR_PAGE = '''<html><script>1/1/93: x</script><article>
<h1>Smoky Mountain Wrestling – 1993 Results</h1>
<p>SMW @ Morristown, TN – High School – January 8, 1993 (500)<br/>
 The Hornet defeated Somebody Else</p>
<p>12/30/92; Greenville, SC; Memorial Auditorium (2,000)<br/>
1/9/93 – hosted by Bob Caudle &amp; Dutch Mantel; featured a promo in which
 Cornette said he defeated cancer:<br/>
 Bobby Blaze pinned Killer Kyle at 3:10 with a roll up; after the bout,
 Kyle pinned the referee<br/>
 TV Title Tournament Finals: SMW Champion Brian Lee (w/ Tammy) defeated
 Tim Horner via disqualification at the 58-second mark (1/4/93; Marion, VA)
 <br/> Team One fought Team Two to a no contest when One pinned Two<br/>
 The Hornet vs. Ghost<br/></p>
<p>1/16/93:<br/> Highlights of Lee vs. Horner<br/></p>
<p>1/17/93 Dallas<br/> A Man defeated B Man</p></article></html>'''
NITRO_PAGE = '''<article>WCW @ Atlanta, GA – Georgia Dome – January 5, 1998
<br>Dark Man defeated Other Man<br>Monday Nitro:<br>
 WCW US Champion Dallas Page defeated Chris Jericho (The Best of Nitro)<br>
WCW @ Macon, GA – Coliseum – January 6, 1998<br> C defeated D
</article>'''


class PageTest(Base):
    def test_a_year_page(self):
        found = pages.read(YEAR_PAGE)
        self.assertEqual(['1993-01-09', '1993-01-16'], sorted(found))
        card = found['1993-01-09']
        self.assertEqual(('Memorial Auditorium, Greenville, SC',
                          ['Bob Caudle', 'Dutch Mantel']),
                         (card['location'], card['hosts']))
        self.assertEqual(
            'Bobby Blaze vs. Killer Kyle; SMW Champion Brian Lee (w/ Tammy) '
            'vs. Tim Horner (TV Title Tournament Finals); Team One vs. Team '
            'Two; Ghost vs. The Hornet. Hosted by Bob Caudle and Dutch '
            'Mantel. From Memorial Auditorium, Greenville, SC.',
            cards.summary(card))
        self.assertEqual([], found['1993-01-16']['matches'])

    def test_a_page_of_events(self):
        found = pages.read(NITRO_PAGE, 'Monday Nitro')
        self.assertEqual({'1998-01-05'}, set(found))
        self.assertEqual(1, len(found['1998-01-05']['matches']))
        self.assertEqual('Georgia Dome, Atlanta, GA',
                         found['1998-01-05']['location'])

    def test_a_list_of_shows(self):
        found = pages.read(
            '<article>Mid-South Wrestling 1982 TV Listings<br>'
            'Mid-South Wrestling 1/7/82<br>~ Interviews w/ Dusty Rhodes<br>'
            '● “Dr. Death” Steve Williams vs. Art Crews<br>'
            '● Kamala vs. Mr. X (Highlights from 1/1/82)</article>')
        self.assertEqual(['1982-01-07'], list(found))
        self.assertEqual(2, len(found['1982-01-07']['matches']))

    def test_one_page_answers_for_a_season(self):
        self.sites.pages['smw-results-1993'] = YEAR_PAGE
        found, state = sources.read('smw', 2)
        self.assertEqual('ok', state)
        self.assertEqual(4, len(found['19930109']['matches']))
        # The week it didn't have comes from the recaps as before.
        self.assertTrue(found['19930102']['matches'])
        asked = len(self.sites.calls)
        sources.read('smw', 2)
        self.assertEqual(0, sum('historyofwwe' in url for url, _ in
                                self.sites.calls[asked:]))

    def test_down_is_not_empty(self):
        self.sites.down = {'pages'}
        found, state = sources.read('smw', 2)
        self.assertEqual('failed', state)
        self.assertTrue(found)  # the recaps were up
        self.sites.down = set()
        self.sites.pages['smw-results-1993'] = YEAR_PAGE
        self.assertEqual('ok', sources.read('smw', 2)[1])

    def test_switched_off(self):
        self.setting('history', False)
        self.setting('crazymax', False)
        sources.read('smw', 2)
        self.assertFalse([u for u, _ in self.sites.calls
                          if 'historyofwwe' in u or 'crazymax' in u])

    def test_every_page_address_has_its_years(self):
        for key, show in catalog.shows().items():
            for site, listed in (show.get('pages') or {}).items():
                self.assertIn(site, ('history', 'crazymax'), key)
                for name, first, last in listed:
                    self.assertTrue(1970 < first <= last < 2030, name)
                    self.assertTrue(name.format(first))


class PhotoTest(Base):
    def test_free_photos(self):
        role = people.cast({'matches': [{'sides': [
            'Jerry Lawler', 'Nobody At All']}]}, [], {}, 40)
        self.assertEqual('Jerry Lawler', role[0]['tag'])
        self.assertRegex(role[0]['thumb'], r'^https://thumb\.wikimedia\.org/'
                         r'wikipedia/commons/thumb/.+/330px-.+$')
        self.assertEqual({'tag': 'Nobody At All', 'order': 2}, role[1])

    def test_tmdbs_photo_first(self):
        guest = {'name': 'Jerry Lawler', 'as': [], 'photo': 'https://t/1.jpg'}
        card = {'matches': [{'sides': ['Jerry Lawler', 'X Y']}]}
        self.assertEqual('https://t/1.jpg',
                         people.cast(card, [guest], {}, 9)[0]['thumb'])
        guest['photo'] = ''
        self.assertIn('wikimedia',
                      people.cast(card, [guest], {}, 9)[0]['thumb'])
        self.setting('commons', False)
        self.assertNotIn('thumb', people.cast(card, [guest], {}, 9)[0])

    def test_everybody_is_credited(self):
        for names, path, licence, _ in people.free_photos():
            self.assertTrue(names and path and licence, names)
        page = self.client.get('/kayfabe/credits').get_data(as_text=True)
        self.assertEqual(len(people.free_photos()), page.count('<li>'))


class ViewTest(TmdbTest):
    """The same night on every endpoint."""

    def setUp(self):
        super(ViewTest, self).setUp()
        self.shows[4656].update({
            'tagline': 'It is Monday.', 'vote_average': 6, 'vote_count': 9})
        self.rows[4656][0].update({
            'vote_average': 7, 'vote_count': 3, 'runtime': 120,
            'guest_stars': [{'name': 'Jerry Lawler', 'character': '',
                             'profile_path': '/jerry.jpg'}]})
        self.sites.reviews['joes-wwe-raw-review-1-5-26'] = \
            WEEKLY.replace('Ann Able', 'Jerry Lawler')

    def at(self, view, path):
        return self.client.get('/kayfabe%s/library/metadata/%s' % (
            view and '/' + view, path))

    def night(self, view):
        season = self.items(self.at(
            view, 'season-raw-aired-34?includeChildren=1'))[0]
        return season['Children']['Metadata']

    def test_one_source_each(self):
        photos = {v.name: {r['tag']: r.get('thumb', '') for r in
                           self.night(v.name)[0].get('Role', [])}
                  for v in views.VIEWS}
        one = {v.name: self.night(v.name)[0] for v in views.VIEWS}
        words = {name: e.get('summary', '') for name, e in one.items()}
        card = words['411mania']
        self.assertIn('Jerry Lawler', card)
        self.assertEqual('TVmaze on one.', words['tvmaze'])
        self.assertEqual('TMDB on one.', words['tmdb'])
        self.assertEqual('TMDB on one.', words['private'])
        self.assertEqual('TVmaze on one.\n\n' + card, words['public'])
        self.assertEqual(words['public'], words[''])
        for name in ('commons', 'historyofwwe', 'crazymax',
                     'wrestlingrecaps'):
            self.assertEqual('', words[name], name)
        pictures = {name: e.get('thumb') for name, e in one.items()}
        for name in ('', 'public', 'tvmaze'):
            self.assertEqual('https://img/e3.jpg', pictures[name], name)
        for name in ('tmdb', 'private'):
            self.assertEqual(tmdb.IMAGES + '/one.jpg', pictures[name], name)
        for name in ('commons', '411mania'):
            self.assertIsNone(pictures[name], name)
        # Photos: TMDB's, Commons', or the name alone.
        for name in ('', 'tmdb', 'private'):
            self.assertIn('tmdb', photos[name]['Jerry Lawler'], name)
        for name in ('public', 'commons'):
            self.assertIn('wikimedia', photos[name]['Jerry Lawler'], name)
        self.assertEqual('', photos['411mania']['Jerry Lawler'])
        self.assertTrue(all(photos['commons'].values()))
        self.assertEqual({}, photos['tvmaze'])

    def test_nothing_of_tmdbs_in_public(self):
        for path in ('show-raw?includeChildren=1',
                     'season-raw-aired-34?includeChildren=1',
                     'show-raw/images', 'ep-raw-20260112-aired/images'):
            for view in views.VIEWS:
                text = self.at(view.name, path).get_data(as_text=True)
                if view.has('tmdb'):
                    continue
                for mark in ('image.tmdb.org', 'themoviedb', 'TMDB on',
                             'It is Monday', 'The lost one', 'duration'):
                    self.assertNotIn(mark, text, (view.name, path))

    def test_the_same_episodes_everywhere(self):
        want = [(e['index'], e['originallyAvailableAt'], e['ratingKey'])
                for e in self.night('')]
        for view in views.VIEWS:
            self.assertEqual(want, [
                (e['index'], e['originallyAvailableAt'], e['ratingKey'])
                for e in self.night(view.name)], view.name)

    def test_each_its_own_identifier(self):
        seen = set()
        for view in views.VIEWS:
            path = '/kayfabe' + (view.name and '/' + view.name)
            told = self.client.get(path).get_json()['MediaProvider']
            self.assertRegex(told['identifier'], app.IDENTIFIER_RE)
            seen.add(told['identifier'])
            item = self.items(self.at(view.name, 'show-raw'))[0]
            self.assertTrue(item['guid'].startswith(
                told['identifier'] + '://'))
        self.assertEqual(len(views.VIEWS), len(seen))

    def test_one_source_matches_what_it_has(self):
        def found(view, title):
            return self.items(self.client.post(
                '/kayfabe/%s/library/metadata/matches' % view,
                json={'type': 2, 'title': title}))
        self.assertTrue(found('historyofwwe', 'Smoky Mountain Wrestling'))
        self.assertFalse(found('crazymax', 'Smoky Mountain Wrestling'))
        self.assertTrue(found('public', 'Lost Coast Wrestling'))
        self.assertFalse(found('tvmaze', 'Lost Coast Wrestling'))
        self.assertTrue(found('tmdb', 'Lost Coast Wrestling'))

    def test_reads_only_its_own_site(self):
        self.sites.pages['smw-results-1993'] = YEAR_PAGE
        path = 'season-smw-aired-2?includeChildren=1'
        rows = self.items(self.at('historyofwwe', path)
                          )[0]['Children']['Metadata']
        self.assertEqual(['1993-01-09'], [
            r['originallyAvailableAt'] for r in rows if r.get('summary')])
        self.assertFalse([u for u, _ in self.sites.calls if 'recaps' in u])
        # ...and asks it about nights another site has already told of.
        rows = self.items(self.at('wrestlingrecaps', path)
                          )[0]['Children']['Metadata']
        self.assertIn('1993-01-09', [
            r['originallyAvailableAt'] for r in rows if r.get('summary')])
        before = len(self.sites.calls)
        self.at('tvmaze', path)
        self.assertFalse([u for u, _ in self.sites.calls[before:]
                          if 'tvmaze' not in u])


class TmdbCallTest(unittest.TestCase):
    def setUp(self):
        tmdb.clear()
        self.addCleanup(tmdb.clear)
        tmdb._local.session = mock.Mock()
        self.addCleanup(tmdb._local.__dict__.clear)
        for name, value in (('metamirror', True), ('tmdb_key', ''),
                            ('metamirror_key', 'mm_secret')):
            patch = mock.patch.object(config, name, value)
            patch.start()
            self.addCleanup(patch.stop)

    def reply(self, *args, **more):
        tmdb._local.session.get.side_effect = None
        tmdb._local.session.get.return_value = Reply(*args, **more)

    def sent(self):
        return tmdb._local.session.get.call_args

    def test_key_goes_in_a_header(self):
        self.reply({'id': 1})
        tmdb._get('/tv/1', {})
        args, more = self.sent()
        self.assertEqual('https://mmapi.sickbot.org/api/v1/tmdb/3/tv/1',
                         args[0])
        self.assertEqual('mm_secret', more['headers']['X-Api-Key'])
        self.assertNotIn('mm_secret', str(more['params']))

    def test_own_key_goes_to_tmdb(self):
        for key, where in (('abc', 'params'), ('eyJx', 'headers')):
            with mock.patch.object(config, 'tmdb_key', key):
                self.reply({'id': 1})
                tmdb._get('/tv/1', {})
            args, more = self.sent()
            self.assertEqual('https://api.themoviedb.org/3/tv/1', args[0])
            self.assertIn(key, str(more[where]))
            self.assertNotIn('X-Api-Key', more['headers'])

    def test_dropped_connection_is_tried_again(self):
        tmdb._local.session.get.side_effect = [
            tmdb.requests.ConnectionError('closed'), Reply({'id': 1})]
        self.assertEqual({'id': 1}, tmdb._get('/tv/1', {}))
        self.assertFalse(tmdb.busy_for())

    def test_told_to_wait(self):
        self.reply({}, status=429, headers={'Retry-After': '40'})
        for _ in range(2):
            with self.assertRaises(tmdb.Unavailable):
                tmdb._get('/tv/1', {})
        self.assertEqual(1, tmdb._local.session.get.call_count)
        self.assertGreater(tmdb.busy_for(), 30)

    def test_not_found_is_only_tmdbs_own(self):
        self.reply({'status_code': 34}, status=404)
        self.assertIsNone(tmdb._get('/tv/1', {}))
        self.reply('<html>', status=404)
        with self.assertRaises(tmdb.Unavailable):
            tmdb._get('/tv/1', {})

    def test_refused_key_is_tried_again(self):
        self.reply({}, status=403)
        self.assertIsNone(tmdb.show(1))
        self.reply({'id': 1, 'name': 'X'})
        self.assertIsNone(tmdb.show(1))  # not asked again yet
        later = time.time() + 301
        with mock.patch.object(tmdb.time, 'time', lambda: later):
            self.assertEqual('X', tmdb.show(1)['name'])

    def test_refused_key_goes_on_without(self):
        self.reply({}, status=401)
        self.assertIsNone(tmdb.show(1))
        self.assertTrue(tmdb.refused())
        self.assertEqual(1, tmdb._local.session.get.call_count)
        self.assertEqual([], tmdb.search('x'))

    def test_no_key_in_the_log(self):
        tmdb._local.session.get.side_effect = \
            tmdb.requests.ConnectionError('https://x/?api_key=mm_secret')
        with self.assertLogs('kayfabe_provider.tmdb') as logs:
            with self.assertRaises(tmdb.Unavailable):
                tmdb._get('/tv/1', {})
        self.assertNotIn('mm_secret', ' '.join(logs.output))


class SourceTest(Base):
    def test_read_once(self):
        for _ in range(3):
            self.client.get(LIBRARY + '/season-smw-aired-2/children')
        # The list, the recaps and TVmaze's episodes.
        self.assertEqual(4, len(self.sites.calls))

    def test_missing_review_is_remembered(self):
        sources.read('midsouth', 6)
        before = len(self.sites.calls)
        sources.read('midsouth', 6)
        self.assertEqual(before, len(self.sites.calls))

    def test_site_down_is_not_an_empty_season(self):
        """Plex drops a summary the provider stops sending."""
        self.sites.down = {'recaps'}
        self.assertEqual(503, self.client.get(
            LIBRARY + '/season-smw-aired-2/children').status_code)

    def test_site_down_later_keeps_what_there_was(self):
        self.client.get(LIBRARY + '/season-smw-aired-2/children')
        self.sites.down = {'recaps'}
        self.setting('index_ttl', -1)
        found = self.items(self.client.get(
            LIBRARY + '/season-smw-aired-2/children'))
        self.assertIn('summary', found[0])

    def test_slow_site_answers_with_dates(self):
        self.sites.delay = 0.3
        self.setting('wait', 0)
        found = self.items(self.client.get(
            LIBRARY + '/season-smw-aired-2/children'))
        self.assertNotIn('summary', found[0])
        # The reader carries on by itself.
        for _ in range(50):
            if not sources.reader.waiting():
                break
            time.sleep(0.05)
        self.assertIn('19930102', sources.season_cards('smw', 2))

    def test_a_slow_show_does_not_hold_up_the_rest(self):
        held = threading.Event()
        self.addCleanup(held.set)
        plain = self.sites.get

        def get(url, params=None):
            if '411mania' in url:
                held.wait(5)
            return plain(url, params)
        with mock.patch.object(web, 'get', get):
            sources.read('midsouth', 6, wait=0)
            found, state = sources.read('smw', 2, wait=3)
        self.assertEqual(('ok', 2), (state, len(found)))

    def test_together(self):
        """Plex asks for the same season several times at once."""
        self.sites.delay = 0.05
        threads = [threading.Thread(target=sources.read, args=('smw', 2))
                   for _ in range(8)]
        [t.start() for t in threads]
        [t.join() for t in threads]
        recaps = [c for c in self.sites.calls if 'recaps' in c[0]]
        self.assertLessEqual(len(recaps), 2)

    def test_sources_off(self):
        self.setting('recaps', False)
        self.setting('reviews_411', False)
        found = self.items(self.client.get(
            LIBRARY + '/season-midsouth-aired-6/children'))
        self.assertEqual(('January 7, 1984', None),
                         (found[0]['title'], found[0].get('summary')))
        self.assertEqual([], self.sites.calls)

    def test_titles(self):
        for title, want in (('SMW TV 5/13/1995', '1995-05-13'),
                            ('SMW TV: 5/13/1995', '1995-05-13'),
                            ('SMW TV #31 5/13/1995', '1995-05-13'),
                            ('SMW TV XIV 5/13/1995', '1995-05-13'),
                            ('SMW TV Special 5/13/1995', None),
                            ('SMW TV 13/13/1995', None), (None, None)):
            self.assertEqual(want, sources.dated_title(title, 'SMW TV'))

    def test_selftest_and_health(self):
        report = self.client.get('/kayfabe/selftest').get_json()
        self.assertEqual('ok', report['status'], report)
        self.assertEqual(1 + 1, report['steps']['season']
                         ['episodesWithACard'])
        self.assertEqual(200, self.client.get('/health').status_code)
        self.assertEqual(len(catalog.shows()), len(self.client.get('/shows').get_json()
                                 ['shows']))


class PoliteTest(unittest.TestCase):
    def setUp(self):
        web.reset()
        self.slept = []
        for target, value in ((web.time, 'sleep'),):
            patch = mock.patch.object(target, value, self.slept.append)
            patch.start()
            self.addCleanup(patch.stop)

    def session(self, *replies):
        fake = mock.Mock()
        fake.get.side_effect = list(replies)
        patch = mock.patch.object(web, '_session', lambda: fake)
        patch.start()
        self.addCleanup(patch.stop)
        return fake

    def test_waits_between_requests(self):
        self.session(Reply([]), Reply([]))
        web.get('https://a.example/1')
        web.get('https://a.example/2')
        self.assertEqual(1, len(self.slept))
        self.assertGreater(self.slept[0], 1.9)

    def test_floor(self):
        with mock.patch.dict(os.environ, {'KAYFABE_REQUEST_DELAY': '0'}):
            from kayfabe_provider import config as module
            self.assertEqual(2, module._int('KAYFABE_REQUEST_DELAY', 3,
                                            least=2))

    def test_retry_after(self):
        self.session(Reply(status=429, headers={'Retry-After': '7'}),
                     Reply([]))
        self.assertIsNotNone(web.get('https://a.example/'))
        self.assertIn(7.0, self.slept)

    def test_the_wait_is_passed_on(self):
        self.assertEqual(0, web.busy_for())
        self.session(*[Reply(status=429, headers={'Retry-After': '40'})] * 9)
        self.assertIsNone(web.get('https://a.example/'))
        self.assertIn(web.busy_for(), (40, 41))

    def test_gives_up_for_a_while(self):
        fake = self.session(*[Reply(status=503)] * 20)
        for _ in range(web.GIVE_UP_AFTER + 3):
            self.assertIsNone(web.get('https://a.example/'))
        self.assertEqual(web.GIVE_UP_AFTER * config.retries,
                         fake.get.call_count)


class MappingTest(unittest.TestCase):
    def test_clean_title(self):
        for text, want in (
                ('Smoky.Mountain.Wrestling.1992-05-30.SMW.TV.18.SDTV.mkv',
                 'Smoky Mountain Wrestling'),
                ('Mid-South.Wrestling.S04E52.Mid-South.Wrestling.172.mp4',
                 'Mid-South Wrestling'),
                ('WCW Saturday Night (1992) {tvdb-71062}',
                 'WCW Saturday Night'),
                ('USWA Challenge - 1989-08-11.mkv', 'USWA Challenge')):
            self.assertEqual(want, mapping.clean_title(text))

    def test_year(self):
        self.assertEqual(1992, mapping.hint_year({'title': 'X (1992)'}))
        self.assertIsNone(mapping.hint_year({'title': 'X'}))
        show = catalog.show('smw')
        self.assertTrue(matching.fits_year(show, 1994))
        self.assertFalse(matching.fits_year(show, 2004))

    def test_plex_orders(self):
        self.assertEqual('aired', series.from_plex_order('tmdbAiring'))
        self.assertIsNone(series.from_plex_order('tvdbAbsolute'))


if __name__ == '__main__':
    unittest.main()
