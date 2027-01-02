"""A written recap -> the facts in it: where, who hosted, who wrestled.

The recaps are somebody's writing and stay theirs. A page is read once,
these facts are taken out of it, and the text is dropped: it is not kept
in the cache and never sent to Plex.

A card is plain JSON:

    {'location': 'Memphis, TN', 'hosts': ['Jim Ross', ...],
     'matches': [{'sides': ['A', 'B & C'], 'won': 0 or None,
                  'label': 'TV Title'}]}

Wrestling Recaps has been written over fifteen years in three layouts:

    1.) Boo Bradley defeated Scott McKeever
    MATCH #1: ALAN REYNOLDS VS. THE GREAT SENSHE
    Opening Contest: Rick Casey vs. The Invader: Casey keeps ...

and 411mania writes "TV TITLE: TERRY TAYLOR (Champion) vs. KRUSHER
KRUSCHEV" on a line of its own.
"""
import html
import re

BREAK_RE = re.compile(r'<(?:br|/p|/li|/h\d|/div|/tr)\b[^>]*>', re.I)
TAG_RE = re.compile(r'<[^>]+>')

VS_RE = re.compile(r'\s+(?:vs?\.?|versus)\s+', re.I)
# "SMW Beat The Champ TV Champion" is a title, not a result.
WON_RE = re.compile(r'\s+(?:defeated|defeats|defeat|def\.|beats?'
                    r'(?!\s+the\s+champ)|pinned)\s+', re.I)
DREW_RE = re.compile(
    r'\s+(?:fought|wrestled|battled|drew(?: with)?|went to a [\w -]*?(?:draw|'
    r'contest) with)\s+', re.I)
NUMBERED_RE = re.compile(r'^\d{1,2}\s*[.)]+\s*')
MATCH_NO_RE = re.compile(r'^match\s*#?\s*\d+\s*:\s*', re.I)
# Where the list of matches stops and the writing starts.
STOP_RE = re.compile(r'^(?:angle developments|breakdown|final thoughts|'
                     r'thoughts|overall)', re.I)
# What follows the loser's name: how it ended, or what was at stake.
TAIL_RE = re.compile(
    r'\s+(?:to (?:retain|win|qualify|advance|become|a |an |unify|keep|earn)|'
    r'by (?:dis|count|dq|co\b|forfeit|submission|pin|reverse|referee|ref\b)|'
    r'via\b|following\b|when\b|after\b|'
    r'in (?:a|an|the|under|just|about|\d)\b|for the\b|'
    r'with (?:a|an|the)\b|on a\b|from [A-Z]|ended\b|at \d)', re.I)
# "WWF Tag Team Champions Money Inc." -> Money Inc.
CHAMPION_RE = re.compile(r'^.*?\bchampions?\b[:,]?\s+(?=\S)', re.I)
PAREN_RE = re.compile(r'\s*\(([^()]*)\)')
SPLIT_RE = re.compile(r'\s*(?:,|&|\band\b|\+)\s*', re.I)
# Teams with an "and" in their name, which isn't two people.
TEAM_RE = re.compile(r"\b(rock)( *(?:&|and|'?n'?) *)(roll)\b|"
                     r'\b(rough)( *(?:&|and) *)(ready)\b|'
                     r'\b(fire)( *(?:&|and) *)(flame)\b|'
                     r'\b(beauty)( *(?:&|and) *)((?:the )?beast)\b', re.I)
# "Benny Trailer in a handicap match": the kind of match, not the name.
KIND_RE = re.compile(r'\s+in an? ([\w -]{3,30}? match)\b.*$', re.I)
NICKNAME_RE = re.compile(r'\s*[“"][^”"]+[”"]\s*')
SMALL = {'of', 'the', 'and', 'vs', 'vs.', 'a', 'an', 'in', 'with', 'for'}
UPPER = {'AEW', 'TNA', 'ROH', 'NXT', 'MSK', 'PAC', 'DIY', 'FTR', 'TBS',
         'TNT', 'II', 'III', 'IV', 'TV', 'WWF', 'WWE', 'WCW', 'ECW', 'NWA', 'AWA',
         'CWA', 'USWA', 'SMW', 'UWF', 'WCCW', 'MSW', 'US', 'DDS', 'FBI',
         'BWO', 'NWO', 'RVD', 'DDP', 'TNT', 'LOD', 'JYD', 'MVP', 'TNA',
         'PYT', 'PYTS', 'PG-13', 'AC', 'TL', 'DC', 'JR', 'KC', 'BG', 'GI'}


