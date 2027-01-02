"""Pages that list a show's episodes by air date, a whole year at a time.

* The History of WWE (thehistoryofwwe.com) has a page for most years of
  most WWF, WCW and ECW shows back to 1971:

      12/13/89; Huntsville, AL; Von Braun Civic Center     where it was taped
      1/6/90 - included an 'Update' segment ...:           the episode
       Koko B. Ware pinned Alan Martin at 2:25             its matches

  Where the show was live, the heading is the event instead: "WCW @
  Atlanta, GA - Georgia Dome - January 5, 1998", then "Monday Nitro:".
* CrazyMax (crazymax.org) lists what was on Mid-South and ECW:

      Mid-South Wrestling 1/6/83
      * Kamala vs. Art Crews

One request answers for a season, so these are asked first. As with the
recaps only the facts are taken: who wrestled whom, where, and who hosted.
"""
import datetime
import re

from . import cards

MONTHS = {name: n + 1 for n, name in enumerate(
    'january february march april may june july august september october '
    'november december'.split())}
DASH = r'[\u2013\u2014-]'
DAY_RE = re.compile(r'^(?:taped\s+)?(\d{1,2})/(\d{1,2})/(\d{4}|\d{2})\b'
                    r'(.*)$', re.I)
# "Mid-South Wrestling 1/6/83", with nothing after the date.
NAMED_DAY_RE = re.compile(r'^[^\d/]{3,70}?\s(\d{1,2})/(\d{1,2})/(\d{2,4})$')
EVENT_RE = re.compile(
    r'^[\w .&\'/-]{2,40} @ (.+?)\s+' + DASH + r'\s+(.+?)\s+' + DASH +
    r'\s+([A-Z][a-z]+) (\d{1,2}), (\d{4})')
HOSTS_RE = re.compile(r'\bhosted by (.+?)(?:;|:|,? (?:with|from|in|at|as|who|'
                      r'and featur|featur|includ)\b|\(|$)', re.I)
BOOTH_RE = re.compile(r'\bfeatured ([^;:]{5,80}?) on commentary', re.I)
RESULT_RE = re.compile(r'\s(?:defeated|pinned|fought|drew|wrestled|battled)\s')
BULLET_RE = re.compile(r'^[\s\u2022\u25cf*\u2013\u2014-]+')
# On the show, but not a match.
ASIDE_RE = re.compile(
    r'^(?:~|highlights?\b|promos?\b|interview|clips?\b|footage|recap|music|'
    r'video\b|history\b|ad for|other participants|order of|note|segment|'
    r'comments|hype|featured|included|following|prior|after)', re.I)
# "... (1/4/93; Beaumont, TX)": where that match was filmed.
TAPED_RE = re.compile(r'\s*\((?:[^()]*\s)?\d{1,2}/\d{1,2}/\d{2,4}\b.*$')


def _date(month, day, year):
    year = int(year)
    if year < 100:
        year += 1900 if year >= 50 else 2000
    try:
        return datetime.date(year, int(month), int(day)).isoformat()
    except ValueError:
        return None


def _place(text):
    """"Huntsville, AL; Von Braun Civic Center" -> "Von Braun Civic Center,
    Huntsville, AL"."""
    parts = [p.strip(' .:') for p in text.split(';') if p.strip(' .:')]
    if not parts or len(parts[0]) > 50:
        return ''
    venue = re.sub(r'\s*\(.*', '', parts[1]) if len(parts) > 1 else ''
    return '%s, %s' % (venue, parts[0]) if 2 < len(venue) < 60 else parts[0]


def _names(text):
    text = re.sub(r'\s*\([^)]*\)', '', text)
    names = [n.strip(" .'") for n in re.split(
        r'\s*(?:,|&|\band\b)\s*', text) if n.strip(" .'")]
    return names if names and all(
        re.match(r"^(?:[A-Z\"'][\w.'\"-]*\s?){1,5}$", n) for n in names) \
        else []


def match_of(line):
    """A match, or None. What happened in it comes after a semicolon."""
    line = BULLET_RE.sub('', line)
    if ASIDE_RE.match(line):
        return None
    line = TAPED_RE.sub('', line.split(';')[0]).strip()
    line = re.sub(r'^\(JIP\)\s*', '', line)
    line = re.sub(r'\s+(?:at|around) (?:around |about )?the \d.*$', '', line)
    line = line.replace(' defated ', ' defeated ')
    # "Tournament Finals: A defeated B"
    head = re.match(r'([^:]{3,70}):\s+(?=\S.*' + RESULT_RE.pattern + ')', line)
    if head and not RESULT_RE.search(head.group(1)):
        match = match_of(line[head.end():])
        if match:
            match.setdefault('label', head.group(1))
        return match
    told = RESULT_RE.search(line)
    versus = cards.VS_RE.search(line)
    if told and (not versus or told.start() < versus.start()):
        # "fought B to a draw when C pinned ...": the first of them counts.
        if told.group().strip() in ('defeated', 'pinned'):
            return cards.from_result(line)
        found = cards.DREW_RE.search(line)
        if not found:
            return None
        rest = re.split(r'\s+to (?:a|an)\b|\s+(?:at|when|after|in|via)\s',
                        line[found.end():])[0]
        return cards._match([line[:found.start()], rest], None)
    if versus and len(line) < 200:
        line = re.sub(r'\s*\([^()]*\b(?:title|match|highlights|from|'
                      r'come|intervene|interfere)[^()]*\)?\s*$', '', line,
                      flags=re.I)
        return cards.from_versus(line, whole=True)
    return None


def read(markup, live=''):
    """-> {air date: card}. `live` names the part of an event that was on
    television, for pages that list the events."""
    start = markup.find('<article')
    lines = cards.lines_of(re.sub(r'(?s)<(script|style)\b.*?</\1>', '',
                                  markup[max(start, 0):]))
    out, card, place, event = {}, None, '', None
    named = re.compile(r'^(?:%s)\b[^:]{0,60}:?' % live, re.I) if live else None
    for line in lines:
        found = EVENT_RE.match(line)
        if found:
            city, venue, month, day, year = found.groups()
            card = None
            event = None
            if month.lower() in MONTHS:
                event = (_date(MONTHS[month.lower()], day, year),
                         _place('%s;%s' % (city, venue)))
            continue
        if named and event and event[0] and named.match(line):
            card = out.setdefault(event[0], {
                'location': event[1], 'hosts': [], 'matches': []})
            continue
        found = DAY_RE.match(line)
        if found:
            month, day, year, rest = found.groups()
            rest = rest.strip()
            if rest.startswith(';') or line.lower().startswith('taped'):
                place, card = _place(rest.lstrip('; ')), None
                continue
            if rest and not re.match(r'(?:' + DASH + r'|:|\()', rest):
                card = None  # "1/6/84 Dallas": an arena show
                continue
        else:
            found = NAMED_DAY_RE.match(line)
            if found:
                (month, day, year), rest = found.groups(), ''
        if found:
            when = _date(month, day, year)
            if not when:
                card = None
                continue
            card = out.setdefault(when, {
                'location': place, 'hosts': [], 'matches': []})
            told = HOSTS_RE.search(rest) or BOOTH_RE.search(rest)
            if told:
                card['hosts'] = _names(told.group(1))[:4]
            continue
        if card is not None:
            match = match_of(line)
            if match:
                card['matches'].append(match)
    return out
