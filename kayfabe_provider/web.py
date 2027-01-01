"""Slow, polite GETs.

The sites behind this provider are run by a few people for love of the
thing. One request at a time to each, KAYFABE_REQUEST_DELAY seconds
apart (never under two), and a 429 or a run of errors is a reason to stop
for a while, not to try harder.
"""
import logging
import threading
import time
from urllib.parse import urlsplit

import requests

from .config import config

log = logging.getLogger(__name__)

# TVmaze is an API that allows 20 calls in 10 seconds; the rest are web
# sites that get KAYFABE_REQUEST_DELAY.
API_DELAY = 0.6
# 411mania's robots.txt asks the crawlers it names for five to ten.
REVIEWS_DELAY = 5
# After this many failures in a row a site is left alone for a while.
GIVE_UP_AFTER = 3
REST = 600

_local = threading.local()
_hosts = {}
_hosts_lock = threading.Lock()


class Host(object):
    def __init__(self):
        self.lock = threading.Lock()
        self.last = None
        self.failures = 0
        self.resting_until = 0.0
        self.busy_until = 0.0  # a 429: when it wants to be asked again
        self.calls = 0
        self.errors = 0


def host_for(url):
    name = urlsplit(url).netloc
    with _hosts_lock:
        return _hosts.setdefault(name, Host())


def reset():
    with _hosts_lock:
        _hosts.clear()


def stats():
    now = time.monotonic()
    with _hosts_lock:
        return {name: {'calls': h.calls, 'errors': h.errors,
                       'resting': h.resting_until > now}
                for name, h in _hosts.items()}


def _session():
    sess = getattr(_local, 'session', None)
    if sess is None:
        sess = requests.Session()
        sess.headers['User-Agent'] = config.user_agent
        _local.session = sess
    return sess


def _wait(resp, attempt):
    try:
        return min(max(float(resp.headers.get('Retry-After')), 1.0), 60.0)
    except (AttributeError, TypeError, ValueError):
        return min(5 * (attempt + 1), 30)


def busy_for():
    """Seconds until every site here can be asked again, or 0."""
    now = time.monotonic()
    with _hosts_lock:
        left = max([max(h.resting_until, h.busy_until) - now
                    for h in _hosts.values()] or [0])
    return int(left) + 1 if left > 0 else 0


def delay_for(url):
    if url.startswith(config.tvmaze_base):
        return API_DELAY
    if url.startswith(config.reviews_411_base):
        return max(REVIEWS_DELAY, config.request_delay)
    return config.request_delay


def get(url, params=None):
    """-> a requests.Response with any status under 500 except 429, or
    None when the site didn't give an answer (which is not a 'no')."""
    host = host_for(url)
    with host.lock:
        if host.resting_until > time.monotonic():
            return None
        for attempt in range(config.retries):
            if host.last is not None:
                pause = delay_for(url) - (time.monotonic() - host.last)
                if pause > 0:
                    time.sleep(pause)
            resp = None
            host.calls += 1
            try:
                resp = _session().get(url, params=params,
                                      timeout=config.timeout)
            except requests.RequestException as exc:
                log.warning('%s: %s', url, exc.__class__.__name__)
            host.last = time.monotonic()
            if resp is not None and resp.status_code != 429 and \
                    resp.status_code < 500:
                host.failures = 0
                return resp
            host.errors += 1
            if resp is not None and resp.status_code == 429:
                host.busy_until = time.monotonic() + _wait(resp, attempt)
            if attempt + 1 < config.retries:
                time.sleep(_wait(resp, attempt))
        host.failures += 1
        if host.failures >= GIVE_UP_AFTER:
            host.resting_until = time.monotonic() + REST
            host.failures = 0
            log.warning('%s keeps failing; leaving it alone for %d minutes',
                        urlsplit(url).netloc, REST // 60)
        return None