def lines_of(markup):
    # A newline in HTML is only a space; the tags say where lines end.
    text = re.sub(r'\s+', ' ', markup or '')
    text = html.unescape(TAG_RE.sub('', BREAK_RE.sub('\n', text)))
    text = text.replace('\xa0', ' ').replace('’', "'").replace('‘', "'")
    return [re.sub(r'\s+', ' ', line).strip() for line in text.split('\n')
            if line.strip()]


# --------------------------------------------------------------------- names

def shouting(text):
    letters = [c for c in text if c.isalpha()]
    return len(letters) > 3 and \
        sum(c.isupper() for c in letters) > 0.6 * len(letters)


def _word(word, first):
    bare = word.strip('.,:()"“”')
    # "McCOY" is in capitals too.
    if any(c.islower() for c in re.sub(r'^Mc(?=[A-Z])', '', word)) or \
            not bare:
        return word
    if bare in UPPER or re.fullmatch(r'(?:[A-Z]\.)+[A-Z]?\.?', word) or \
            re.fullmatch(r"(?:[A-Z]\.)+s", word, re.I):
        return word
    low = word.lower()
    if low in SMALL and not first:
        return low

    def cap(m):
        return m.group(0).upper()
    out = re.sub(r"(?:^|(?<=[-/(“\"]))[a-z]", cap, low)
    out = re.sub(r"^(Mc|O')([a-z])", lambda m: m.group(1) + m.group(2).upper(),
                 out)
    return out


def title_case(text):
    """"KRUSHER KRUSCHEV" -> "Krusher Kruschev"; mixed case is left alone.

    A manager in brackets or a nickname in quotes is often written normally
    next to a name in capitals, so they don't count: "KAMALA (with Skandar
    Akbar)" is still shouting.
    """
    if not shouting(re.sub(r'\([^)]*\)|[“"][^”"]*[”"]', '', text)):
        return text
    words = text.split(' ')
    return ' '.join(_word(w, i == 0) for i, w in enumerate(words))


def tidy(side):
    """One side of a match as it should read in a summary."""
    side = re.sub(r'\s+', ' ', side).strip(' .,;:-–—*')
    side = re.sub(r'\s*\((?:tag team |tv |world |us |north american |'
                  r'american |southern )*champions?\)', '', side, flags=re.I)
    side = re.sub(r'\s*\((?:taped replay|clipped[^)]*|joined[^)]*|'
                  r'from [^)]*|circa[^)]*)\)', '', side, flags=re.I)
    side = re.sub(r',\s*maybe$', '', side, flags=re.I)
    side = title_case(side)
    side = re.sub(r'\s+and\s+', ' & ', side)
    side = re.sub(r'^the ', 'The ', side)
    return _dotted(side.strip(' .,;:-–—*'))


def _dotted(name):
    """Put back the full stop that belongs to the name: Magnum T.A., Jr."""
    if re.search(r'(?:\b[A-Z]\.[A-Z]|\b(?:Jr|Sr))$', name):
        return name + '.'
    return name


