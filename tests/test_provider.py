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
os.environ.pop('KAYFABE_CACHE_FILE', None)
os.environ.setdefault('KAYFABE_LOG_LEVEL', 'CRITICAL')

from kayfabe_provider import (app, cards, catalog, mapping,  # noqa: E402
                                matching, series, sources, web)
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
        self.reviews = {'1-7-1984': REVIEW}
        self.down, self.delay, self.calls = set(), 0, []

    def get(self, url, params=None):
        self.calls.append((url, params))
        if self.delay:
            time.sleep(self.delay)
        if '411mania' in url:
            if '411' in self.down:
                return None
            for day, text in self.reviews.items():
                if '-%s-review' % day in url:
                    return Reply(text, url=url)
            return Reply('<html>front page</html>',
                         url='https://411mania.com/wrestling/')
        if 'recaps' in self.down:
            return None
        if 'slug' in params:
            return Reply([{'slug': s, 'content': {'rendered': self.posts[s]}}
                          for s in params['slug'].split(',')
                          if s in self.posts])
        rows = self.titles.get(params['search'], [])
        return Reply([{'slug': s, 'title': {'rendered': t}} for t, s in rows],
                     headers={'X-WP-TotalPages': '1'})


class Base(unittest.TestCase):
    def setUp(self):
        sources._cache.clear()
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
    def test_numbered_results(self):
        card = cards.from_recap(NUMBERED)
        self.assertEqual('Knoxville, TN', card['location'])
        self.assertEqual(3, len(card['matches']))
        # "Beat The Champ" is the name of a title, not a result.
        self.assertEqual(['SMW Beat The Champ TV Champion Carl Cole',
                          'Dan Dent'], card['matches'][1]['sides'])
        self.assertEqual('SMW Tag Team Champions Fred Frost & Gus Grey',
                         card['matches'][2]['sides'][1])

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
        for markup in (NUMBERED, HEADED, TOLD):
            kept = json.dumps(cards.from_recap(markup))
            for prose in ('after a slam', 'who can say', 'running about',
                          'all odds', 'coming week'):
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

    def test_numbers_are_thetvdbs(self):
        """Spot checks against TheTVDB, which files are named from."""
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
                ('wcwsn', '1997-05-10', (6, 18)),
                ('wcwsn', '2000-01-08', (9, 1))):
            self.assertEqual(want, self.at(key, day), (key, day))

    def test_recap_a_day_out(self):
        self.assertEqual((2, 1), self.at('smw', '1993-01-03'))
        self.assertIsNone(self.at('smw', '1996-06-01'))
        self.assertIsNone(self.at('smw', 'rubbish'))

    def test_every_show_is_sound(self):
        ids = [s.get('tvdb') for s in catalog.shows().values()]
        self.assertEqual(len(ids), len(set(ids)))
        for show in catalog.shows().values():
            self.assertIsNone(catalog.check(show), show['key'])
            self.assertTrue(show.get('summary'), show['key'])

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
        self.assertEqual([{'id': 'tvdb://379299'}], found[0]['Guid'])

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
            type=2, title='Memphis Wrestling')))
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
            self.assertIn('Ann Able vs. Bob Baker', first['summary'])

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
        self.assertEqual(4, item['Children']['size'])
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


class SourceTest(Base):
    def test_read_once(self):
        for _ in range(3):
            self.client.get(LIBRARY + '/season-smw-aired-2/children')
        self.assertEqual(2, len(self.sites.calls))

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
        self.assertIn('1993-01-02', sources.season_cards('smw', 2))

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
        self.assertLessEqual(len(self.sites.calls), 2)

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
                            ('SMW TV Special 5/13/1995', None),
                            ('SMW TV 13/13/1995', None), (None, None)):
            self.assertEqual(want, sources.dated_title(title, 'SMW TV'))

    def test_selftest_and_health(self):
        report = self.client.get('/kayfabe/selftest').get_json()
        self.assertEqual('ok', report['status'], report)
        self.assertEqual(1 + 1, report['steps']['season']
                         ['episodesWithACard'])
        self.assertEqual(200, self.client.get('/health').status_code)
        self.assertEqual(11, len(self.client.get('/shows').get_json()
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
