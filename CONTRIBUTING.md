# Contributing

Corrections are the most useful thing you can send. The catalog says when a
show was on, and the names come from reading other people's prose, so a wrong
date or an oddly read name is likely and easy to fix once someone points at it.

## Before opening an issue

Run the self-test with the show that's misbehaving:

```bash
curl -s "http://your-server:8084/kayfabe/selftest?q=Mid-South+Wrestling" | python3 -m json.tool
curl -s http://your-server:8084/health | python3 -m json.tool
```

Neither of them shows a key, so both are safe to paste.

Include those and your Plex version. For a wrong or missing card, give the show
and the air date. For a matching problem, set `KAYFABE_LOG_LEVEL=DEBUG` and
include the line showing the hint Plex actually sent; it is usually not the
folder name you'd expect.

[Troubleshooting](https://github.com/o51r15/Kayfabe-Provider/wiki/Troubleshooting)
covers the common cases first.

## Development setup

```bash
git clone https://github.com/o51r15/Kayfabe-Provider.git
cd Kayfabe-Provider
pip install -r requirements.txt
python3 wsgi.py               # dev server on 8084
```

Set `KAYFABE_CACHE_FILE` while you work, so a restart doesn't read the sites
all over again.

## Tests

```bash
python3 tests/test_provider.py
```

The sites are stubbed, so the tests need no network. They cover the catalog's
numbering, matching, the documents Plex gets, the recap parser, the cache, and
what happens when a site is slow or down.

If you're fixing something, add the test that would have caught it, and make
sure it fails before your fix and passes after. For a parser fix, write a short
made-up line in the same shape as the recap that broke. Please don't paste a
real recap into a test: the writing belongs to its author and doesn't go in
this repository.

Please don't add a test framework. The suite is plain `unittest` so it runs
anywhere with nothing installed.

## Things worth knowing before you change behaviour

- Never turn an upstream failure into an empty success. Plex reads an empty
  `200` as authoritative. Return `503` or `404` instead.
- One gunicorn worker, many threads. The cache and the pause between requests
  are in-process, and a second worker would be a second reader asking the same
  sites at the same time.
- Two seconds between requests to a site is the floor, whatever is configured.
- Every piece of data has to stay with its source, so the endpoints in
  `views.py` can leave it out. Nothing of TMDB's may turn up on `/kayfabe/public`.
- Only facts are kept from a recap: names, titles held, results, the place and
  the hosts. The recap's text is never stored, logged or sent.

## Pull requests

Open against `main`. CI runs the tests on every push.

Say what broke and how you reproduced it, and keep each commit to one change.
A new show in the catalog is welcome. Say where its air dates are from, and
please don't copy them out of TheTVDB: its terms don't allow passing them on.

## Scope

Professional wrestling on television, all of it. Pay-per-views and home video
are planned. Out of scope:

- Anything that isn't wrestling
- Pictures from sites that can't give them away
- Anything that writes to your Plex library or touches media files
- Provider-side authentication, until Plex's API actually supports it