def people(side):
    """The names on one side: ["Magnum T.A.", "Mr. Wrestling II"].

    Managers in brackets are dropped, members in brackets replace their
    team's name, and a title in front of a name comes off.
    """
    members = []

    def bracket(found):
        inner = found.group(1).strip()
        if re.match(r'(?:w/|with\b|managed|accompanied)', inner, re.I) or \
                re.search(r'champion|match|taped|replay|clip|circa|\d{3}',
                          inner, re.I):
            return ''
        if SPLIT_RE.search(inner):
            members.append(inner)
            return '\x00'
        return ''
    text = TEAM_RE.sub(lambda m: re.sub(r'(?i) *(?:&|and) *', '\x01',
                                        m.group(0)), side)
    text = PAREN_RE.sub(bracket, text)
    out = []
    for part in re.split(r'(?:\s*,\s*(?:&|and\b)\s*|,\s*|\s+&\s+|\s+and\s+)',
                         text):
        if '\x00' in part and members:
            out += SPLIT_RE.split(members.pop(0))
            continue
        out.append(part)
    names = []
    for name in out:
        name = name.replace('\x00', '').replace('\x01', ' & ')
        name = NICKNAME_RE.sub(' ', name)
        name = re.sub(r"^\s*'[^']+'\s+(?=\S)", '', name)
        name = CHAMPION_RE.sub('', name.strip())
        name = re.sub(r'\s+w/.*$', '', name)
        name = re.sub(r'\s+', ' ', name).strip(' .,;:-–—*"“”')
        name = re.sub(r'^the (?=team of)', '', name, flags=re.I)
        # "Jr", "Sgt" and single initials aren't somebody on their own.
        if len(name) > 45 or len(re.findall(r'[^\W\d_]', name)) < 2 or \
                re.search(r"\b(?:didn't|doesn't|finish|jobbers?)\b", name,
                          re.I) or \
                name.lower() in (
                'unknown', 'partner', 'mystery partner', 'jr', 'sr',
                'opponent', 'others'):
            continue
        name = _dotted(name)
        if name[:4] == 'the ':
            name = 'The ' + name[4:]
        if name not in names:
            names.append(name)
    return names


# ------------------------------------------------------------------- matches

def _label(text):
    """"TV TITLE" in front of a match -> "TV Title"; "Opening Contest" and
    the like say nothing about it."""
    text = text.strip(' :')
    if re.search(r'title|championship|cage|street fight|no.?dq|strap|'
                 r'tournament|battle royal|tuxedo|scaffold|loser', text,
                 re.I) and len(text) <= 60 and \
            not re.match(r'non.?title', text, re.I):
        return title_case(text)
    return ''


HOLDER_RE = re.compile(r'\s*[(\[]\s*c\s*[)\]]\s*', re.I)
# "Jeff Jarrett (c) for NWA Title": what the match was for, not his name.
STAKES_RE = re.compile(
    r'\s+for (?:the |a |an )?((?:[^()]{0,45}\b)?(?:titles?|championships?|belts?|'
    r'(?:number one|#1|no\.? ?1) contender\w*))\s*(?:\(.*\))?\s*$', re.I)


# "Ann Able - Lumberjack Match".
TAGGED_RE = re.compile(r'\s*[\u2013\u2014-]+\s+((?:[^\u2013\u2014()]{0,40}\b)?'
                     r'(?:match|titles?|on the line))\s*$', re.I)


def _match(sides, won=None, label=''):
    bare = []
    for side in sides:
        side = re.sub(r'\[champions?\]\s*|\s*\*+\s*[\d/ ]*$', '',
                      HOLDER_RE.sub(' ', side), flags=re.I).strip()
        # "Kazarian/Daniels" is a team. "w/" isn't.
        side = re.sub(r'(?<=[^\W\d])(?<!\b[wW])/(?=[^\W\d])', ' & ', side)
        stakes = STAKES_RE.search(side) or TAGGED_RE.search(side)
        if stakes:
            label = label or _label(stakes.group(1))
            side = side[:stakes.start()]
        bare.append(side)
    sides = [tidy(s) for s in bare]
    if len(sides) < 2 or any(not s or len(s) > 130 for s in sides):
        return None
    out = {'sides': sides, 'won': won}
    if label:
        out['label'] = label
    return out


def from_result(line):
    """"A defeated B to retain the title" -> a match with a winner."""
    for pattern, won in ((WON_RE, 0), (DREW_RE, None)):
        found = pattern.search(line)
        if not found or found.start() > 130:
            continue
        loser = line[found.end():]
        tail = TAIL_RE.search(loser)
        if tail:
            loser = loser[:tail.start()]
        loser = re.sub(r'\s+to\s*$', '', loser)
        return _match([line[:found.start()], loser], won)
    return None


def from_versus(line, whole=False):
    """"TV TITLE: A vs. B" or "Opening Contest: A vs. B: what happened".

    `whole` says the line is only the match, so nothing after a colon has
    to be cut off.
    """
    label = ''
    # The heading comes off first: it can have a "vs." of its own, as in
    # "TITLE VS. TITLE: TED DIBIASE vs. TERRY TAYLOR".
    head = re.match(r'^([^:]{1,80}):\s*(?=\S)', line)
    if head and VS_RE.search(line[head.end():]) and \
            (not VS_RE.search(head.group(1)) or
             re.match(r'title vs', head.group(1), re.I)):
        label = _label(head.group(1))
        line = line[head.end():]
    found = VS_RE.search(line)
    if not found or found.start() > 170:
        return None
    left = line[:found.start()]
    if ':' in left:
        return None
    right = line[found.end():]
    if ':' in right:
        right = right.split(':', 1)[0]
    elif not whole:
        return None
    kind = KIND_RE.search(right)
    if kind:
        right = right[:kind.start()]
        if not re.match(r'non.?title', kind.group(1), re.I):
            label = label or (kind.group(1).title()
                              if kind.group(1).islower() else kind.group(1))
    sides = [left] + VS_RE.split(right)
    return _match(sides, None, label)


def _numbered(lines):
    """Layout one, and the "1. A vs. B" lists of the World Class recaps."""
    out, inside = [], False
    for line in lines:
        if STOP_RE.match(line):
            if inside:
                break
            continue
        if re.match(r'^matches\s*:?$', line, re.I):
            inside = True
            continue
        if not inside or not NUMBERED_RE.match(line):
            continue
        text = NUMBERED_RE.sub('', line)
        match = from_result(text) or from_versus(text, whole=True)
        if match:
            out.append(match)
    return out


def _headed(lines):
    """Layout two: "MATCH #1: A VS. B", and "MAIN EVENT: A VS. B"."""
    out, seen = [], False
    for line in lines:
        numbered = MATCH_NO_RE.match(line)
        seen = seen or bool(numbered)
        if numbered:
            line = line[numbered.end():]
        elif not (seen and re.match(r'^main event\s*:', line, re.I)):
            continue
        match = from_versus(line, whole=True)
        if match:
            out.append(match)
    return out


def _told(lines):
    """Layout three: "Opening Contest: A vs. B: what happened"."""
    out = []
    for line in lines:
        if STOP_RE.match(line):
            continue
        if len(line) < 60:
            match = from_versus(line, whole=True) \
                if VS_RE.search(line) and not line.endswith(('.', '!', '?')) \
                else None
        else:
            match = from_versus(line)
        # A sentence with "vs." in it isn't a match being introduced.
        if match and all(len(s) <= 90 and not re.search(
                r'\b(?:is|was|are|will|has|have|gets?|says?)\b', s)
                for s in match['sides']):
            out.append(match)
    return out


def _location(lines):
    for i, line in enumerate(lines[:14]):
        found = re.match(r'^from\s*:\s*(.*)$', line, re.I)
        if found:
            place = found.group(1).strip() or (
                lines[i + 1] if i + 1 < len(lines) and
                len(lines[i + 1]) < 60 and ':' not in lines[i + 1] else '')
            place = place.strip(' .*')
            return '' if place.lower() in ('n/a', 'unknown', '?') else place
    return ''


def from_recap(markup):
    """A Wrestling Recaps post -> a card."""
    lines = lines_of(markup)
    matches = _headed(lines) or _numbered(lines) or _told(lines)
    return {'location': _location(lines), 'hosts': [], 'matches': matches}


BODY_RE = re.compile(r'<div class="content">(.*?)'
                     r'(?:<!-- Legacy HTML|<!-- start new review)', re.S)
# A review without a score box at the end has neither comment.
PLAIN_BODY_RE = re.compile(r'<div class="content">(.*?)</div>', re.S)
HOSTS_RE = re.compile(r'\bhosts?\s+(?:are|is)\s+([^.!?]{5,80})[.!?]')


# The weekly reviews and live reports: one match to a line, by a dozen
# writers with habits of their own.
ORDINAL_RE = re.compile(
    r'^(?:match|bout)\s*(?:#?\s*\d+|one|two|three|four|five|six|seven|eight|'
    r'nine|ten)\s*[:.\u2013\u2014-]+\s*', re.I)
# Lines with a "vs." in them that aren't a match on this show.
ASIDE_RE = re.compile(
    r'^(?:[-\u2013\u2014\u00b7]|video\b|next (?:week|month|time)|we (?:get|see|hear|'
    r'recap|look|run|go)|recap\b|coming|tonight\b|tomorrow|this (?:week|'
    r'saturday|sunday)|last (?:week|night)|later|up next|after|before|also|'
    r'announced|results?\s*:|winners?\b|official result|rating|match rating|'
    r'tune in|preview|card\b|earlier)', re.I)
SAID_RE = re.compile(
    r"\b(?:is|was|are|were|will|has|have|had|gets?|got|says?|said|goes|went|"
    r"made|makes?|announced|confirmed|wants?|this (?:week|saturday|sunday)|"
    r"next week|should|could|would|isn't|wasn't|we'll|we|i|you|his|her|their)"
    r"\b", re.I)
RECORD_RE = re.compile(r'\s*\(\d+-\d+[^)]*\)')
WINNER_RE = re.compile(r'^(?:official result|winners?|result)\s*:\s*(.+)$', re.I)
# "Gunther b. AJ Styles - Powerbomb", in a list of results at the end.
BEAT_RE = re.compile(r'^(.{2,110}?)\s+b\.\s+(.{2,110}?)(?:\s+[\u2013\u2014-]\s+.*|'
                     r'\s+(?:via|by|when|after)\b.*)?$')


def _plain(text):
    """Without the marks that say who holds a title or what the record is,
    and with "A/B" as the team it stands for."""
    text = RECORD_RE.sub('', HOLDER_RE.sub(' ', text))
    return re.sub(r'(?<=[^\W\d])(?<!\b[wW])\s*/\s*(?=[^\W\d])', ' & ', text)


def _alone(side):
    """A side without whoever came to the ring with them."""
    side = re.sub(r'\s*\((?:w/|with )[^)]*\)', '', side, flags=re.I)
    side = re.sub(r'\s+(?:w/|with\s).*$', '', side, flags=re.I)
    side = re.sub(r'\s+for (?:the|a) .*$', '', side)
    return re.sub(r'\s*\((?:\d[^)]*|[^)]*\bdebut)\)?$', '', side)


def _same(side, names):
    """Is this side the one a "Winner:" line names?"""
    def words(text):
        return {w for w in re.findall(r"[^\W\d_']{3,}", text.casefold())
                if w not in ('the', 'and', 'via', 'pin', 'pinfall', 'shown')}
    mine, theirs = words(side), words(names)
    return len(mine & theirs) / float(len(mine) or 1)


def _settle(match, names):
    """Put the winner first, when one side is clearly the one named."""
    if match.get('won') is not None or len(match['sides']) != 2:
        return
    a, b = (_same(s, names) for s in match['sides'])
    if max(a, b) >= 0.3 and abs(a - b) >= 0.25:
        if b > a:
            match['sides'].reverse()
        match['won'] = 0


def _reviewed(lines):
    """"A vs. B" on a line of its own, or in front of a colon and the story
    of the match; "A def. B" in a list of results."""
    out = []
    for line in lines:
        text = ORDINAL_RE.sub('', re.sub(r'^\*\s*', '', line))
        told = WINNER_RE.match(text)
        if told and out:
            result = from_result(told.group(1))
            _settle(out[-1], result['sides'][0] if result else
                    re.split(r'\s+(?:via|by|won)\b|\(', told.group(1))[0])
            continue
        ended = BEAT_RE.match(text)
        if ended and not VS_RE.search(text):
            for match in out:
                if _same(match['sides'][0] + ' ' + match['sides'][-1],
                         _plain(text)) >= 0.5:
                    _settle(match, _plain(ended.group(1)))
            continue
        if ASIDE_RE.match(text):
            continue
        label = ''
        bracket = re.match(r'^\[([^\]]{3,80})\]\s*(?=\S)', text)
        if bracket:
            label, text = _label(bracket.group(1)), text[bracket.end():]
        text = _plain(text)
        match = None
        if VS_RE.search(text[:220]):
            head = re.match(r'^(.{1,90}?)(?::|\s[\u2013\u2014])\s+(?=\S)', text)
            if head and not VS_RE.search(head.group(1)) and \
                    VS_RE.search(text[head.end():head.end() + 200]):
                label = label or _label(head.group(1))
                text = text[head.end():]
            only = text.split(':', 1)[0]
            if ':' not in text and re.search(r'[.!?]$', text) and \
                    not re.search(r'\b(?:Jr|Sr|St|[A-Z])\.$', text):
                continue
            if len(only) <= 220:
                match = _match([_alone(x) for x in VS_RE.split(only)], None,
                               label)
        elif line.startswith('*') and len(text) < 220:
            head = re.match(r'^([^:]{1,60}):\s*', text)
            if head:
                label = label or _label(head.group(1))
                text = text[head.end():]
            match = from_result(text)
        if match and all(len(s) <= 120 and not SAID_RE.search(s)
                         for s in match['sides']):
            out.append(match)
    return out


def _shouted(lines):
    """The older reviews: matches are announced in capitals and everything
    else is prose, starting with a dash."""
    out = []
    for line in lines:
        if line.startswith('-') or len(line) > 220 or \
                not VS_RE.search(line) or not shouting(
                    re.sub(r'\([^)]*\)|[“"][^”"]*[”"]', '', line)):
            continue
        match = from_versus(line, whole=True)
        if match:
            out.append(match)
    return out


def _review_place(lines):
    for line in lines[:14]:
        found = re.match(r'^location\s*:\s*(.{4,80})$', line, re.I) or \
            re.match(r'^\w+ \d{1,2}(?:st|nd|rd|th)?,? \d{4}\s*\|\s*(.{4,80})$',
                     line)
        if found:
            return found.group(1).strip(' .')
    return ''


def from_411(page):
    """A 411mania review page -> a card, or None if it isn't a review."""
    body = BODY_RE.search(page or '') or PLAIN_BODY_RE.search(page or '')
    if not body:
        return None
    lines = lines_of(body.group(1))
    hosts = []
    for line in lines[:6]:
        found = HOSTS_RE.search(line)
        if found:
            hosts = [n for n in people(found.group(1))
                     if re.match(r"^[A-Z][\w.'-]+(?: [A-Z][\w.'-]+){1,2}$",
                                 n)][:3]
            break
    return {'location': _review_place(lines), 'hosts': hosts,
            'matches': _shouted(lines) or _reviewed(lines)}


# ------------------------------------------------------------------- wording

def line_for(match, spoilers=False):
    """One match in words. Without spoilers the sides go in alphabetical
    order: half the recaps name the winner first, so keeping their order
    would give it away."""
    sides = match['sides']
    if spoilers and match.get('won') is not None and len(sides) == 2:
        return '%s defeated %s' % (sides[0], sides[1])
    if not spoilers:
        sides = sorted(sides, key=lambda s: re.sub(
            r'^(?:the)\s+', '', s, flags=re.I).casefold())
    text = ' vs. '.join(sides)
    if match.get('label'):
        text += ' (%s)' % match['label']
    return text


def summary(card, spoilers=False):
    """The episode summary, or '' when the recap had no matches in it."""
    matches = [line_for(m, spoilers) for m in (card or {}).get('matches', [])]
    if not matches:
        return ''
    parts = ['; '.join(matches) + '.']
    if card.get('hosts'):
        names = card['hosts']
        parts.append('Hosted by %s.' % (
            names[0] if len(names) == 1 else
            ', '.join(names[:-1]) + ' and ' + names[-1]))
    if card.get('location'):
        parts.append('From %s.' % card['location'])
    return ' '.join(parts).replace('..', '.')


def cast(card, limit):
    """Plex Role entries: everyone who wrestled, in card order."""
    out, seen = [], set()
    for match in (card or {}).get('matches', []):
        for side in match['sides']:
            for name in people(side):
                if name.casefold() in seen or len(out) >= limit:
                    continue
                seen.add(name.casefold())
                out.append({'tag': name, 'order': len(out) + 1})
    return out
