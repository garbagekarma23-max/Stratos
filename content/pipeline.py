"""The Stratos content pipeline: turns a course outline into study content for the app.

Run it from the repository folder. On Windows, type py where this says python3.
  python3 content/pipeline.py estimate content/outlines/nsw-bus-11.yaml   what the rest of the course will cost
  python3 content/pipeline.py run content/outlines/nsw-bus-11.yaml --max-dollars 5
  python3 content/pipeline.py run-many content/outlines --max-dollars 20  several courses, sharing each batch
  python3 content/pipeline.py status content/outlines/nsw-bus-11.yaml     where each point is, with no API calls
  python3 content/pipeline.py autoreview --dry-run                         which flagged points it would clear with the fix
  python3 content/pipeline.py autoreview                                  clears them, with no API calls
  python3 content/pipeline.py recheck --dry-run                           which fixes it would check again, and the cost
  python3 content/pipeline.py recheck --max-dollars 5                     a fresh Opus check of each fix waiting for you
  python3 content/pipeline.py autoreject --dry-run                        which points it would send for a rewrite
  python3 content/pipeline.py autoreject                                  sends them, with no API calls
  python3 content/pipeline.py rebalance --dry-run                        which questions have a right option that stands out by length
  python3 content/pipeline.py rebalance --max-new-dollars 3               rewrites their wrong options to match it, and checks them
  python3 content/pipeline.py cc-write export                             Claude Code steps, with no API calls (README, step 11):
  python3 content/pipeline.py cc-write import                               rewrites written by a Claude Code session,
  python3 content/pipeline.py cc-check export (then import)                 each checked by a separate subagent,
  python3 content/pipeline.py cc-review export (then import, or --undo)     and some review list decisions
  python3 content/pipeline.py want-picture OUTLINE --point ID --at "card 1" --kind diagram --brief "..."
                                                                            asks for a picture on a cleared point
  python3 content/pipeline.py cc-picture export (then import)               Claude Code draws diagrams, finds images and
  python3 content/pipeline.py cc-picture-check export (then import)         writes charts, each checked by a fresh subagent
  python3 content/pipeline.py review                                      the review page, at http://localhost:8765
  python3 content/pipeline.py publish content/outlines/nsw-bus-11.yaml    writes the cleared points into src/
content/README.md walks through each step.

How a point goes through it:
  shortlist with no API call, every published point in every bank (any subject, state or year) is scored by the words
           it shares with the point's title and brief, lowered for another subject and for years far apart. The best
           few go to the match step. A point with none is written new, with no match request.
  match    Claude Haiku judges the point against its shortlist: reuse a bank point as it is, adapt one, or write a new
           point. Every reuse, and an adapt it is not highly sure of, goes to Claude Opus, which is not told Haiku's answer.
           One Opus is not highly sure of waits for you in the review page: reuse it, adapt it, or write a new point.
  reuse    the bank point goes into the course as it is: nothing written, checked or reviewed. A sensitive topic, an
           English course, or a bank point already in the course still comes to you, or is written new.
  adapt    the cheaper writer gets the bank point and the changes it needs for this course (terms, notation, given
           formulas, local laws or examples), and answers with only the changed parts. Both questions are always
           worded afresh. The adapted point is a new point, checked like any other.
  write    Claude writes the point: card, remember line, check question and practice question. With the cheaper
           settings, one request writes every point of a chapter. node check_content.mjs --json checks each point.
           If one fails, Claude rewrites that point on its own, once, with the problems.
  screen   only with the screened settings, which a course gets only by asking: Claude Haiku checks it first. A point
           it passes cleanly is cleared. Anything it flags or is not sure of goes on to the check.
  check    a separate call checks it. It is not told the right answer: it picks one itself, and says if another
           option could also be right, if any fact is wrong, and how sure it is.
  fix      a point the checker flagged gets a suggested fix.
  auto     only when you run autoreview: a flagged point whose problems are all wording or other, with the checker highly
           sure and a fix that passes the content check, is cleared with the fix. 1 in 10 stay for you as spot checks.
  recheck  only when you run recheck: the fix of a point still waiting for you goes to the Opus checker as a new point,
           with nothing about the first draft or its problems. If the check picks the fix's answers, finds nothing
           else right, no problems and no topic, and is highly sure, the point is cleared with the fix. 1 in 10 stay
           for you as spot checks. A sensitive topic and a point you sent back with --undo are never sent.
  autoreject only when you run autoreject: a point recheck kept for you only because the fresh check found a problem is
           rejected as you would reject it, and written again on the next run. A sensitive topic, a possible match, a
           spot check and a point rewritten twice already stay with you.
  rebalance only when you run rebalance: in a cleared point, a question whose right option is clearly the longest gets
           its three wrong options rewritten to match it in length and detail. The question and the right option never
           change. A rewrite that passes the content check and no longer has the right option clearly the longest
           goes to the course's checker (Opus) as a new point. Only if the check agrees with it on every count are the
           new options used. Otherwise the point keeps its old options.
  claude code  only when the owner runs the Claude Code steps: a Claude Code session writes the points waiting for a
           rewrite with the writer's prompt, a separate subagent checks each one with only the checker's prompt (its
           answer is kept as an Opus check is), and a reviewer decides spot checks, possible matches and clear fixes,
           leaving sensitive topics and anything it is not highly sure of. No API call, and no key.
  review   you approve it, use the fix, edit it, or reject it with a note (it is then written again).
  cleared  ready to publish. A point the checker passed is cleared at once.
Each step is one Message Batch for every point that needs it, which costs half the normal price. estimate and run
show how the points split (reuse, adapt, new, still to match) and the estimate before anything is sent. With --now, the
requests go one by one to the normal API instead: done in minutes, at the full price.

Everything is saved as it arrives, in content/work/<course id>/: state.json (the settings, the batches sent and the
money spent) and points/<point id>.json (each point's drafts, the checkers' answers, its cost and your decisions).
Running the same command again carries on from there. Nothing is sent twice unless it failed.

The API key is read from the ANTHROPIC_API_KEY environment variable and never written anywhere or printed.
"""
import argparse, copy, csv, hashlib, http.server, json, math, os, queue, random, re, secrets, shutil, subprocess, sys, threading, time, urllib.parse
from datetime import datetime, timezone
from types import SimpleNamespace as NS

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)

# ---------- settings ----------
OPUS, SONNET, HAIKU = 'claude-opus-5-5', 'claude-sonnet-5-5', 'claude-haiku-5-5'
MODEL_NAMES = {OPUS: 'Claude Opus 5.5', SONNET: 'Claude Sonnet 5.5', HAIKU: 'Claude Haiku 5.5'}
# Each step has a model, how hard it thinks (effort), and the output tokens one point is expected to use there, low
# and high, for estimates before sending. Thinking is billed as output, so effort is the main thing that sets the cost.
# The output numbers are set so the estimate matches what the first run and the cheaper trial of nsw-bus-11 cost.
# A course keeps the settings it started with (saved in its state.json). run --settings original, cheaper or screened
# changes them.
SETTINGS = {
    # The settings of the first run (nsw-bus-11): Claude Opus 5.5 at every step, and one writing request per point.
    # It cost about 3.7 cents a point with batches. Opus judges each match itself, so there is no second match check:
    # a match it is not highly sure of goes to the owner.
    'original': {
        'match': {'model': OPUS, 'effort': 'low', 'out': (500, 1500)},
        'confirm': None,
        'adapt': {'model': OPUS, 'effort': 'medium', 'out': (400, 900)},
        'write': {'model': OPUS, 'effort': 'medium', 'out': (1100, 1400)},
        'screen': None,
        'check': {'model': OPUS, 'effort': 'high', 'out': (550, 750)},
        'fix': {'model': OPUS, 'effort': 'medium', 'out': (1100, 1400)},
        'chapters': False},
    # Cheaper, for a new course: Claude Sonnet 5.5 writes a chapter at a time, and Claude Opus 5.5 checks every point
    # and writes the fixes. A trial of nsw-bus-11 matched the original's quality and flag rate at about 2 cents a point.
    'cheaper': {
        'match': {'model': HAIKU, 'effort': 'medium', 'out': (400, 1200)},
        'confirm': {'model': OPUS, 'effort': 'medium', 'out': (600, 1600)},
        'adapt': {'model': SONNET, 'effort': 'low', 'out': (300, 700)},
        'write': {'model': SONNET, 'effort': 'low', 'out': (600, 900)},
        'screen': None,
        'check': {'model': OPUS, 'effort': 'high', 'out': (550, 750)},
        'fix': {'model': OPUS, 'effort': 'medium', 'out': (1100, 1400)},
        'chapters': True},
    # Cheaper with a Claude Haiku 5.5 screen first: only the points it flags or is not sure of go to the Opus checker.
    # In the nsw-bus-11 trial Haiku sent all 20 points on, so it saved nothing. Kept for a later Haiku, only by asking
    # for it with --settings screened.
    'screened': {
        'match': {'model': HAIKU, 'effort': 'medium', 'out': (400, 1200)},
        'confirm': {'model': OPUS, 'effort': 'medium', 'out': (600, 1600)},
        'adapt': {'model': SONNET, 'effort': 'low', 'out': (300, 700)},
        'write': {'model': SONNET, 'effort': 'low', 'out': (600, 900)},
        'screen': {'model': HAIKU, 'effort': 'medium', 'out': (550, 750)},
        'check': {'model': OPUS, 'effort': 'high', 'out': (550, 750)},
        'fix': {'model': OPUS, 'effort': 'medium', 'out': (1100, 1400)},
        'chapters': True},
}
# Matching, on cheaper and screened: Claude Haiku 5.5 judges each new point against the few bank points the shortlist
# found (shortlist, below): reuse it as it is, adapt it, or write a new one. Every reuse, and an adapt it is not highly
# sure of, goes on to Claude Opus 5.5 (confirm), which is not told Haiku's answer. adapt writes only the changes an
# adapted point needs, with the cheaper writer. Haiku's matching has not been measured against Opus yet.
NEW_COURSE = 'cheaper'    # the settings a new course starts on
OLD_COURSE = 'original'   # a course whose state.json has no settings in it started before there were settings
MAX_TOKENS = {'match': 8000, 'confirm': 16000, 'adapt': 16000, 'write': 32000, 'chapter': 64000, 'screen': 32000, 'check': 32000, 'fix': 32000, 'rebalance': 16000}
# rebalance, for courses already written: the cheaper writer, Claude Sonnet 5.5, rewrites the wrong options of a question
# whose right option is clearly the longest. One request a point, in a batch.
REBALANCE = {'model': SONNET, 'effort': 'medium', 'out': (400, 900)}
# The right option is clearly the longest when it is longer than every wrong option and at least this many characters
# longer than their average. check_content.mjs uses the same rule.
LONG_MARGIN = 5
# Normal prices in US dollars per million tokens. Message Batches cost half (BATCH). A cache write costs 1.25 times the
# input price. Cache reads are counted at the normal price, to be safe.
PRICES = {OPUS: {'in': 4.00, 'out': 20.00, 'cache_read': 0.20},
          SONNET: {'in': 2.00, 'out': 10.00, 'cache_read': 0.20},
          HAIKU: {'in': 0.10, 'out': 0.50, 'cache_read': 0.01}}
BATCH = 0.5
# Shares used by the estimate: points written a second time (the content check failed), points that get a fix, and
# points the Haiku screen sends on to the Opus checker. Once a course has screened 5 points, its own share is used.
REDO_SHARE, FIX_SHARE, TO_OPUS = 0.1, (0.25, 0.35), (0.3, 0.6)
# One in 10 of the points Haiku passes goes to the Opus checker anyway, so its misses keep being measured.
SPOT_SHARE = 0.1
# autoreview: one in this many automatic decisions stays in the review list as a spot check, so the owner can see
# whether they hold up. 10 is 1 in 10. Make it bigger (20 is 1 in 20) for fewer spot checks once they keep agreeing.
AUTO_SPOT_EVERY = 10
# The kinds of checker problem autoreview may clear with the fix: wording, and other (overlap with another point, a
# remember line that splits ideas more neatly than the card, a clue that gives the answer away, a why that contradicts
# the card). fact and level always stay with the owner.
AUTO_SAFE_KINDS = ('wording', 'other')
# A problem whose explanation uses one of these words stays with the owner whatever its kind, in case the checker
# labelled a wrong fact as wording or other.
AUTO_UNSAFE_WORDS = re.compile(r'\b(incorrect\w*|wrong\w*|false\w*|inaccura\w*|not true|errors?|erroneous\w*|mistake\w*|mistaken\w*)\b', re.I)
# Saved with each automatic decision, so decisions made under older rules can be told apart.
AUTO_RULES = 1
# autoreject: a point rejected and written again this many times, by the owner or by autoreject, stays with the owner.
AUTOREJECT_MOST = 2
# --now sends 4 requests at a time, and only for a run of at most 50 points. Bigger runs use batches.
NOW_PARALLEL, NOW_MOST = 4, 50
# A batch holds at most this many requests and bytes. More are split into several batches. The API allows 100,000
# requests and 256 MB in one batch; the account's queue limit depends on its tier, so stay well under both.
BATCH_MOST, BATCH_BYTES = 5000, 100_000_000
POLL_SECONDS = int(os.environ.get('STRATOS_POLL', '60'))
TRIES = 3
KINDS = ['standard', 'english', 'maths', 'theory']
EXAMPLES = ['e-positive', 'e-ped', 'e-externality']
WAITING = ('match', 'confirm', 'adapt', 'write', 'screen', 'check', 'fix')
# Words in a brief or a draft that send a point to the Opus checker without Haiku, so a sensitive topic Haiku misses is
# still judged by Opus. A word that turns up in another sense (an economic depression) only costs a check.
SENSITIVE = re.compile(r'\b(mental (health|illness)|suicid\w*|self[- ]harm\w*|depress\w*|anxiety|eating disorders?|drugs?|'
                       r'alcohol\w*|vap(e|es|ing)|smok\w*|cannabis|sex\w*|contracept\w*|aboriginal|torres strait|first nations|'
                       r'indigenous|stolen generations?|racis\w*|violen\w*|abus\w*)\b', re.I)


# ---------- printing, and keeping the key out of it ----------
def scrub(text):
    """Text with the API key taken out, in case it ever turns up in a message."""
    key = os.environ.get('ANTHROPIC_API_KEY') or ''
    return text.replace(key, '[key]') if len(key) > 8 else text

def say(*parts):
    print(scrub(' '.join(str(p) for p in parts)), flush=True)

class Stop(Exception):
    """Stops a command with a message for the owner, and no stack trace."""

def now():
    return datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')

def money(usd):
    return 'US$' + format(usd, '.2f')

def cents(usd):
    return format(usd * 100, '.1f') + ' cents'

def many_of(n, word):
    return str(n) + ' ' + word + ('' if n == 1 else 's')


# ---------- files ----------
def read_json(path, default=None):
    if not os.path.exists(path): return default
    with open(path, encoding='utf-8') as f: return json.load(f)

def write_json(path, data):
    """Writes a file whole, through a temporary file, so a stop part way never leaves half a file."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + '.tmp'
    with open(tmp, 'w', encoding='utf-8', newline='\n') as f:
        json.dump(data, f, ensure_ascii=False, indent=1, sort_keys=False)
        f.write('\n')
    os.replace(tmp, path)

def write_text(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8', newline='\n') as f: f.write(text)

def node(args, repo):
    """Runs node with the repository as the folder, and returns what it printed."""
    try:
        out = subprocess.run(['node'] + args, cwd=repo, capture_output=True, text=True, encoding='utf-8')
    except FileNotFoundError:
        raise Stop('Node.js is not installed, or not on the PATH. See content/README.md, step 1.')
    if out.returncode != 0:
        raise Stop('node ' + ' '.join(args) + ' failed:\n' + (out.stdout + out.stderr).strip())
    return out.stdout

def dump(repo):
    """The content in src/ as it stands: the banks, the made courses, and the ids already taken (content/dump.mjs)."""
    return json.loads(node([os.path.join('content', 'dump.mjs')], repo))

def check_points(points, kind, repo, work_dir, subject=None, need_summary=False):
    """Runs check_content.mjs on some points. Returns {id: [problems]}. The subject lets through its own terms that
    share a word with a banned one, such as landscape in Geography. need_summary makes a missing summary a problem, for
    points just written or adapted: every new version gets one. Elsewhere it is only a warning, until every older point
    has one."""
    if not points: return {}
    path = os.path.join(work_dir, 'check-input.json')
    write_json(path, dict({'kind': kind, 'subject': subject, 'points': points}, **({'needSummary': True} if need_summary else {})))
    try:
        return json.loads(node(['check_content.mjs', '--json', path], repo))
    finally:
        os.remove(path)


# ---------- the outline ----------
def year_text(years):
    ys = sorted(years)
    if len(ys) == 1: return 'Year ' + str(ys[0])
    if len(ys) == 2: return 'Years ' + str(ys[0]) + ' and ' + str(ys[1])
    return 'Years ' + str(ys[0]) + ' to ' + str(ys[-1])

def level_text(course):
    """How the course names its level: "Units 1 and 2 (Year 11)" for an outline with a level line, or "Year 11"."""
    return course['level'] + ' (' + year_text(course['years']) + ')' if course.get('level') else year_text(course['years'])

def place_name(place, d, none=None):
    """A place's name: a state's, such as Victoria, or every state's for an outline that lists several ("Queensland,
    Tasmania and Northern Territory"). none for international."""
    names = d.get('placeNames') or {}
    got = [names[p] for p in (place if isinstance(place, list) else [place]) if p in names]
    return (', '.join(got[:-1]) + ' and ' + got[-1] if len(got) > 1 else got[0]) if got else none

def where_text(course):
    """Where the students are: their state or states for a state's course, or Australia."""
    name = course.get('placeName')
    return name + ', Australia' if name else 'Australia'

STOP_WORDS = {'a', 'an', 'the', 'of', 'and', 'in', 'to', 'for', 'is', 'on', 'its', 'what', 'how', 'why'}

def slug(title, most=4):
    words = [w for w in re.sub(r'[^a-z0-9]+', ' ', title.lower()).split() if w not in STOP_WORDS] or ['point']
    return '-'.join(words[:most])

def load_yaml(path):
    try:
        import yaml
    except ImportError:
        raise Stop('PyYAML is not installed. Run: py -m pip install -r content\\requirements.txt (content/README.md, step 3).')
    with open(path, encoding='utf-8') as f: text = f.read()
    return yaml, text

def read_outline(path, d):
    """Reads and checks an outline. Returns the course as a dict, with its points in order."""
    if not os.path.exists(path): raise Stop('No outline at ' + path)
    yaml, text = load_yaml(path)
    try:
        o = yaml.safe_load(text)
    except yaml.YAMLError as e:
        hint = ('\nA brief or title with a colon and a space in it needs quote marks around it, like brief: "Two kinds: goods and services."'
                if 'mapping values are not allowed' in str(e) else '')
        raise Stop('The outline is not valid YAML: ' + str(e) + hint)
    bad = []
    need = lambda k: o.get(k) if isinstance(o.get(k), str) and o.get(k).strip() else bad.append('the outline needs ' + k)
    if not isinstance(o, dict): raise Stop('The outline must start with id, subject and the other course lines.')
    for k in ['id', 'subject', 'bank', 'name', 'about', 'kind', 'note']: need(k)
    if not isinstance(o.get('place'), list): need('place')
    if bad: raise Stop('\n'.join(bad))
    if not re.fullmatch(r'[a-z0-9]+(-[a-z0-9]+)*', o['id']): bad.append('id must be lower-case letters and numbers joined by dashes, like nsw-bus-11')
    if not re.fullmatch(r'[a-z]{2,4}', o['bank']) or o['bank'] == 'e': bad.append('bank must be 2 to 4 lower-case letters, and not e (the Economics bank takes no new points)')
    years = o.get('years')
    if not isinstance(years, list) or not years or any(not isinstance(y, int) or y < 7 or y > 12 for y in years):
        bad.append('years must be a list of years from 7 to 12, like [11]. Stratos is for Years 7 to 12 only')
    level = o.get('level')
    if level is not None and (not isinstance(level, str) or not re.fullmatch(r'[A-Z][A-Za-z0-9 ]{1,29}', level)):
        bad.append('level must be a short heading in sentence case, such as Units 1 and 2, or left out for a course named by its years')
    if o['kind'] not in KINDS: bad.append('kind must be one of ' + ', '.join(KINDS))
    # place is one curriculum, or a list of states that teach the same curriculum (the Australian Curriculum in
    # Queensland, South Australia and the rest), so one outline makes one course listed under each of them.
    states = [p for p in d['places'] if p != 'international']
    if isinstance(o['place'], list):
        if len(o['place']) < 2 or len(set(o['place'])) < len(o['place']) or any(p not in states for p in o['place']):
            bad.append('place as a list must name two or more different states, from ' + ', '.join(states))
    elif o['place'] not in d['places']: bad.append('place must be one of ' + ', '.join(d['places']) + ', or a list of states')
    also = o.get('also_match') or []
    if not isinstance(also, list) or any(b not in d['banks'] for b in also): bad.append('also_match must list banks that exist: ' + ', '.join(sorted(d['banks'])))
    course = {k: o.get(k) for k in ['id', 'subject', 'bank', 'name', 'about', 'place', 'kind', 'note', 'syllabus', 'short', 'level']}
    course.update({'years': years, 'placeName': place_name(o['place'], d), 'also_match': also, 'chips': o.get('chips') or [], 'units': [], 'points': []})
    titles = set()
    for ui, u in enumerate(o.get('units') or []):
        if not isinstance(u, dict) or not u.get('title'): bad.append('unit ' + str(ui + 1) + ' needs a title'); continue
        unit = {'title': u['title'], 'chapters': []}
        for ci, c in enumerate(u.get('chapters') or []):
            where = 'unit ' + str(ui + 1) + ', chapter ' + str(ci + 1)
            if not isinstance(c, dict) or not c.get('title'): bad.append(where + ' needs a title'); continue
            ch = {'id': c.get('id'), 'title': c['title'], 'points': []}
            for p in c.get('points') or []:
                if not isinstance(p, dict) or not p.get('title'): bad.append(where + ' has a point with no title'); continue
                if p['title'] in titles: bad.append('two points are called ' + p['title'])
                titles.add(p['title'])
                reuse = p.get('reuse')
                if reuse and not any(reuse in b for b in d['banks'].values()): bad.append(p['title'] + ' reuses ' + reuse + ', which is not in any bank')
                if not reuse and not (isinstance(p.get('brief'), str) and p['brief'].strip()): bad.append(p['title'] + ' needs a brief, or reuse')
                pt = {'id': p.get('id'), 'title': p['title'], 'brief': (p.get('brief') or '').strip(), 'codes': p.get('codes') or [],
                      'reuse': reuse, 'unit': ui, 'chapter': ci}
                ch['points'].append(pt); course['points'].append(pt)
            unit['chapters'].append(ch)
        course['units'].append(unit)
    if not course['points']: bad.append('the outline has no points')
    if bad: raise Stop('The outline has problems:\n  ' + '\n  '.join(bad))
    return course

def assign_ids(path, course, d):
    """Gives every chapter and point without an id one, and writes the ids into the outline file under each title,
    keeping the rest of the file (and its comments) as it was. Ids never change after this."""
    yaml, text = load_yaml(path)
    taken_points = {i for b in d['banks'].values() for i in b} | {p['id'] for p in course['points'] if p['id']}
    taken_chapters = set(d['chapterIds']) | {c['id'] for u in course['units'] for c in u['chapters'] if c['id']}
    new = {}
    for ui, u in enumerate(course['units']):
        for ci, c in enumerate(u['chapters']):
            if not c['id']:
                cid, n = course['id'] + '-' + str(ui + 1) + '-' + str(ci + 1), 2
                while cid in taken_chapters: cid, n = course['id'] + '-' + str(ui + 1) + '-' + str(ci + 1) + '-' + str(n), n + 1
                c['id'] = cid; taken_chapters.add(cid); new[('c', ui, ci, None)] = cid
            for pi, p in enumerate(c['points']):
                if not p['id']:
                    base = course['bank'] + '-' + slug(p['title'])
                    pid, n = base, 2
                    while pid in taken_points: pid, n = base + '-' + str(n), n + 1
                    p['id'] = pid; taken_points.add(pid); new[('p', ui, ci, pi)] = pid
    for p in course['points']:
        if not re.fullmatch(course['bank'] + r'-[a-z0-9]+(-[a-z0-9]+)*', p['id']):
            raise Stop(p['title'] + ': its id ' + p['id'] + ' must start with ' + course['bank'] + '- and use lower-case words joined by dashes')
    if not new: return
    # Find where each title is in the file, then add an id line under it, from the bottom up so line numbers hold.
    root = yaml.compose(text)
    def get(node, key):
        for k, v in node.value:
            if k.value == key: return k, v
        return None, None
    # The line after a title's value: the next line for a one-line title, or the line where a longer one ends.
    after = lambda v: v.end_mark.line + (1 if v.end_mark.column > 0 else 0)
    inserts = []
    _, units = get(root, 'units')
    for ui, un in enumerate(units.value):
        _, chs = get(un, 'chapters')
        for ci, cn in enumerate(chs.value if chs else []):
            k, v = get(cn, 'title')
            if ('c', ui, ci, None) in new: inserts.append((after(v), k.start_mark.column, new[('c', ui, ci, None)]))
            _, pts = get(cn, 'points')
            for pi, pn in enumerate(pts.value if pts else []):
                k, v = get(pn, 'title')
                if ('p', ui, ci, pi) in new: inserts.append((after(v), k.start_mark.column, new[('p', ui, ci, pi)]))
    lines = text.splitlines(keepends=True)
    end = '\r\n' if '\r\n' in text else '\n'
    if lines and not lines[-1].endswith('\n'): lines[-1] += end
    for at, col, ident in sorted(inserts, reverse=True):
        lines.insert(min(at, len(lines)), ' ' * col + 'id: ' + ident + end)
    with open(path, 'w', encoding='utf-8', newline='') as f: f.write(''.join(lines))
    say('Gave', len(new), 'new ids, written into', os.path.relpath(path, REPO) if path.startswith(REPO) else path)

def outline_paths(items):
    """Outline files from a list of files and folders. A folder gives every .yaml file in it, A to Z."""
    out = []
    for it in items:
        if os.path.isdir(it): out += [os.path.join(it, f) for f in sorted(os.listdir(it)) if f.endswith(('.yaml', '.yml'))]
        else: out.append(it)
    seen, keep = set(), []
    for p in out:
        if os.path.abspath(p) not in seen: seen.add(os.path.abspath(p)); keep.append(p)
    if not keep: raise Stop('No outlines found in ' + ', '.join(items))
    return keep


# ---------- the JSON shapes Claude answers in ----------
def obj(props, required=None):
    return {'type': 'object', 'properties': props, 'required': required or list(props), 'additionalProperties': False}

STR = {'type': 'string'}
# A figure (a graph stored as data, src/06-figure.js) is written as JSON text inside the answer, or "" for none: under a card
# line (fig), under a question (fig), or one for each option (optFigs, a JSON list of four). A figure has many optional
# parts, and the API allows only 16 fields with a choice of types in a request, so the shape stays text here and the
# content check holds each figure to the format (FIG.pointProblems), as it holds the rest of the point.
QUESTION = obj({'q': STR, 'opts': {'type': 'array', 'items': STR}, 'why': STR, 'clue': STR, 'fig': STR, 'optFigs': STR})
PRACTICE = obj({'d': {'type': 'integer', 'enum': [2, 3]}, 'q': STR, 'opts': {'type': 'array', 'items': STR}, 'why': STR, 'clue': STR, 'fig': STR, 'optFigs': STR})
# pictures is the writer's list of pictures it cannot draw itself (diagrams and images), as JSON text, or "" for none:
# each says where it goes, the kind, what it shows and why. They become the point's wants, for the cc-picture step.
# summary is the point's lead line: one or two sentences, 30 words at most, on what the card covers (check_content.mjs).
POINT_SCHEMA = obj({'title': STR, 'summary': STR, 'card': {'type': 'array', 'items': obj({'label': STR, 'text': STR, 'fig': STR})}, 'remember': STR, 'a': QUESTION, 'b': PRACTICE,
                    'pictures': STR})
PICK = obj({'best': STR, 'also_right': {'type': 'array', 'items': STR}})
CHECK_SCHEMA = obj({
    'a': PICK, 'b': PICK,
    'problems': {'type': 'array', 'items': obj({'part': {'type': 'string', 'enum': ['title', 'summary', 'card', 'remember', 'a', 'b']},
                                                 'kind': {'type': 'string', 'enum': ['fact', 'wording', 'level', 'other']}, 'detail': STR})},
    'sure': {'type': 'string', 'enum': ['high', 'medium', 'low']},
    'sensitive': {'type': 'string', 'enum': ['none', 'mental-health', 'drugs', 'sexual-health', 'first-nations', 'set-text', 'other-sensitive']},
    'summary': STR})
MATCH_SCHEMA = obj({'verdict': {'type': 'string', 'enum': ['reuse', 'adapt', 'new']}, 'same': STR, 'changes': {'type': 'array', 'items': STR},
                    'sure': {'type': 'string', 'enum': ['high', 'medium', 'low']}, 'reason': STR})
# The parts of a point an adapt can change, by name. card1 is the first card line's text, card1 label its label, card1 fig
# the figure under it, as JSON text ("" takes it out). a.fig is the figure under question a, a.optFigs its options' graphs.
ADAPT_PARTS = (['title', 'summary'] + [f'card{i}' + x for i in range(1, 5) for x in ('', ' label', ' fig')] + ['remember'] +
               [k + '.' + x for k in 'ab' for x in ['q', 'opt1', 'opt2', 'opt3', 'opt4', 'why', 'clue', 'fig', 'optFigs']])
ADAPT_SCHEMA = obj({'changes': {'type': 'array', 'items': obj({'part': {'type': 'string', 'enum': ADAPT_PARTS}, 'text': STR})}})
WRONG = obj({'wrong': {'type': 'array', 'items': STR}})
SCHEMAS = {'match': MATCH_SCHEMA, 'confirm': MATCH_SCHEMA, 'adapt': ADAPT_SCHEMA, 'write': POINT_SCHEMA, 'fix': POINT_SCHEMA, 'check': CHECK_SCHEMA, 'screen': CHECK_SCHEMA}

def fig_data(text):
    """A figure written as JSON text, as data. "" is no figure (None). Text that is not JSON is kept with what went wrong,
    so the content check names it and the writer gets one more try, like any other problem."""
    if text is None or (isinstance(text, str) and not text.strip()): return None
    if not isinstance(text, str): return text
    try: return json.loads(text)
    except ValueError as e: return {'kind': 'graph', 'unreadable': str(e)}

def fig_text(fig):
    return json.dumps(fig, ensure_ascii=False) if fig is not None else ''

def to_bank(p):
    """A point as Claude writes it (card lines with labels, figures as JSON text) to the bank's shape (a label line is
    [label, text], and a card line's figure goes in cardFigs under its number, counting from 1)."""
    card = [[l['label'].strip(), l['text'].strip()] if l['label'].strip() else l['text'].strip() for l in p['card']]
    def q(x, d=False):
        out = dict(({'d': x['d']} if d else {}), q=x['q'].strip(), opts=[o.strip() for o in x['opts']], why=x['why'].strip(), clue=x['clue'].strip())
        fig, figs = fig_data(x.get('fig')), fig_data(x.get('optFigs'))
        if fig is not None: out['fig'] = fig
        if figs is not None: out['optFigs'] = figs
        return out
    # The summary goes under the title, and only when there is one: "" is none, and the content check warns about it.
    out = {'title': p['title'].strip(), **({'summary': p['summary'].strip()} if (p.get('summary') or '').strip() else {}),
           'card': card, 'remember': p['remember'].strip(), 'a': q(p['a']), 'b': q(p['b'], True)}
    figs = {str(i): fig_data(l.get('fig')) for i, l in enumerate(p['card'], 1) if fig_data(l.get('fig')) is not None}
    if figs:
        at = list(out).index('card') + 1
        out = dict(list(out.items())[:at] + [('cardFigs', figs)] + list(out.items())[at:])
    wants = fig_data(p.get('pictures'))
    if wants is not None and wants != []: out['wants'] = wants if isinstance(wants, list) or 'unreadable' not in wants else {'unreadable': wants['unreadable']}
    return out

def to_claude(p):
    """A bank point back to the shape Claude writes in."""
    figs = p.get('cardFigs') or {}
    card = [dict({'label': l[0], 'text': l[1]} if isinstance(l, list) else {'label': '', 'text': l}, fig=fig_text(figs.get(str(i))))
            for i, l in enumerate(p['card'], 1)]
    q = lambda x: dict({k: v for k, v in x.items() if k not in ('fig', 'optFigs')}, fig=fig_text(x.get('fig')), optFigs=fig_text(x.get('optFigs')))
    return {'title': p['title'], 'summary': p.get('summary', ''), 'card': card, 'remember': p['remember'], 'a': q(p['a']), 'b': q(p['b']),
            'pictures': json.dumps(p['wants'], ensure_ascii=False) if p.get('wants') else ''}

def parts(p):
    """A bank point as named parts, one a line, for an adapt request: title, card1, card1 label, ..., b.clue."""
    out = ['title: ' + p['title'], 'summary: ' + (p.get('summary') or '(none yet)')]
    figs = p.get('cardFigs') or {}
    for i, l in enumerate(p['card'], 1):
        if isinstance(l, list): out.append(f'card{i} label: ' + l[0])
        out.append(f'card{i}: ' + (l[1] if isinstance(l, list) else l))
        if figs.get(str(i)) is not None: out.append(f'card{i} fig: ' + fig_text(figs[str(i)]))
    out.append('remember: ' + p['remember'])
    for k in 'ab':
        out.append(k + '.q: ' + p[k]['q'])
        if p[k].get('fig') is not None: out.append(k + '.fig: ' + fig_text(p[k]['fig']))
        out += [k + '.opt' + str(i) + ': ' + o + (' (right)' if i == 1 else '') for i, o in enumerate(p[k]['opts'], 1)]
        if p[k].get('optFigs') is not None: out.append(k + '.optFigs: ' + fig_text(p[k]['optFigs']))
        out += [k + '.why: ' + p[k]['why'], k + '.clue: ' + p[k]['clue']]
    return out

def adapted(src, changes):
    """A bank point with an adapt's changes made: each names a part and gives its whole new text. Returns the point in
    the bank's shape and the names of the parts that changed."""
    p, done = json.loads(json.dumps(to_claude(src))), []
    for ch in changes:
        part, text = ch.get('part', ''), (ch.get('text') or '').strip()
        m = re.fullmatch(r'card([1-4])( label| fig)?', part)
        if m:
            i = int(m.group(1)) - 1
            if i == len(p['card']): p['card'].append({'label': '', 'text': '', 'fig': ''})
            if i >= len(p['card']): continue
            p['card'][i]['label' if m.group(2) == ' label' else 'fig' if m.group(2) == ' fig' else 'text'] = text
        elif re.fullmatch(r'[ab]\.opt[1-4]', part): p[part[0]]['opts'][int(part[-1]) - 1] = text
        elif re.fullmatch(r'[ab]\.(q|why|clue|fig|optFigs)', part): p[part[0]][part[2:]] = text
        elif part in ('title', 'summary', 'remember'): p[part] = text
        else: continue
        done.append(part)
    return to_bank(p), list(dict.fromkeys(done))


# ---------- prompts ----------
def prompt(name):
    with open(os.path.join(HERE, 'prompts', name), encoding='utf-8') as f: return f.read().strip()

def writer_system(course, d):
    examples = '\n\n'.join(json.dumps(to_claude(d['banks']['e'][i]), ensure_ascii=False, indent=1) for i in EXAMPLES)
    return prompt('writer.md').replace('{figures}', prompt('figures.md')).replace('{kind_rules}', prompt(os.path.join('kinds', course['kind'] + '.md'))).replace('{examples}', examples)

def context(course, pt):
    """The course, the chapter and its other points, so Claude writes this point to fit them."""
    unit = course['units'][pt['unit']]; ch = unit['chapters'][pt['chapter']]
    lines = ['Course: ' + course['subject'] + ', ' + level_text(course) + ' (' + course['about'] + ').',
             'Students: ' + year_text(course['years']) + ', in ' + where_text(course) + '.']
    if course.get('syllabus'): lines.append('Syllabus: ' + course['syllabus'] + '.')
    lines += ['Unit ' + str(pt['unit'] + 1) + ': ' + unit['title'], 'Chapter ' + str(pt['chapter'] + 1) + ': ' + ch['title'],
              'The points in this chapter, in order. Each teaches its own idea: do not teach or ask about the others in this point.']
    for i, p in enumerate(ch['points']):
        lines.append(str(i + 1) + '. ' + p['title'] + (': ' + p['brief'] if p['brief'] else ''))
    return '\n'.join(lines)

def brief(pt):
    return 'Point: ' + pt['title'] + '\nBrief: ' + pt['brief'] + ('\nSyllabus codes: ' + ', '.join(map(str, pt['codes'])) if pt['codes'] else '')

def pjson(p):
    return json.dumps(to_claude(p), ensure_ascii=False, indent=1)

def write_user(course, pt, rec, siblings=None):
    parts = [context(course, pt), '', 'Write this point.', brief(pt)]
    if siblings:
        parts += ['', 'Already written in this chapter. Do not teach their ideas or reuse their examples:'] + siblings
    if rec.get('rejected'):
        parts += ['', 'The owner rejected this earlier version:', pjson(rec['rejected'])]
    if rec.get('note'):
        parts += ['', 'The owner\'s note: ' + rec['note']]
    if rec.get('redo'):
        parts += ['', 'Your last version failed the content check. Write it again and fix these:', '- ' + '\n- '.join(rec['redo']),
                  '', 'Your last version:', pjson(rec['draft'])]
    return '\n'.join(parts)

def chapter_user(course, pts):
    parts = [context(course, pts[0]), '', 'Write these ' + str(len(pts)) + ' points from this chapter. Answer with one entry for each id below. '
             'Follow every rule above for each point, as if it were written on its own: each teaches only its own idea, and a student '
             'may meet any of them alone. Give each point its own examples and scenarios, so no two questions in the chapter feel the same.']
    for pt in pts: parts += ['', 'Id: ' + pt['id'], brief(pt)]
    return '\n'.join(parts)

def fix_user(course, pt, rec):
    return '\n'.join([context(course, pt), '', brief(pt), '', 'This point was flagged in checking. Write it again: fix every problem below, and keep everything that is right.',
                      '- ' + '\n- '.join(rec['flags']), '', 'The flagged version:', pjson(rec['draft'])])

def shuffled(pid, k, opts):
    out = list(opts)
    random.Random(pid + k).shuffle(out)
    return out

def card_md(p):
    """A point's card as lines, each with the figure under it, if any, as its data. A reader checks a graph by its data:
    src/06-figure.js has the format."""
    figs, out = p.get('cardFigs') or {}, []
    for i, l in enumerate(p['card'], 1):
        out.append('- ' + (l[0] + ': ' + l[1] if isinstance(l, list) else l))
        if figs.get(str(i)) is not None: out.append('  Figure under this line, as data: ' + fig_text(figs[str(i)]))
    return out

def q_figs(q):
    """The figure under a question, as a line, or nothing."""
    return ['Figure under the question, as data: ' + fig_text(q['fig'])] if q.get('fig') is not None else []

def check_user(course, pt, rec):
    p = rec['draft']
    card = '\n'.join(card_md(p))
    def q(k):
        x = p[k]
        # The options in a fixed random order (shuffled), each with its graph when the options are graphs, so the checker
        # picks by the graphs. The same shuffle as shuffled(), which moves the positions, never the content.
        order = shuffled(rec['id'], k, list(range(len(x['opts']))))
        figs = x.get('optFigs') if isinstance(x.get('optFigs'), list) and len(x['optFigs']) == len(x['opts']) else None
        opts = []
        for n in order:
            opts.append('- ' + x['opts'][n])
            if figs: opts.append('  Its graph, as data: ' + fig_text(figs[n]))
        lead = ['The options are graphs. Each option\'s text is its description for screen readers: check that it describes its graph.'] if figs else []
        return '\n'.join(['Question ' + k + ': ' + x['q']] + q_figs(x) + lead + opts + ['Clue: ' + x['clue']])
    return '\n'.join([context(course, pt), '', 'Check this point.', '', 'Title: ' + p['title'], 'Summary: ' + (p.get('summary') or '(none)'), 'Card:', card, 'Remember: ' + p['remember'], '', q('a'), '', q('b'),
                      '', 'The writer\'s explanations, which name the intended answers. Decide best and also_right before you read them.',
                      'Why (a): ' + p['a']['why'], 'Why (b): ' + p['b']['why']])

def used_text(d, pid):
    """Where a bank point is used: "Economics, AS (international); Business Studies, Year 12 (New South Wales)"."""
    out = []
    for u in d['used'].get(pid, []):
        level = u.get('level') or (year_text(u['years']) if u.get('years') else '')
        place = place_name(u.get('place'), d, 'international')
        out.append((u.get('subject') or u['course']) + (', ' + level if level else '') + ' (' + place + ')')
    return '; '.join(dict.fromkeys(out)) or 'no course yet'

def match_user(course, pt, cands, d):
    """The new point, its course and chapter, and each bank point it may match, in full, most likely first."""
    unit = course['units'][pt['unit']]
    lines = ['New course: ' + course['subject'] + ', ' + level_text(course) + ' (' + course['about'] + '), for students in ' + where_text(course) + '.']
    if course.get('syllabus'): lines.append('Syllabus: ' + course['syllabus'] + '.')
    lines += ['Chapter: ' + unit['chapters'][pt['chapter']]['title'], '', 'The new point:', brief(pt), '', 'Bank points that may teach the same idea, most likely first:']
    for i in cands:
        p = bank_point(d, i)
        card = card_md(p)
        q = lambda k: ['Question ' + k + ': ' + p[k]['q']] + q_figs(p[k]) + ['- ' + o + (' (right)' if n == 0 else '') for n, o in enumerate(p[k]['opts'])] + \
            (['Its options are graphs: ' + fig_text(p[k]['optFigs'])] if p[k].get('optFigs') is not None else [])
        lines += ['', 'Id: ' + i, 'Used in: ' + used_text(d, i), 'Title: ' + p['title']] + (['Summary: ' + p['summary']] if p.get('summary') else []) + ['Card:'] + card + ['Remember: ' + p['remember']] + q('a') + q('b')
    return '\n'.join(lines)

def adapter_system(course):
    return prompt('adapter.md').replace('{figures}', prompt('figures.md')).replace('{kind_rules}', prompt(os.path.join('kinds', course['kind'] + '.md')))

def adapt_user(course, pt, rec, d):
    """The bank point part by part, with the changes the match step asked for. A rewrite after the content check
    failed also gets the problems and the last version."""
    a = rec['adapt']
    parts_ = [context(course, pt), '', 'Adapt this point from the bank for this course.', brief(pt), '', 'What needs changing for this course:',
              '- ' + '\n- '.join(a['changes']), '', 'The bank point (' + a['from'] + '), part by part:'] + parts(bank_point(d, a['from']))
    if rec.get('redo'):
        parts_ += ['', 'Your last changes made a point that failed the content check. Start again from the bank point above, and fix these:',
                   '- ' + '\n- '.join(rec['redo']), '', 'Your last version:', pjson(rec['draft'])]
    return '\n'.join(parts_)

def bank_point(d, pid):
    for b in d['banks'].values():
        if pid in b: return b[pid]
    return None

def params(step, cfg, system, user, schema, max_tokens):
    s = cfg[step]
    return {'model': s['model'], 'max_tokens': max_tokens,
            'system': [{'type': 'text', 'text': system, 'cache_control': {'type': 'ephemeral'}}],
            'messages': [{'role': 'user', 'content': user}],
            'output_config': {'effort': s['effort'], 'format': {'type': 'json_schema', 'schema': schema}}}

def request(stage, course, pt, rec, d, custom_id, cfg, cands=None, siblings=None):
    """One request for one point at one step."""
    if stage in ('match', 'confirm'): system, user = prompt('matcher.md'), match_user(course, pt, cands, d)
    elif stage == 'adapt': system, user = adapter_system(course), adapt_user(course, pt, rec, d)
    elif stage in ('check', 'screen'): system, user = prompt('checker.md'), check_user(course, pt, rec)
    elif stage == 'fix': system, user = writer_system(course, d), fix_user(course, pt, rec)
    else: system, user = writer_system(course, d), write_user(course, pt, rec, siblings)
    return {'custom_id': custom_id, 'params': params(stage, cfg, system, user, SCHEMAS[stage], MAX_TOKENS[stage])}

def chapter_request(course, pts, d, custom_id, cfg):
    """One request that writes several points of a chapter at once. The answer has one entry for each point id."""
    schema = obj({pt['id']: POINT_SCHEMA for pt in pts})
    return {'custom_id': custom_id, 'params': params('write', cfg, writer_system(course, d), chapter_user(course, pts), schema, MAX_TOKENS['chapter'])}


# ---------- where each point is ----------
class Work:
    """The saved state of one course: content/work/<course id>/."""
    def __init__(self, root, cid):
        self.dir = os.path.join(root, cid)
        self.state_path = os.path.join(self.dir, 'state.json')
        self.existed = os.path.exists(self.state_path)
        self.state = read_json(self.state_path, {'batches': [], 'sending': None, 'spent': {'usd': 0, 'in': 0, 'out': 0}})
    def save(self): write_json(self.state_path, self.state)
    def point_path(self, pid): return os.path.join(self.dir, 'points', pid + '.json')
    def load(self, pid): return read_json(self.point_path(pid))
    def put(self, rec): write_json(self.point_path(rec['id']), rec)

def brief_hash(pt):
    return hashlib.sha1(json.dumps([pt['title'], pt['brief'], pt['codes'], pt['reuse']], ensure_ascii=False).encode('utf-8')).hexdigest()[:12]

def log(rec, text):
    rec.setdefault('log', []).append(now() + ' ' + text)

# ---------- finding bank points a new point could reuse, with no API calls ----------
# Every published point in every bank is looked at, in any subject. Each gets a score from the words it shares with
# the new point's title and brief, lowered for another subject and for years far apart. Only the best few above
# MATCH_MIN go to the match step, so most new points never cost a match request.
MATCH_MOST = 5      # at most this many bank points are sent with one new point
MATCH_MIN = 0.2     # a bank point scoring under this is never sent. Set from the matches made in the NSW courses.
# Subjects that share ideas, by words in the subject's name. Two subjects in one family count as the same subject.
# A subject in none of them is its own family.
SUBJECT_FAMILIES = [('maths', r'math'), ('english', r'english|literature|literacy'), ('economics', r'econom|business|accounting|commerce'),
                    ('law', r'legal|law\b'), ('history', r'histor'), ('biology', r'biolog'), ('chemistry', r'chemi'), ('physics', r'physic'),
                    ('geography', r'geograph'), ('health', r'health|physical education|movement|sport|recreation'), ('society', r'society|sociolog')]
SUBJECT_OTHER, YEARS_APART = 0.6, {0: 1.0, 1: 0.85, 2: 0.6}   # the score is multiplied by these for another subject, and years apart
MATCH_STOP = STOP_WORDS | set('''about above after again against all also am among any are as at be because been before being between both but by can
could did do does doing down during each few from further had has have having he her here hers him his i if into it itself just may me
might more most must my no nor not now only or other our out over own same she should so some such than that their theirs them then there
these they this those through too under until up very was we were when where which while who whom will with would you your one two use
used uses using way ways student students learn learns idea ideas point points'''.split())

def stem(w):
    """A word cut back to its root, roughly, so prices and pricing count as the same word."""
    for end, to in (('ational', 'ate'), ('ations', ''), ('ation', ''), ('ities', ''), ('ity', ''), ('ings', ''), ('ing', ''), ('ies', 'y'),
                    ('ied', 'y'), ('ises', 'ise'), ('ses', 's'), ('es', 'e'), ('ed', ''), ('ly', ''), ('s', '')):
        if w.endswith(end) and len(w) - len(end) >= 3: return w[:-len(end)] + to
    return w

def words(text):
    """The words of some text that say what it is about, cut back to their roots. A hyphenated word also counts as one
    word, so multi-stage matches multistage. LaTeX commands in maths, such as \\frac or \\sqrt, are not words."""
    t = re.sub(r'\\[a-zA-Z]+', ' ', text).lower().replace('’', "'")
    ws = re.findall(r'[a-z0-9]+', t) + [w.replace('-', '') for w in re.findall(r'[a-z0-9]+(?:-[a-z0-9]+)+', t)]
    return [stem(w) for w in ws if w not in MATCH_STOP and len(w) > 2]

def family(subject):
    s = (subject or '').lower()
    return next((name for name, rx in SUBJECT_FAMILIES if re.search(rx, s)), s)

def point_text(p):
    """A bank point's words for matching: the title three times, the remember line twice, then the card."""
    card = ' '.join(l[1] if isinstance(l, list) else l for l in p['card'])
    return ' '.join([p['title']] * 3 + [p['remember']] * 2 + [card])

def match_index(d):
    """Each bank point's word weights, worked out once per run: words that are rare across the banks weigh more."""
    if '_index' in d: return d['_index']
    docs = {i: words(point_text(p)) for b in d['banks'].values() for i, p in b.items()}
    seen = {}
    for ws in docs.values():
        for w in set(ws): seen[w] = seen.get(w, 0) + 1
    idf = {w: 1 + math.log(len(docs) / n) for w, n in seen.items()}
    d['_index'] = {'idf': idf, 'vec': {i: weigh(ws, idf) for i, ws in docs.items()}}
    return d['_index']

def weigh(ws, idf):
    """Word weights for some text, scaled to length 1, so long and short points compare fairly."""
    v = {}
    for w in ws: v[w] = v.get(w, 0) + idf.get(w, 1 + math.log(1000))
    n = sum(x * x for x in v.values()) ** 0.5 or 1
    return {w: x / n for w, x in v.items()}

def years_apart(years, used):
    """How many years apart a new course is from the courses that use a bank point. An international course with no
    years counts as Years 11 and 12."""
    theirs = {y for u in used for y in (u.get('years') or [11, 12])} or {11, 12}
    return min(abs(a - b) for a in years for b in theirs)

def shortlist(course, d, pt):
    """The bank points most likely to teach the same idea as a new point, best first, as [[id, score]]: at most
    MATCH_MOST, each scoring at least MATCH_MIN. A point this course already lists is left out."""
    idx = match_index(d)
    mine = {p['id'] for p in course['points']} | {p['reuse'] for p in course['points'] if p.get('reuse')}
    chapter = course['units'][pt['unit']]['chapters'][pt['chapter']]['title']
    me = weigh(words(' '.join([pt['title']] * 3 + [pt['brief']] * 2 + [chapter])), idf=idx['idf'])
    fam, near = family(course['subject']), {course['bank']} | set(course.get('also_match') or [])
    out = []
    for b, pts in d['banks'].items():
        for i in pts:
            if i in mine: continue
            used = d['used'].get(i, [])
            sim = sum(x * idx['vec'][i].get(w, 0) for w, x in me.items())
            if sim < MATCH_MIN: continue
            same = b in near or any(family(u.get('subject')) == fam for u in used)
            score = sim * (1 if same else SUBJECT_OTHER) * YEARS_APART.get(years_apart(course['years'], used), 0.4)
            if score >= MATCH_MIN: out.append([i, round(score, 3)])
    return sorted(out, key=lambda x: -x[1])[:MATCH_MOST]

def candidates(course, d, pt):
    """The ids of the bank points sent to the match step with a point."""
    return [i for i, _ in shortlist(course, d, pt)]

# What a point's record holds from its last writing and checking. A fresh start or a rejection clears these.
DRAFT_KEYS = ['draft', 'redo', 'redone', 'local', 'check', 'flags', 'sensitive', 'proposal', 'proposal_problems', 'error', 'tries', 'adapt',
              'screen', 'screen_passed', 'screen_sensitive', 'screen_missed', 'to_opus', 'alone', 'auto', 'auto_undone', 'recheck', 'recheck_tries',
              'rebalance', 'rebalance_tries', 'written_by', 'checked_by']

def rewrites(rec):
    """How many times a point has been rejected and sent to be written again, by the owner or by autoreject. A point
    rejected before this count was kept has its rejections in its log. Changing the outline starts the count again."""
    if 'rewrites' in rec: return rec['rewrites']
    n = 0
    for line in rec.get('log', []):
        if ' the outline changed' in line: n = 0
        elif ' review: rejected, to be written again' in line: n += 1
    return n

def reject(rec, rejected, note):
    """Sends a point to be written again, whoever rejected it. The writer is shown the rejected version and the note."""
    n = rewrites(rec) + 1
    for k in DRAFT_KEYS: rec.pop(k, None)
    rec.update(stage='write', note=note, rejected=rejected, rewrites=n)

def fresh(rec, course, d, pt):
    """Puts a point at its first step: reuse (named in the outline), match (the shortlist found bank points that may
    teach the same idea) or write."""
    for k in DRAFT_KEYS + ['final', 'live', 'match', 'confirm', 'matched', 'shortlist', 'reuse', 'rejected', 'note', 'cleared_by', 'rewrites', 'autoreject']:
        rec.pop(k, None)
    if pt['reuse']:
        rec.update(stage='reuse', reuse=pt['reuse'])
    elif rec.get('match_rejected'):
        rec['stage'] = 'write'
    else:
        rec['shortlist'] = shortlist(course, d, pt)
        rec['stage'] = 'match' if rec['shortlist'] else 'write'

def sync(work, course, d, trial_of=None):
    """Makes a record for each point in the outline, and starts again any point whose title or brief changed."""
    meta = {k: course[k] for k in ['id', 'subject', 'name', 'about', 'kind', 'years', 'level', 'place', 'placeName', 'syllabus', 'units']}
    if trial_of: meta.update(id=os.path.basename(work.dir), name=course['name'] + ' (trial ' + os.path.basename(work.dir) + ')', trial_of=trial_of)
    write_json(os.path.join(work.dir, 'course.json'), meta)
    for pt in course['points']:
        rec, h = work.load(pt['id']), brief_hash(pt)
        if rec is None:
            rec = {'id': pt['id'], 'title': pt['title'], 'brief': h}
            fresh(rec, course, d, pt); log(rec, 'new, ' + rec['stage']); work.put(rec)
        elif rec['brief'] != h:
            rec.update(title=pt['title'], brief=h); rec.pop('match_rejected', None)
            fresh(rec, course, d, pt); log(rec, 'the outline changed, so it starts again at ' + rec['stage']); work.put(rec)

def point_of(course, pid):
    return next(p for p in course['points'] if p['id'] == pid)

def first_writing(rec):
    """True for a point that can be written with the rest of its chapter: not a rewrite, a rejection or a retry alone."""
    return not (rec.get('redo') or rec.get('note') or rec.get('rejected') or rec.get('alone'))

def siblings(course, work, pt):
    """The chapter's points already written, as lines for a point written on its own."""
    ch = course['units'][pt['unit']]['chapters'][pt['chapter']]
    out = []
    for p in ch['points']:
        if p['id'] == pt['id']: continue
        r = work.load(p['id']) or {}
        v = r.get('final') or r.get('draft')
        if v: out.append('- ' + v['title'] + ': ' + v['remember'])
    return out

def match_cands(course, d, pt, rec):
    """The bank points a match request is sent with: the point's shortlist, made when it was added, less any point
    no longer in a bank. A record from before shortlists gets one now."""
    sl = rec.get('shortlist')
    return [i for i, _ in sl if bank_point(d, i)] if sl is not None else candidates(course, d, pt)

def next_requests(work, course, d, cfg):
    """The requests for every point that is waiting on Claude: one per point, or one per chapter for first writing."""
    out, items, groups = [], {}, {}
    nb = len(work.state['batches'])
    def one(pt, rec, stage):
        n = rec.setdefault('sent', {}).get(stage, 0)
        cid = stage[0] + '_' + hashlib.sha1((course['id'] + pt['id'] + stage + str(n) + str(nb)).encode()).hexdigest()[:24]
        sib = siblings(course, work, pt) if stage == 'write' and cfg['chapters'] else None
        out.append(request(stage, course, pt, rec, d, cid, cfg, match_cands(course, d, pt, rec) if stage in ('match', 'confirm') else None, sib))
        items[cid] = {'pid': pt['id'], 'stage': stage, 'model': cfg[stage]['model']}
    for pt in course['points']:
        rec = work.load(pt['id'])
        stage = rec['stage']
        if stage not in WAITING: continue
        if stage in ('match', 'confirm') and not match_cands(course, d, pt, rec) or stage == 'adapt' and not bank_point(d, rec['adapt']['from']):
            # The bank points it was close to have left the banks since, so it is written new.
            rec.pop('adapt', None); rec['stage'] = stage = 'write'; log(rec, 'the bank point it matched is gone, so it is written new'); work.put(rec)
        if stage == 'write' and cfg['chapters'] and first_writing(rec):
            groups.setdefault((pt['unit'], pt['chapter']), []).append((pt, rec)); continue
        one(pt, rec, stage)
    for group in groups.values():
        if len(group) == 1: one(*group[0], 'write'); continue
        pts = [pt for pt, _ in group]
        n = sum(rec.get('sent', {}).get('write', 0) for _, rec in group)
        cid = 'w_' + hashlib.sha1((course['id'] + ','.join(p['id'] for p in pts) + 'chapter' + str(n) + str(nb)).encode()).hexdigest()[:24]
        out.append(chapter_request(course, pts, d, cid, cfg))
        items[cid] = {'pids': [p['id'] for p in pts], 'stage': 'write', 'model': cfg['write']['model']}
    return out, items

def flags_for(rec, c=None):
    """What the owner sees about a checked point. concrete is False when the only flags are 'not sure' or a topic."""
    p, c, out, concrete = rec['draft'], c or rec['check'], [], False
    norm = lambda s: re.sub(r'\s+', ' ', s.strip().lower())
    for k in ['a', 'b']:
        right, best = p[k]['opts'][0], c[k]['best']
        if norm(best) != norm(right):
            out.append('Question ' + k + ': the checker picked “' + best + '”, not the writer’s answer “' + right + '”.'); concrete = True
        for o in c[k]['also_right']:
            if norm(o) != norm(best):
                out.append('Question ' + k + ': the checker says “' + o + '” could also be right.'); concrete = True
    for pr in c['problems']:
        out.append({'a': 'Question a', 'b': 'Question b'}.get(pr['part'], pr['part'].capitalize()) + ', ' + pr['kind'] + ': ' + pr['detail']); concrete = True
    for pr in rec.get('local') or []:
        out.append('Content check: ' + pr); concrete = True
    if c['sure'] == 'low': out.append('The checker was not sure of this point.')
    return out, concrete

def spot_check(pid):
    """True for about SPOT_SHARE of points, picked by the point id, so a run picks the same ones again."""
    return int(hashlib.sha1(pid.encode()).hexdigest()[:8], 16) / 0xffffffff < SPOT_SHARE

def after_write(rec, course, cfg, pt):
    """The step after writing: Haiku's screen, or straight to the Opus checker."""
    if not cfg.get('screen'): return 'check'
    if course['kind'] == 'english':
        rec['to_opus'] = 'English course'; return 'check'
    m = SENSITIVE.search(pt['title'] + ' ' + pt['brief'] + ' ' + json.dumps(rec['draft'], ensure_ascii=False))
    if m:
        rec['to_opus'] = 'the word ' + m.group(0).lower(); return 'check'
    return 'screen'

def charge(work, recs, u, item, at_now):
    """Adds what one answer cost to the course's total and, shared evenly, to each point it was for."""
    rate = rates(item.get('model', OPUS), at_now)
    get = lambda k: getattr(u, k, 0) or 0
    usd = (get('input_tokens') * rate['in'] + get('cache_creation_input_tokens') * rate['cache_write'] +
           get('cache_read_input_tokens') * rate['cache_read'] + get('output_tokens') * rate['out']) / 1e6
    s = work.state['spent']
    s['in'] += get('input_tokens') + get('cache_creation_input_tokens') + get('cache_read_input_tokens')
    s['out'] += get('output_tokens')
    s['usd'] = round(s['usd'] + usd, 4)
    for rec in recs:
        c = rec.setdefault('usd', {})
        c[item['stage']] = round(c.get(item['stage'], 0) + usd / len(recs), 5)

def answer_text(m):
    """The JSON Claude answered with, or None if it was cut off or not JSON."""
    text = next((b.text for b in m.content if getattr(b, 'type', '') == 'text'), '')
    try:
        return json.loads(text) if m.stop_reason != 'max_tokens' else None
    except ValueError:
        return None

def collect(work, course, d, batch, results, repo, cfg, at_now=False):
    """Saves what came back, and moves each point to its next step."""
    written, rebalanced, reused = {}, {}, {}
    for r in results:
        item = batch['items'].get(r.custom_id)
        if not item: continue
        if item['stage'] == 'recheck':
            recheck_collect(work, item, r, at_now); continue
        if item['stage'] == 'rebalance':
            rebalance_collect(work, item, r, at_now, rebalanced); continue
        if item['stage'] == 'rebalance-check':
            rebalance_check_collect(work, item, r, at_now); continue
        if 'pids' in item:
            collect_chapter(work, item, r, written, at_now); continue
        rec, stage = work.load(item['pid']), item['stage']
        if rec is None or rec['stage'] != stage: continue
        if stage in ('match', 'confirm'):
            match_collect(work, rec, item, r, course, d, cfg, at_now, reused); continue
        kind = r.result.type
        if kind == 'succeeded':
            m = r.result.message
            charge(work, [rec], m.usage, item, at_now)
            data = None if m.stop_reason == 'refusal' else answer_text(m)
            if stage == 'screen' and data is None:
                rec.update(stage='check', to_opus='the screen did not answer'); log(rec, 'screen: no answer, so to the check'); work.put(rec); continue
            if m.stop_reason == 'refusal' and stage == 'adapt':
                rec.pop('adapt', None); rec['stage'] = 'write'; log(rec, 'adapt: declined, so it is written new'); work.put(rec); continue
            if m.stop_reason == 'refusal':
                det = getattr(m, 'stop_details', None)
                rec.update(stage='failed', error='Claude declined to write this' + (' (' + str(det.category) + ')' if det and getattr(det, 'category', None) else '') + '. Edit it by hand, or reject it with a note to try again.')
                log(rec, stage + ': declined'); work.put(rec); continue
            if data is None:
                retry(rec, stage, 'the answer was cut off or not JSON'); work.put(rec); continue
            if stage == 'adapt':
                try:
                    p, rec['adapt']['parts'] = adapted(bank_point(d, rec['adapt']['from']), data['changes'])
                    written[rec['id']] = (p, stage)
                except (KeyError, TypeError, AttributeError, IndexError):
                    retry(rec, stage, 'the answer was not in the right shape')
            elif stage in ('write', 'fix'):
                try:
                    written[rec['id']] = (to_bank(data), stage)
                except (KeyError, TypeError, AttributeError):
                    retry(rec, stage, 'the answer was not in the right shape')
            elif stage == 'screen':
                screened(rec, data, cfg)
            else:
                checked(rec, data)
            work.put(rec)
        elif stage == 'screen':
            rec.update(stage='check', to_opus='the screen did not answer'); log(rec, 'screen: ' + kind + ', so to the check'); work.put(rec)
        elif kind == 'errored':
            err = r.result.error
            inner = getattr(err, 'error', err)
            if getattr(inner, 'type', '') == 'invalid_request_error':
                rec.update(stage='failed', error='The API refused the request: ' + str(getattr(inner, 'message', ''))); log(rec, stage + ': refused by the API')
            else:
                retry(rec, stage, 'the API had an error')
            work.put(rec)
        else:
            retry(rec, stage, 'the batch ' + kind); work.put(rec)
    # The content check, for everything written here at once.
    problems = check_points({pid: p for pid, (p, _) in written.items()}, course['kind'], repo, work.dir, course['subject'], need_summary=True)
    for pid, (p, stage) in written.items():
        rec, probs = work.load(pid), problems.get(pid, [])
        if stage != 'fix': rec.pop('written_by', None)   # written by the API this time, not by Claude Code
        if stage == 'fix':
            rec.update(stage='review', proposal=p, proposal_problems=probs); log(rec, 'fix: suggested')
        elif probs and not rec.get('redone'):
            rec.update(draft=p, redo=probs, redone=True); log(rec, stage + ': failed the content check, writing again')
        else:
            rec.update(draft=p, local=probs); rec.pop('redo', None)
            rec['stage'] = after_write(rec, course, cfg, point_of(course, pid))
            log(rec, stage + ': done' + (' (still fails the content check)' if probs else '') + (', to the screen' if rec['stage'] == 'screen' else ''))
        work.put(rec)
    if reused: reuse_finish(work, reused, course, d, repo)
    if rebalanced: rebalance_finish(work, rebalanced, course, repo)

ADAPT_ANY = 'Fit it to this course and its syllabus, as the brief describes.'

def match_collect(work, rec, item, r, course, d, cfg, at_now, reused):
    """A match answer: Haiku's first look (match), or Opus's second look (confirm), which is not told Haiku's answer.
    new, or a bank point not on the shortlist: written new. Every reuse Haiku names goes to Opus, because a reuse is
    never checked or reviewed. An adapt Haiku is not highly sure of goes to Opus too. One Opus is not highly sure of
    goes to the owner. A highly sure adapt is adapted next, and a highly sure reuse is decided in
    reuse_finish, once the content check has run on it. A match that cannot be answered is written new."""
    stage, kind = item['stage'], r.result.type
    m = r.result.message if kind == 'succeeded' else None
    if m: charge(work, [rec], m.usage, item, at_now)
    data = answer_text(m) if m and m.stop_reason != 'refusal' else None
    if not isinstance(data, dict):
        why = 'declined' if m and m.stop_reason == 'refusal' else 'the answer was cut off or not JSON' if m else 'the API had an error' if kind == 'errored' else 'the batch ' + kind
        t = rec.setdefault('tries', {}); t[stage] = t.get(stage, 0) + 1
        if why == 'declined' or t[stage] >= TRIES: rec['stage'] = 'write'; log(rec, stage + ': ' + why + ', so it is written new')
        else: log(rec, stage + ': ' + why + ', will try again')
        return work.put(rec)
    rec[stage] = dict(data, model=item.get('model'))
    # An answer from before adapt had only same and reason: a match then always went to the owner.
    verdict, same, sure = data.get('verdict') or ('reuse' if data.get('same') else 'new'), data.get('same') or '', data.get('sure') or 'medium'
    who = MODEL_NAMES.get(item.get('model'), stage)
    if verdict not in ('reuse', 'adapt') or same not in match_cands(course, d, point_of(course, rec['id']), rec):
        rec['stage'] = 'write'; log(rec, stage + ': ' + who + ' found no bank point the same, so it is written new')
    elif stage == 'match' and cfg.get('confirm') and verdict == 'reuse':
        # A reuse skips the checker and the owner, so Opus confirms every one, however sure Haiku is.
        rec['stage'] = 'confirm'; log(rec, 'match: ' + who + ' says reuse ' + same + ', so to the Opus match check, as every reuse is')
    elif sure != 'high' and stage == 'match' and cfg.get('confirm'):
        rec['stage'] = 'confirm'; log(rec, 'match: ' + who + ' may ' + verdict + ' ' + same + ', but is not highly sure, so to the Opus match check')
    elif sure != 'high':
        rec['stage'] = 'match-review'; log(rec, stage + ': ' + who + ' may ' + verdict + ' ' + same + ', but is not highly sure, so it is for you to review')
    elif verdict == 'reuse':
        reused[rec['id']] = (same, who)
    else:
        start_adapt(rec, same, data.get('changes'), who)
    work.put(rec)

def start_adapt(rec, same, changes, by):
    """Sends a point to the adapt step, with the changes the bank point needs for this course."""
    changes = [c.strip() for c in changes or [] if isinstance(c, str) and c.strip()] or [ADAPT_ANY]
    rec.update(stage='adapt', adapt={'from': same, 'changes': changes, 'by': by})
    log(rec, 'match: ' + by + ' says adapt ' + same + ' (' + many_of(len(changes), 'change') + ')')

def reuse_finish(work, reused, course, d, repo):
    """A point judged the same as a bank point takes it as it is. If another point in this course has that bank point
    already, it is written new. If the bank point fails the content check for this course (a word only another subject
    allows, or a long quote in an English course), it is adapted, with the problems as its changes. A reuse is never
    checked again, so one about a sensitive topic, or for an English course, goes to the owner, as such points always do."""
    recs = [r for r in (work.load(pt['id']) for pt in course['points']) if r]
    taken = {pt['reuse'] for pt in course['points'] if pt.get('reuse')} | {r['reuse'] for r in recs if r['stage'] == 'reuse' and r.get('reuse')}
    # Checked under its own id, so its questions are not counted as copies of themselves.
    probs = check_points({same: bank_point(d, same) for same, _ in reused.values()}, course['kind'], repo, work.dir, course['subject'])
    for pid, (same, who) in reused.items():
        rec = work.load(pid)
        if same in taken:
            rec['stage'] = 'write'; log(rec, 'match: ' + same + ' is in this course already, so it is written new')
        elif probs.get(same):
            start_adapt(rec, same, ['Fix what the content check found for this course: ' + p for p in probs[same]], 'the content check')
        elif course['kind'] == 'english' or SENSITIVE.search(json.dumps(bank_point(d, same), ensure_ascii=False) + ' ' + point_of(course, pid)['brief']):
            rec['stage'] = 'match-review'; log(rec, 'match: ' + who + ' says reuse ' + same + ', but ' + ('an English course' if course['kind'] == 'english' else 'its topic') + ' always comes to you')
        else:
            rec.update(stage='reuse', reuse=same, matched={'verdict': 'reuse', 'from': same, 'by': who, 'at': now()}); taken.add(same)
            log(rec, 'match: ' + who + ' says reuse ' + same + ', with nothing more to write, check or review')
        work.put(rec)

def collect_chapter(work, item, r, written, at_now):
    """Saves the answer to a chapter's writing request. A point that is missing or wrong is written on its own next."""
    recs = [rec for rec in (work.load(pid) for pid in item['pids']) if rec and rec['stage'] == 'write']
    if not recs: return
    kind = r.result.type
    def alone(why, count=True):
        for rec in recs:
            if count: retry(rec, 'write', why)
            if rec['stage'] == 'write':
                rec['alone'] = True; log(rec, 'write: ' + why + ' in the chapter request, so it is written on its own next')
            work.put(rec)
    if kind != 'succeeded':
        inner = getattr(getattr(r.result, 'error', None), 'error', None)
        if kind == 'errored' and getattr(inner, 'type', '') == 'invalid_request_error': return alone('the API refused it', count=False)
        for rec in recs: retry(rec, 'write', 'the API had an error' if kind == 'errored' else 'the batch ' + kind); work.put(rec)
        return
    m = r.result.message
    charge(work, recs, m.usage, item, at_now)
    if m.stop_reason == 'refusal': return alone('Claude declined', count=False)
    data = answer_text(m)
    if data is None: return alone('the answer was cut off or not JSON')
    for rec in recs:
        try:
            written[rec['id']] = (to_bank(data[rec['id']]), 'write')
        except (KeyError, TypeError, AttributeError):
            retry(rec, 'write', 'its part of the chapter answer was missing or not in the right shape')
            if rec['stage'] == 'write':
                rec['alone'] = True; log(rec, 'write: it is written on its own next')
        work.put(rec)

def screened(rec, data, cfg):
    """Haiku's answer. A clean pass is cleared. Anything else goes to the Opus checker."""
    rec['screen'] = data
    flags, _ = flags_for(rec, data)
    if data['sensitive'] != 'none': rec['screen_sensitive'] = data['sensitive']
    if not flags and data['sure'] == 'high' and data['sensitive'] == 'none':
        rec['screen_passed'] = True
        if cfg.get('trial'):
            rec.update(stage='check', to_opus='trial'); log(rec, 'screen: passed, and checked again in this trial')
        elif spot_check(rec['id']):
            rec.update(stage='check', to_opus='spot check'); log(rec, 'screen: passed, and picked for a spot check')
        else:
            rec.update(stage='cleared', final=rec['draft'], cleared_by='screen'); log(rec, 'screen: passed, cleared')
        return
    why = 'a topic' if data['sensitive'] != 'none' else 'flagged' if flags else 'not sure'
    rec.update(stage='check', to_opus=why + ' at the screen'); log(rec, 'screen: ' + why + ', so to the check')

def checked(rec, data):
    """The Opus checker's answer."""
    rec['check'] = data
    sensitive = data['sensitive'] if data['sensitive'] != 'none' else rec.get('screen_sensitive', 'none')
    rec['sensitive'] = sensitive
    rec['flags'], concrete = flags_for(rec)
    if rec.get('screen_passed') and (rec['flags'] or data['sensitive'] != 'none'): rec['screen_missed'] = True
    if not rec['flags'] and sensitive == 'none':
        rec.update(stage='cleared', final=rec['draft'], cleared_by='checker'); log(rec, 'check: passed, cleared')
    elif concrete:
        rec['stage'] = 'fix'; log(rec, 'check: flagged')
    else:
        rec['stage'] = 'review'; log(rec, 'check: for review (' + ('not sure' if data['sure'] == 'low' else sensitive) + ')')

def retry(rec, stage, why):
    t = rec.setdefault('tries', {})
    t[stage] = t.get(stage, 0) + 1
    if t[stage] >= TRIES and stage == 'adapt':
        rec.pop('adapt', None); rec['stage'] = 'write'; log(rec, 'adapt: gave up, ' + why + ', so it is written new')
    elif t[stage] >= TRIES:
        rec.update(stage='failed', error=stage + ' failed ' + str(TRIES) + ' times: ' + why + '. Reject it with a note to try again, or edit it by hand.')
        log(rec, stage + ': gave up, ' + why)
    else:
        log(rec, stage + ': ' + why + ', will try again')


# ---------- money ----------
def rates(model, at_now):
    """Dollars per million tokens for a model: the normal price with --now, half that in a batch."""
    p, share = PRICES.get(model, PRICES[OPUS]), 1 if at_now else BATCH
    return {'in': p['in'] * share, 'out': p['out'] * share, 'cache_write': p['in'] * 1.25 * share, 'cache_read': p['cache_read']}

def points_in(item):
    return len(item.get('pids') or [item.get('pid')])

def request_tokens(api, reqs, items):
    """Input tokens for each request. With a key, the API counts up to 12 of each kind for free and the rest are
    scaled from their length. Without one, about 3.5 characters a token."""
    size = [len(json.dumps(r['params'], ensure_ascii=False)) for r in reqs]
    if api is None: return [round(s / 3.5) for s in size]
    groups = {}
    for i, r in enumerate(reqs):
        it = items[r['custom_id']]
        groups.setdefault((it['stage'], 'pids' in it, r['params']['model']), []).append(i)
    out = [0] * len(reqs)
    for idx in groups.values():
        sample = idx[:12]
        counted = 0
        for i in sample:
            p = {k: v for k, v in reqs[i]['params'].items() if k != 'max_tokens'}
            try:
                counted += api.messages.count_tokens(**p).input_tokens
            except Exception as e:
                raise api_error(e)
        per_char = counted / max(1, sum(size[i] for i in sample))
        for i in idx: out[i] = round(size[i] * per_char)
    return out

def request_costs(tokens, reqs, items, cfg, at_now):
    """Low and high cost of each request, from its input tokens and the output its step is expected to use."""
    out = []
    for t, r in zip(tokens, reqs):
        it = items[r['custom_id']]
        rate, (lo, hi) = rates(r['params']['model'], at_now), cfg[it['stage']]['out']
        n = points_in(it)
        out.append(((t * rate['in'] + n * lo * rate['out']) / 1e6, (t * rate['in'] + n * hi * rate['out']) / 1e6))
    return out


# ---------- the API ----------
def client():
    """The Anthropic client. The key comes only from the ANTHROPIC_API_KEY environment variable."""
    if not os.environ.get('ANTHROPIC_API_KEY'):
        raise Stop('ANTHROPIC_API_KEY is not set in this window. See content/README.md, step 5.')
    return make_client()

def make_client():
    try:
        import anthropic
    except ImportError:
        raise Stop('The anthropic library is not installed. Run: py -m pip install -r content\\requirements.txt (content/README.md, step 3).')
    return anthropic.Anthropic(max_retries=4)

def api_error(e):
    """A plain message for an API error, with its request id, and never the key."""
    status, msg = getattr(e, 'status_code', None), str(getattr(e, 'message', '') or e)
    rid = getattr(e, 'request_id', None)
    if status == 401: text = 'The API key was not accepted. Check it, and set it again (content/README.md, step 5).'
    elif 'usage limits' in msg: text = 'A spending limit was reached, so the API stopped. Raise the limit in the Console, or wait until it resets: ' + msg
    elif status == 429: text = ('The API\'s rate limit or batch queue is full. Everything sent so far is saved. Wait a while and run the same command again'
                                ', or lower BATCH_MOST at the top of content/pipeline.py: ' + msg)
    else: text = 'The API said no' + (' (' + str(status) + ')' if status else '') + ': ' + msg
    return Stop(scrub(text + (' Request id: ' + rid if rid else '')))

def find_sent(client, sending):
    """After a stop between sending a batch and saving it: the batch, if the API has it."""
    want = sending.get('total', len(sending['items']))
    try:
        for b in client.messages.batches.list(limit=20):
            created = b.created_at if isinstance(b.created_at, str) else b.created_at.strftime('%Y-%m-%dT%H:%M:%SZ')
            total = sum(getattr(b.request_counts, k) for k in ['processing', 'succeeded', 'errored', 'canceled', 'expired'])
            if created >= sending['before'] and total == want: return b.id
    except Exception as e:
        raise api_error(e)
    return None

def now_one(api, req):
    """Sends one request to the normal Messages API and returns its answer in the same shape as a batch result."""
    try:
        with api.messages.stream(**req['params']) as s:
            m = s.get_final_message()
        return NS(custom_id=req['custom_id'], result=NS(type='succeeded', message=m))
    except Exception as e:
        status, msg = getattr(e, 'status_code', None), str(getattr(e, 'message', '') or e)
        if status in (401, 403, 429) or 'usage limits' in msg: return e
        kind = 'invalid_request_error' if status == 400 else 'api_error'
        return NS(custom_id=req['custom_id'], result=NS(type='errored', error=NS(type='error', error=NS(type=kind, message=scrub(msg)))))


# ---------- running courses ----------
class Job:
    """One course in a run: its outline, its work folder, its settings and the most it may cost."""
    def __init__(self, repo, d, course, work, cfg, name, trial_of=None):
        self.repo, self.d, self.course, self.work, self.cfg, self.settings, self.trial_of = repo, d, course, work, cfg, name, trial_of
        self.limit, self.held, self.failed, self.start = None, None, None, work.state['spent']['usd']
        self.requests = None   # what to send in each round, if not the next steps of the run (recheck sends its own)
    @property
    def label(self): return self.course['name'] + (', trial ' + os.path.basename(self.work.dir) if self.trial_of else '')

def work_root(args, repo):
    return args.work or os.path.join(repo, 'content', 'work')

def setup(args, outline=None, as_name=None, wanted=None, repo=None, d=None):
    """Reads an outline, gives it ids, and makes its work folder and records. Returns a Job."""
    repo = repo or args.repo or REPO
    d = d or dump(repo)
    outline = outline or args.outline
    course = read_outline(outline, d)
    assign_ids(outline, course, d)
    root = work_root(args, repo)
    trial_of = None
    if as_name:
        if not re.fullmatch(r'[a-z0-9]+(-[a-z0-9]+)*', as_name) or as_name == course['id']:
            raise Stop('--as needs a new name for the trial, in lower-case words joined by dashes, such as ' + course['id'] + '-cheaper')
        trial_of = course['id']
    work = Work(root, as_name or course['id'])
    if work.existed and work.state.get('trial_of') != trial_of:
        raise Stop(('content/work/' + as_name + ' is ' + ('a trial of ' + work.state['trial_of'] if work.state.get('trial_of') else 'a course of its own') +
                    '. Pick another name for --as.') if as_name else ('content/work/' + course['id'] + ' is a trial. Run it with --as ' + course['id'] + '.'))
    saved = work.state.get('settings') or (OLD_COURSE if work.existed else None)
    name = wanted or saved or NEW_COURSE
    if name not in SETTINGS: raise Stop('--settings must be one of ' + ', '.join(SETTINGS))
    cfg = dict(SETTINGS[name], trial=bool(trial_of))
    sync(work, course, d, trial_of)
    job = Job(repo, d, course, work, cfg, name, trial_of)
    job.saved = saved
    return job

def counts(work, course):
    c = {}
    for pt in course['points']:
        s = work.load(pt['id'])['stage']
        c[s] = c.get(s, 0) + 1
    return c

STAGE_WORDS = {'match': 'waiting to be matched', 'confirm': 'waiting for the Opus match check', 'adapt': 'waiting to be adapted from a bank point',
               'match-review': 'a possible match, for you to review', 'write': 'waiting to be written',
               'screen': 'waiting for the Haiku screen', 'check': 'waiting to be checked', 'fix': 'waiting for a fix', 'review': 'for you to review',
               'failed': 'could not be written, for you to review', 'cleared': 'cleared', 'reuse': 'reusing a bank point',
               'cc-check': 'waiting for the Claude Code check'}

def split(work, course):
    """How a course's points divide: reused as they are (named in the outline, or matched), adapted from a bank point,
    and new, and the points still being matched."""
    c = {'outline': 0, 'reuse': 0, 'adapt': 0, 'new': 0, 'match': 0, 'confirm': 0, 'review': 0, 'looked': 0}
    for pt in course['points']:
        rec = work.load(pt['id'])
        if pt.get('reuse'): c['outline'] += 1
        elif rec['stage'] == 'reuse': c['reuse'] += 1
        elif rec.get('adapt'): c['adapt'] += 1
        elif rec['stage'] in ('match', 'confirm'): c[rec['stage']] += 1; c['looked'] += len(rec.get('shortlist') or [])
        elif rec['stage'] == 'match-review': c['review'] += 1
        else: c['new'] += 1
    return c

def split_line(c):
    """The split in words, such as: Reuse 3 (1 named in the outline), adapt 2, new 40. Still to match: 5."""
    out = ('Reuse ' + str(c['reuse'] + c['outline']) + (' (' + str(c['outline']) + ' named in the outline)' if c['outline'] else '') +
           ', adapt ' + str(c['adapt']) + ', new ' + str(c['new']) + '.')
    if c['match']: out += ' Still to match: ' + str(c['match']) + ', against ' + many_of(c['looked'], 'bank point') + ' the shortlist found.'
    if c['confirm']: out += ' Waiting for the Opus match check: ' + str(c['confirm']) + '.'
    if c['review']: out += ' Possible matches for you to review: ' + str(c['review']) + '.'
    return out

def stats(work, points):
    """The numbers after a run: what was written and checked, flagged, sent to the Opus checker, and what it cost."""
    recs = [r for r in (work.load(p['id']) for p in points) if r]
    written = [r for r in recs if r['stage'] != 'reuse' and (r.get('draft') or r.get('final'))]
    checked = [r for r in written if r.get('check') or r.get('screen') or r.get('cleared_by') in ('checker', 'screen')]
    opus = [r for r in written if r.get('check') and r.get('checked_by') != 'claude-code']
    flagged = [r for r in checked if r.get('flags') or (r.get('sensitive') or 'none') != 'none' or r['stage'] in ('fix', 'review') or
               r.get('cleared_by') in ('owner', 'auto', 'recheck', 'claude-code')]
    why = {}
    for r in opus:
        k = r.get('to_opus') or 'every point'
        k = 'flagged or not sure at the Haiku screen' if k.endswith('at the screen') or k == 'the screen did not answer' else \
            'by topic' if k == 'English course' or k.startswith('the word ') else 'checked again in the trial' if k == 'trial' else k
        why[k] = why.get(k, 0) + 1
    passed = [r for r in written if r.get('screen_passed')]
    trial_checks = sum((r.get('usd') or {}).get('check', 0) for r in written if r.get('to_opus') == 'trial')
    return {'usd': work.state['spent']['usd'], 'written': len(written), 'checked': len(checked), 'opus': len(opus), 'flagged': len(flagged), 'why': why,
            'passed': len(passed), 'missed': len([r for r in passed if r.get('screen_missed')]), 'trialChecks': round(trial_checks, 4),
            'pointUsd': {r['id']: round(sum((r.get('usd') or {}).values()), 4) for r in written if r.get('usd')}}

def share(n, of):
    return str(n) + ' of ' + str(of) + ' points checked' + (' (' + str(round(100 * n / of)) + '%)' if of else '')

def summary(job, after_run=True, stages=True):
    """Prints where each point is and the numbers for one course, after a run or for status."""
    s, w = stats(job.work, job.course['points']), job.work
    say(job.label + ' (' + job.settings + ' settings)' + (':' if stages else ''))
    if stages:
        for st, n in counts(w, job.course).items(): say('  ' + str(n), STAGE_WORDS[st])
    say('  ' + split_line(split(w, job.course)))
    say('  ' + ('This run: ' + money(s['usd'] - job.start) + '. ' if after_run else '') + 'The course so far: ' + money(s['usd']) +
        (', ' + cents(s['usd'] / s['written']) + ' for each of ' + str(s['written']) + ' points written.' if s['written'] else '.'))
    if s['checked']:
        say('  Flagged for you: ' + share(s['flagged'], s['checked']) + '.')
        say('  Sent to the Opus checker: ' + share(s['opus'], s['checked']) +
            (': ' + ', '.join(str(n) + ' ' + k for k, n in sorted(s['why'].items(), key=lambda x: -x[1])) if job.cfg.get('screen') and s['why'] else '') + '.')
    for line in auto_lines(w, [r for r in (w.load(p['id']) for p in job.course['points']) if r]): say('  ' + line)
    if job.trial_of and s['passed']:
        say('  Trial: Haiku passed ' + str(s['passed']) + ' points, and Opus flagged ' + str(s['missed']) + ' of them.')
        if s['trialChecks'] and s['written']:
            plain = s['usd'] - s['trialChecks']
            say('  Without the extra Opus checks, the course so far would have cost about ' + money(plain) + ', ' + cents(plain / s['written']) + ' a point.')
    if w.state.get('pending'):
        say('  ' + money(w.state['pending']) + ' is counted as spent for requests that were still running when the run stopped.')

def settle(job):
    """Money held for --now requests still running when a run stopped counts as spent, since they may be billed."""
    st = job.work.state
    if st.get('pending'):
        say(job.label + ': counted ' + money(st['pending']) + ' as spent for requests that were still running when the last run stopped.')
        st['spent']['usd'] = round(st['spent']['usd'] + st['pending'], 4); st['pending'] = 0; job.work.save()

def guard(job, many, fn):
    """Runs one course's part. In run-many, a course that stops is set aside and the others carry on."""
    try:
        return fn()
    except Stop as e:
        if not many: raise
        job.failed = str(e)
        say(job.label + ': ' + str(e) + '\nThe other courses carry on.')

def drive(api, jobs, args, many=False):
    """Sends and collects for every course until nothing is left to send. One batch (or several, if they would be too
    big) holds every course's requests for the same round."""
    for j in jobs:
        settle(j)
        if j.saved and j.saved != j.settings: say(j.label + ': the settings change from ' + j.saved + ' to ' + j.settings + '.')
        j.work.state['settings'] = j.settings
        if j.trial_of: j.work.state['trial_of'] = j.trial_of
        j.work.save()
    try:
        while True:
            live = [j for j in jobs if not j.failed]
            for j in live:
                st = j.work.state
                if st.get('sending'):
                    bid = find_sent(api, st['sending'])
                    if bid:
                        st['batches'].append({'id': bid, 'items': st['sending']['items'], 'sent': st['sending']['before']})
                        say('Found the batch sent before the stop:', bid)
                    st['sending'] = None; j.work.save()
            if not collect_open(api, live, args, many): continue
            if any(not b.get('collected') for j in live if not j.failed for b in j.work.state['batches']):
                say('A batch is still running. Batches usually take under an hour, at most 24. Run the same command again later to collect it.')
                return finish(jobs)
            plan = []
            for j in [j for j in live if not j.held and not j.failed]:
                got = guard(j, many, j.requests or (lambda: next_requests(j.work, j.course, j.d, j.cfg)))
                if got and got[0]: plan.append((j, got[0], got[1]))
            if not plan:
                return finish(jobs, done=True)
            # Once matching has decided more points, the split shows again before the next round is sent.
            for j, _, _ in plan:
                if j.d is None: continue
                line = split_line(split(j.work, j.course))
                if line != getattr(j, 'last_split', None): say(j.label + ': ' + line); j.last_split = line
            if args.now:
                waiting = sum(1 for j, _, _ in plan for pt in j.course['points'] if j.work.load(pt['id'])['stage'] in WAITING)
                if waiting > NOW_MOST:
                    raise Stop(str(waiting) + ' points are waiting, more than ' + str(NOW_MOST) + ' for --now. Run without --now to use batches, at half the price.')
            costed = []
            for j, reqs, items in plan:
                tokens = request_tokens(api, reqs, items)
                cost = request_costs(tokens, reqs, items, j.cfg, args.now)
                lo, hi = sum(c[0] for c in cost), sum(c[1] for c in cost)
                spent = j.work.state['spent']['usd'] + (j.work.state.get('pending') or 0)
                if spent + hi > j.limit:
                    j.held = ('Not sent: this round could cost up to ' + money(hi) + ', and ' + money(spent) + ' is spent already, which would pass ' +
                              ('its share of --max-dollars, ' if many else '--max-dollars ') + money(j.limit) + '. Raise --max-dollars to go on.')
                    if not many: raise Stop(j.held)
                    say(j.label + ': ' + j.held + ' The other courses carry on.')
                    continue
                costed.append((j, reqs, items, cost, lo, hi))
            if not costed:
                raise Stop('Nothing was sent: every course would pass its share of --max-dollars.')
            if args.now: send_now(api, costed, many)
            else: send_batches(api, costed, many)
    except KeyboardInterrupt:
        say('\nStopped. Everything so far is saved. Run the same command again to carry on.')
        finish(jobs, quiet=True)
        sys.exit(130)
    except Stop:
        if any(j.work.state['spent']['usd'] > j.start for j in jobs): finish(jobs, quiet=True)
        raise

def collect_open(api, jobs, args, many):
    """Collects every batch that has ended. Returns False after waiting, so the loop looks again."""
    open_ids = []
    for j in jobs:
        for b in j.work.state['batches']:
            if not b.get('collected') and b['id'] not in open_ids: open_ids.append(b['id'])
    running = False
    for bid in open_ids:
        try:
            info = api.messages.batches.retrieve(bid)
            if info.processing_status != 'ended': running = True; continue
            results = list(api.messages.batches.results(bid))
        except Exception as e:
            raise api_error(e)
        for j in jobs:
            for b in j.work.state['batches']:
                if b['id'] != bid or b.get('collected'): continue
                mine = [r for r in results if r.custom_id in b['items']]
                def go():
                    collect(j.work, j.course, j.d, b, mine, j.repo, j.cfg)
                    b['collected'] = True; j.work.save()
                    say('Collected', many_of(len(mine), 'answer') + (' for ' + j.label if many else '') + '. Spent so far' + (' on it' if many else '') + ':', money(j.work.state['spent']['usd']))
                guard(j, many, go)
    if running and not args.no_wait:
        say('Waiting for the batch (checking every', POLL_SECONDS, 'seconds). You can stop with Ctrl+C and run the same command later.')
        time.sleep(POLL_SECONDS)
        return False
    return True

def sent_counts(work, items):
    for it in items.values():
        for pid in it.get('pids') or [it['pid']]:
            rec = work.load(pid); s = rec.setdefault('sent', {}); s[it['stage']] = s.get(it['stage'], 0) + 1; work.put(rec)

def stage_words(items):
    stages = {}
    for it in items.values():
        k = 'chapter write' if 'pids' in it else it['stage']
        stages[k] = stages.get(k, 0) + 1
    return ', '.join(str(n) + ' ' + s for s, n in stages.items())

def send_batches(api, costed, many):
    """Sends the round as batches: every course's requests together, split when a batch would be too big."""
    queue_ = [(j, r) for j, reqs, _, _, _, _ in costed for r in reqs]
    chunks, cur, size = [], [], 0
    for j, r in queue_:
        n = len(json.dumps(r, ensure_ascii=False).encode('utf-8'))
        if cur and (len(cur) >= BATCH_MOST or size + n > BATCH_BYTES): chunks.append(cur); cur, size = [], 0
        cur.append((j, r)); size += n
    if cur: chunks.append(cur)
    for j, reqs, items, cost, lo, hi in costed:
        j.round, j.items = (lo, hi), items
    for chunk in chunks:
        mine = {}
        for j, r in chunk: mine.setdefault(id(j), (j, {}))[1][r['custom_id']] = j.items[r['custom_id']]
        for j, its in mine.values():
            j.work.state['sending'] = {'before': now(), 'items': its, 'total': len(chunk)}; j.work.save()
        try:
            b = api.messages.batches.create(requests=[r for _, r in chunk])
        except Exception as e:
            for j, _ in mine.values(): j.work.state['sending'] = None; j.work.save()
            raise api_error(e)
        for j, its in mine.values():
            entry = {'id': b.id, 'items': its, 'sent': now()}
            if len(mine) > 1: entry['shared'] = len(mine)
            j.work.state['batches'].append(entry); j.work.state['sending'] = None; j.work.save()
            sent_counts(j.work, its)
        if many:
            say('Sent', many_of(len(chunk), 'request'), 'for', many_of(len(mine), 'course'), 'in batch', b.id + ':')
            for j, its in mine.values(): say(' ', j.label + ':', stage_words(its))
        else:
            j, its = next(iter(mine.values()))
            say('Sent', many_of(len(chunk), 'request'), '(' + stage_words(its) + '), expected', money(j.round[0]), 'to', money(j.round[1]) + '. Batch', b.id)
    if many:
        lo, hi = sum(c[4] for c in costed), sum(c[5] for c in costed)
        say('Expected for this round:', money(lo), 'to', money(hi) + '.')

def send_now(api, costed, many):
    """Sends the round to the normal Messages API, NOW_PARALLEL at a time, and saves each answer as it arrives. While a
    request runs, its high cost counts as spent, so --max-dollars holds even if the run stops part way."""
    jobs_in, todo, done = queue.Queue(), [], queue.Queue()
    for j, reqs, items, cost, lo, hi in costed:
        j.work.state['pending'] = round((j.work.state.get('pending') or 0) + hi, 4); j.work.save()
        sent_counts(j.work, items)
        for r, c in zip(reqs, cost): todo.append((j, r, items[r['custom_id']], c[1]))
        say('Sending', many_of(len(reqs), 'request') + (' for ' + j.label if many else '') + ' (' + stage_words(items) + ') with --now, expected', money(lo), 'to', money(hi) + '.')
    for t in todo: jobs_in.put(t)
    def worker():
        while True:
            try: t = jobs_in.get_nowait()
            except queue.Empty: return
            done.put((t, now_one(api, t[1])))
    def unsent():
        # Takes back the requests no worker has started, so they are not counted as spent. Returns how many.
        n = 0
        while True:
            try: jj, _, _, h = jobs_in.get_nowait()
            except queue.Empty: return n
            jj.work.state['pending'] = max(0, round(jj.work.state['pending'] - h, 4)); jj.work.save(); n += 1
    for _ in range(min(NOW_PARALLEL, len(todo))): threading.Thread(target=worker, daemon=True).start()
    expected, got, stop = len(todo), 0, None
    try:
        while got < expected:
            try: (j, r, item, hi), res = done.get(timeout=0.5)
            except queue.Empty: continue
            got += 1
            j.work.state['pending'] = max(0, round(j.work.state['pending'] - hi, 4))
            if isinstance(res, Exception):
                # Stop sending more, but keep the answers to requests already running, since they are billed.
                stop = stop or res
                expected -= unsent(); j.work.save()
                continue
            guard(j, many, lambda: collect(j.work, j.course, j.d, {'items': {r['custom_id']: item}}, [res], j.repo, j.cfg, at_now=True))
            j.work.save()
    except KeyboardInterrupt:
        unsent()
        raise
    if stop: raise api_error(stop)
    for j, *_ in costed:
        j.work.state['pending'] = 0; j.work.save()
        say('Collected the answers' + (' for ' + j.label if many else '') + '. Spent so far:', money(j.work.state['spent']['usd']))

def finish(jobs, done=False, quiet=False):
    """The end of a run: where each point is, and the numbers, for each course."""
    if done: say('Done for now.')
    for j in jobs:
        if len(jobs) > 1: say('')
        summary(j, stages=not quiet)
        if j.failed: say('  Stopped: ' + j.failed)
        elif j.held: say('  Held back: ' + j.held)
    if done and not quiet:
        say('Next: py content\\pipeline.py review' + (' (a trial shows on its Compare tab)' if any(j.trial_of for j in jobs) else ''))


# ---------- the estimate ----------
def plan_left(job):
    """What is left to send for a course: {step: ([requests low, high, points low, high], a sample request)}."""
    course, d, cfg, work = job.course, job.d, job.cfg, job.work
    ex = d['banks']['e'][EXAMPLES[1]]
    reqs, items = next_requests(work, course, d, cfg)
    in_chapter = {pid for it in items.values() for pid in it.get('pids', [])}
    stand = lambda rec: dict(rec, draft=rec.get('draft') or ex, flags=rec.get('flags') or ['A problem the checker found.'])
    left, samples = {}, {}
    def add(step, n_lo, n_hi=None, pts=1):
        a = left.setdefault(step, [0, 0, 0, 0]); n_hi = n_lo if n_hi is None else n_hi
        a[0] += n_lo; a[1] += n_hi; a[2] += n_lo * pts; a[3] += n_hi * pts
    for r in reqs:
        it = items[r['custom_id']]
        if 'pids' in it:
            add('chapter', 1, pts=len(it['pids'])); samples.setdefault('chapter', r)
    # A point still being matched may end as a reuse, with only the Opus match check to send, or as a new point: the
    # low end counts the first, the high end the second. [low, high] for each count below.
    written, ahead, screened = [0, 0], [0, 0], [0, 0]
    most, big = 0, None
    for pt in course['points']:
        rec = work.load(pt['id']); s = rec['stage']
        if s not in WAITING: continue
        lo = 0 if s in ('match', 'confirm') else 1
        if s in ('match', 'confirm'):
            # The sample is the point with the most bank points to look at, so the estimate is on the safe side.
            cands = match_cands(course, d, pt, rec)
            if len(cands) > most: most, big = len(cands), (pt, rec, cands)
            if s == 'match': add('match', 1)
            # The low end counts the point as a reuse, and Opus confirms every reuse, so both ends have the check.
            if cfg.get('confirm'): add('confirm', 1)
        if s == 'adapt':
            add('adapt', 1)
            if 'adapt' not in samples: samples['adapt'] = request('adapt', course, pt, rec, d, 'x', cfg)
        if s in ('match', 'confirm', 'write'):
            written[0] += lo; written[1] += 1
            if lo == 0 or pt['id'] not in in_chapter:
                add('write', lo, 1)
                if 'write' not in samples: samples['write'] = request('write', course, pt, stand(rec), d, 'x', cfg)
        if s in ('match', 'confirm', 'adapt', 'write', 'screen', 'check'): ahead[0] += lo; ahead[1] += 1
        if s in ('match', 'confirm', 'adapt', 'write', 'screen'):
            if cfg.get('screen') and course['kind'] != 'english' and not SENSITIVE.search(pt['title'] + ' ' + pt['brief']): screened[0] += lo; screened[1] += 1
            else: add('check', lo, 1)
        if s == 'check': add('check', 1)
        if s == 'fix': add('fix', 1)
        for st in ('screen', 'check', 'fix'):
            if st not in samples and cfg.get(st): samples[st] = request(st, course, pt, stand(rec), d, 'x', cfg)
    if big:
        for st in ('match', 'confirm'):
            if cfg.get(st): samples[st] = request(st, course, big[0], big[1], d, 'x', cfg, big[2])
    if 'write' not in samples:
        pt = course['points'][0]; samples['write'] = request('write', course, pt, {'id': pt['id']}, d, 'x', cfg)
    if round(written[1] * REDO_SHARE): add('write', round(written[0] * REDO_SHARE), round(written[1] * REDO_SHARE))
    if screened[1]:
        add('screen', *screened)
        st = stats(work, course['points'])
        if cfg.get('trial'): lo, hi = screened
        elif st['checked'] >= 5: lo, hi = (round(n * st['opus'] / st['checked']) for n in screened)
        else: lo, hi = round(screened[0] * TO_OPUS[0]), round(screened[1] * TO_OPUS[1])
        add('check', lo, hi)
    if ahead[1]: add('fix', round(ahead[0] * FIX_SHARE[0]), round(ahead[1] * FIX_SHARE[1]))
    return {k: (left[k], samples[k]) for k in STEP_NAMES if k in left and left[k][1]}

STEP_NAMES = {'match': 'match', 'confirm': 'match check', 'adapt': 'adapt, writing only the changes', 'chapter': 'write, a chapter at a time',
              'write': 'write, one point at a time', 'screen': 'screen', 'check': 'check', 'fix': 'fix'}

def estimate(job, api, quiet=False):
    """Low and high cost of the rest of a course, with batches and with --now. Prints each step unless quiet."""
    left = plan_left(job)
    if not left:
        if not quiet: say('Nothing is left to send for', job.label + '. Spent so far:', money(job.work.state['spent']['usd']))
        return (0, 0, 0, 0)
    if not quiet: say(job.label + ' (' + job.settings + ' settings):')
    if not quiet:
        job.last_split = split_line(split(job.work, job.course)); say('  ' + job.last_split)
    tot = [0, 0, 0, 0]
    for step, ((n_lo, n_hi, p_lo, p_hi), sample) in left.items():
        key = 'write' if step == 'chapter' else step
        s = job.cfg[key]
        item = {'stage': key}
        if step == 'chapter': item['pids'] = ['x'] * max(1, round(p_hi / max(1, n_hi)))
        per = request_tokens(api, [sample], {sample['custom_id']: item})[0]
        for i, at_now in enumerate([False, True]):
            r = rates(s['model'], at_now)
            tot[2 * i] += (n_lo * per * r['in'] + p_lo * s['out'][0] * r['out']) / 1e6
            tot[2 * i + 1] += (n_hi * per * r['in'] + p_hi * s['out'][1] * r['out']) / 1e6
        if not quiet:
            n = str(n_lo) if n_lo == n_hi else str(n_lo) + ' to ' + str(n_hi)
            say('  ' + STEP_NAMES[step] + ':', n, ('request' if n == '1' else 'requests') + (' for ' + str(p_hi) + ' points' if step == 'chapter' else '') + ',',
                MODEL_NAMES.get(s['model'], s['model']) + ', ' + s['effort'] + ' effort, about', format(per, ','), 'tokens in each')
    return tuple(tot)

def say_totals(name, tot, exact, spent=None):
    say('Estimate for the rest of', name + ':' + ('' if exact else ' (rough: set the API key for an exact count of the prompts)'))
    say('  With batches (the default):', money(tot[0]), 'to', money(tot[1]) + '. Each step is one batch, usually under an hour, at most 24.')
    say('  With --now:', money(tot[2]), 'to', money(tot[3]) + '. Usually a few minutes for a small course (at most ' + str(NOW_MOST) + ' points).')
    if spent is not None:
        say('Spent so far:', money(spent) + '. Thinking is billed as output and is the uncertain part, so plan for the high number.')


# ---------- the commands ----------
def cmd_status(args):
    job = setup(args, as_name=args.as_name)
    say(job.label + ':', len(job.course['points']), 'points, on the', job.settings, 'settings' + (' (not saved until the first run)' if not job.work.existed else '') + '.')
    summary(job, after_run=False)
    open_b = [b for b in job.work.state['batches'] if not b.get('collected')]
    if open_b: say(' ', many_of(len(open_b), 'batch'), 'sent and not collected yet. Run the run command again to collect it.')

def cmd_estimate(args):
    paths = outline_paths(args.outline)
    if args.as_name and len(paths) > 1: raise Stop('--as works with one outline only.')
    exact = bool(os.environ.get('ANTHROPIC_API_KEY'))
    api = client() if exact else None
    repo = args.repo or REPO; d = dump(repo)
    total, spent = [0, 0, 0, 0], 0
    for p in paths:
        job = setup(args, p, args.as_name, args.settings, repo, d)
        tot = estimate(job, api)
        if any(tot):
            if len(paths) == 1: say_totals(job.label, tot, exact, job.work.state['spent']['usd'])
            else: say('  With batches:', money(tot[0]), 'to', money(tot[1]) + '. With --now:', money(tot[2]), 'to', money(tot[3]) + '.')
        total = [a + b for a, b in zip(total, tot)]; spent += job.work.state['spent']['usd']
    if len(paths) > 1: say_totals('all ' + str(len(paths)) + ' courses', total, exact, spent)

def cmd_run(args):
    if args.max_dollars is None:
        raise Stop('Add --max-dollars, the most this course may cost in total, counting what earlier runs spent. For example: --max-dollars 5')
    job = setup(args, as_name=args.as_name, wanted=args.settings)
    api = client()
    job.limit = args.max_dollars
    st = job.work.state
    if not st.get('sending') and not any(not b.get('collected') for b in st['batches']):
        # The split and the estimate before anything is sent. While a batch is out, they wait for its answers.
        tot = estimate(job, api)
        if any(tot): say_totals(job.label, tot, True, st['spent']['usd'])
    drive(api, [job], args)

def shares(jobs, highs, limit):
    """Each course's share of --max-dollars: what it has spent, plus the rest of the money split by how much each
    course could still cost at most."""
    spent = sum(j.work.state['spent']['usd'] for j in jobs)
    rest, need = max(0, limit - spent), sum(highs)
    return [j.work.state['spent']['usd'] + (rest * h / need if need else 0) for j, h in zip(jobs, highs)]

def cmd_run_many(args):
    if args.max_dollars is None:
        raise Stop('Add --max-dollars, the most all these courses may cost together in total, counting what earlier runs spent. For example: --max-dollars 20')
    repo = args.repo or REPO; d = dump(repo)
    api = client()
    jobs = []
    for p in outline_paths(args.outline):
        try:
            jobs.append(setup(args, p, None, args.settings, repo, d))
        except Stop as e:
            say(p + ': ' + str(e) + '\nThe other courses carry on.')
    if not jobs: raise Stop('No course could be read.')
    ids = [j.course['id'] for j in jobs]
    for i in set(x for x in ids if ids.count(x) > 1): raise Stop('Two outlines have the id ' + i + '.')
    say('The combined estimate, before anything is sent:')
    highs, total = [], [0, 0, 0, 0]
    for j in jobs:
        tot = estimate(j, api)
        if any(tot): say('  With batches:', money(tot[0]), 'to', money(tot[1]) + '. With --now:', money(tot[2]), 'to', money(tot[3]) + '.')
        highs.append(tot[3] if args.now else tot[1]); total = [a + b for a, b in zip(total, tot)]
    say_totals('all ' + str(len(jobs)) + ' courses', total, True, sum(j.work.state['spent']['usd'] for j in jobs))
    for j, s in zip(jobs, shares(jobs, highs, args.max_dollars)):
        j.limit = s
        say('  ' + j.label + ': its share of --max-dollars is ' + money(s) + ', counting the ' + money(j.work.state['spent']['usd']) + ' spent already.')
    drive(api, jobs, args, many=True)


# ---------- publishing ----------
def js(data, indent=0, width=118):
    """Data as JavaScript, readable: a list or object that fits on one line stays on one line."""
    flat = json.dumps(data, ensure_ascii=False, separators=(', ', ': '))
    if not isinstance(data, (list, dict)) or len(flat) + indent <= width: return flat
    pad = ' ' * (indent + 2)
    if isinstance(data, list): parts = [pad + js(v, indent + 2, width) for v in data]
    else: parts = [pad + json.dumps(k, ensure_ascii=False) + ': ' + js(v, indent + 2, width) for k, v in data.items()]
    return ('[' if isinstance(data, list) else '{') + '\n' + ',\n'.join(parts) + '\n' + ' ' * indent + (']' if isinstance(data, list) else '}')

def replace_block(text, start, end, body, path):
    a, b = text.find(start), text.find(end)
    if a < 0 or b < a: raise Stop(path + ' has lost its markers: ' + start + ' and ' + end)
    return text[:a + len(start)] + '\n' + body + text[b:]

def sql_blocks(repo):
    """Writes the made courses' lines into week.sql and challenges.sql, from what is in src/ now."""
    d = dump(repo)
    pts = [i for name in sorted(d['banks']) if name != 'e' for i in d['banks'][name]]
    rows = [(c['id'], ch['id'], min(8, 2 * len(ch['points']))) for c in d['courses'] for u in c['units'] for ch in u['chapters'] if ch['points']]
    week = ''
    if pts:
        week = ('insert into public.week_points (pid, maths) values\n' + ',\n'.join('  (\'' + i + '\', false)' for i in pts) +
                '\non conflict (pid) do nothing;\n')
    chal = ''
    if rows:
        chal = ('insert into public.challenge_chapters (ch, course, total, per_q_ms) values\n' +
                ',\n'.join('  (\'' + ch + '\', \'' + cid + '\', ' + str(n) + ', 1500)' for cid, ch, n in rows) +
                '\non conflict (ch) do update set course = excluded.course, total = excluded.total, per_q_ms = excluded.per_q_ms;\n')
    for name, start, end, body in [('week.sql', '-- made points start', '-- made points end', week),
                                   ('challenges.sql', '-- made chapters start', '-- made chapters end', chal)]:
        path = os.path.join(repo, 'supabase', name)
        with open(path, encoding='utf-8') as f: text = f.read()
        write_text(path, replace_block(text, start, end, body, path))

def cmd_publish(args):
    job = setup(args)
    repo, d, course, work = job.repo, job.d, job.course, job.work
    recs = {pt['id']: work.load(pt['id']) for pt in course['points']}
    units, ready, held = [], 0, []
    # A point student feedback sent back to the review list (feedback import) keeps the version students see now,
    # live, until it is cleared again, so its chapter is never held back while the owner looks at it.
    ok = lambda r: r['stage'] in ('cleared', 'reuse') or bool(r.get('live'))
    for u in course['units']:
        chs = []
        for c in u['chapters']:
            done = all(ok(recs[p['id']]) for p in c['points'])
            ids = [recs[p['id']].get('reuse') or p['id'] for p in c['points']] if done else []
            if done and ids: ready += 1
            elif c['points']: held.append(c['title'])
            chs.append({'id': c['id'], 'title': c['title'], 'check': 'checked', 'points': ids})
        units.append({'title': u['title'], 'chapters': chs})
    if not ready:
        raise Stop('No chapter is ready: every point in a chapter must be cleared before it goes in. Run the run command, then review.')
    bank_name = course['bank']
    bank = dict(d['banks'].get(bank_name, {}))
    # A point this course published before but no longer lists (its chapter is held back again) leaves the bank,
    # unless another course lists it.
    listed = {pid for u in units for c in u['chapters'] for pid in c['points']}
    for pid in [p['id'] for p in course['points']]:
        if pid in bank and pid not in listed and not [x for x in d['used'].get(pid, []) if x['course'] != course['id']]: del bank[pid]
    for u in units:
        for c in u['chapters']:
            for pid in c['points']:
                r = recs.get(pid)
                if r and (r['stage'] == 'cleared' or r.get('live')):
                    bank[pid] = {k: v for k, v in (r['final'] if r['stage'] == 'cleared' else r['live']).items() if k != 'wants'}
    chips = course['chips'] or [p['title'].lower() for p in course['points'] if recs[p['id']]['stage'] == 'cleared'][:5]
    # year is the course's heading on Home ("Economics, Units 1 and 2"), so a course with a level line uses it. level is
    # also what the subject sheet groups it under (yearGroup in src/places.js).
    data = {'id': course['id'], 'course': course['subject'], 'year': course.get('level') or year_text(course['years']), 'name': course['name'],
            'short': course['short'] or course['subject'], 'note': course['note'], 'place': course['place'], 'kind': course['kind'], 'years': course['years'],
            **({'level': course['level']} if course.get('level') else {}), 'chips': chips, 'row': {'name': course['name'], 'about': course['about']}, 'units': units}
    write_text(os.path.join(repo, 'src', 'bank', bank_name + '.js'),
               '/* The ' + bank_name + ' bank: points made by the content pipeline. Written by python3 content/pipeline.py publish.\n'
               '   Do not edit it by hand: change a point through the review page and publish again (content/README.md).\n'
               '   Each point has the same parts as in econ-points.js. In every question the correct answer is opts[0]. */\n'
               'MADE_BANKS.' + bank_name + ' = ' + js(bank) + ';\n')
    write_text(os.path.join(repo, 'src', 'courses', course['id'] + '.js'),
               '/* ' + course['name'] + ' (' + course['about'] + '). Made by the content pipeline from content/outlines/' + course['id'] + '.yaml.\n'
               '   Written by python3 content/pipeline.py publish. Do not edit it by hand. A chapter with no points is still\n'
               '   being reviewed, and shows on Home as Coming soon. */\n'
               'MADE_COURSES.push(' + js(data) + ');\n')
    sql_blocks(repo)
    # A picture a new one replaced (cc-picture-check) leaves the repository once no published point shows it.
    old = [s for r in recs.values() if r for e in r.get('pictures') or [] if e.get('status') == 'replaced' for s in pic_srcs(e.get('figures') or [])]
    gone = drop_picture_files(sorted(set(old)), repo) if old else []
    out = subprocess.run(['node', 'check_content.mjs'], cwd=repo, capture_output=True, text=True, encoding='utf-8')
    if gone: say('Took out the pictures replaced by new ones: ' + ', '.join(gone) + '.')
    say('Published', course['name'] + ':', ready, 'chapters ready' + ('. Held back as Coming soon: ' + ', '.join(held) if held else '') + '.')
    say('Wrote src/bank/' + bank_name + '.js, src/courses/' + course['id'] + '.js, and the made lines in supabase/week.sql and supabase/challenges.sql.')
    if out.returncode != 0:
        raise Stop('node check_content.mjs found problems:\n' + out.stdout[-3000:] + out.stderr[-2000:])
    say('node check_content.mjs: no problems found. Next: python3 build.py, the tests, then a pull request (content/README.md, step 9).')
    # A point cleared again after student feedback has its new version in the bank now, so the old one is forgotten.
    for r in recs.values():
        if r and r['stage'] == 'cleared' and r.pop('live', None) is not None: work.put(r)
    work.state['published'] = now(); work.save()




# ---------- autoreview: clearing safe flagged points with the checker's fix ----------
def auto_path(work):
    return os.path.join(work.dir, 'autoreview.json')

def auto_state(work):
    """autoreview.json: how many automatic decisions the course has had, which picks the spot checks, and the owner's
    answer to each spot check. It is kept apart from state.json, so a run and the review page never write over each other."""
    return read_json(auto_path(work), {'decided': 0, 'spot_answers': []})

def auto_answer(work, pid, action, by='owner'):
    """Saves the decision on a spot check: the owner's, or Claude Code's (by)."""
    st = auto_state(work)
    st['spot_answers'].append(dict({'id': pid, 'action': action, 'at': now()}, **({'by': by} if by != 'owner' else {})))
    write_json(auto_path(work), st)

def auto_problems(rec):
    """Why a flagged point must stay with the owner. An empty list means autoreview may clear it with the checker's fix,
    once the fix passes the content check again."""
    if rec.get('auto_undone'): return ['you undid its automatic decision']
    c, p, draft = rec.get('check'), rec.get('proposal'), rec.get('draft')
    if not c or not draft: return ['not checked']
    norm = lambda s: re.sub(r'\s+', ' ', s.strip().lower())
    why = []
    if (rec.get('sensitive') or 'none') != 'none': why.append('a sensitive topic')
    if c['sure'] != 'high': why.append('the checker was not highly sure')
    for k in ['a', 'b']:
        if norm(c[k]['best']) != norm(draft[k]['opts'][0]): why.append('the checker picked another answer')
        if any(norm(o) != norm(c[k]['best']) for o in c[k]['also_right']): why.append('another option could also be right')
    for pr in c['problems']:
        if pr['kind'] not in AUTO_SAFE_KINDS: why.append({'fact': 'a possible factual error', 'level': 'a problem with the level'}.get(pr['kind'], 'a ' + pr['kind'] + ' problem'))
        elif AUTO_UNSAFE_WORDS.search(pr['detail']): why.append('a problem uses a word like wrong or error')
    if not p: why.append('no fix')
    else:
        if rec.get('proposal_problems'): why.append('the fix fails the content check')
        if any(norm(p[k]['opts'][0]) != norm(draft[k]['opts'][0]) for k in ['a', 'b']): why.append('the fix changes a right answer')
    return list(dict.fromkeys(why))

def auto_parts(rec):
    """The problems a decision was made on, in a few words: card wording, remember other."""
    return ', '.join(pr['part'] + ' ' + pr['kind'] for pr in rec['check']['problems']) or 'the content check'

def auto_courses(args, root):
    """The work folders autoreview looks at: the outlines named, or every course in the work folder. Trials are left out."""
    if args.outline:
        ids = []
        for path in outline_paths(args.outline):
            if not os.path.exists(path): raise Stop('No outline at ' + path)
            yaml, text = load_yaml(path)
            try:
                o = yaml.safe_load(text)
            except yaml.YAMLError:
                o = None
            if not isinstance(o, dict) or not isinstance(o.get('id'), str): raise Stop(path + ' has no id line, so its work folder cannot be found.')
            ids.append(o['id'])
    else:
        ids = sorted(os.listdir(root)) if os.path.isdir(root) else []
    out = []
    for cid in ids:
        meta = read_json(os.path.join(root, cid, 'course.json'))
        if not meta:
            if args.outline: say(cid + ': no work folder yet, so nothing to review. Run the run command first.')
            continue
        if meta.get('trial_of'): continue
        out.append((Work(root, cid), meta))
    return out

def meta_recs(work, meta):
    """Every point's record in a course, in the outline's order."""
    return [r for r in (work.load(pt['id']) for u in meta['units'] for c in u['chapters'] for pt in c['points']) if r]

def auto_lines(work, recs):
    """Lines for a course's summary: what autoreview cleared, the spot checks, and a warning if the owner rejected one."""
    out = []
    by = lambda r: (r.get('auto') or {}).get('by', 'autoreview')
    done = [r for r in recs if r.get('cleared_by') == 'auto']
    spots = [r for r in recs if r['stage'] == 'review' and (r.get('auto') or {}).get('spot') and by(r) == 'autoreview']
    if done or spots:
        out.append('Cleared automatically with the checker\'s fix: ' + str(len(done)) + '. Spot checks waiting for you: ' + str(len(spots)) + '.')
    out += recheck_lines(recs)
    out += autoreject_lines(recs)
    out += rebalance_lines(recs)
    out += cc_lines(recs)
    every = [a for a in auto_state(work)['spot_answers'] if not a.get('undone')]
    for who, name in [('owner', 'you'), ('claude-code', 'Claude Code')]:
        answers = [a for a in every if a.get('by', 'owner') == who]
        if not answers: continue
        words = {'fix': 'used the fix', 'approve': 'approved as written', 'edit': 'edited', 'reject': 'rejected'}
        tally = {}
        for a in answers: tally[a['action']] = tally.get(a['action'], 0) + 1
        out.append('Spot checks ' + name + ' decided: ' + str(len(answers)) + ' (' + ', '.join(words.get(k, k) + ' ' + str(n) for k, n in tally.items()) + ').')
        rejected = list(dict.fromkeys(a['id'] for a in answers if a['action'] == 'reject'))
        if rejected:
            out.append('Warning: ' + name + ' rejected ' + many_of(len(rejected), 'spot check') + ' (' + ', '.join(rejected) + '), so the automatic decisions '
                       'may not hold up. Look over the points cleared automatically, or send them all back to you with autoreview --undo.')
    return out

def auto_replay(recs):
    """For the dry run: how these rules would have decided the points the owner already reviewed with a fix to pick."""
    seen = [r for r in recs if r.get('cleared_by') == 'owner' and r.get('check') and r.get('proposal') and not r.get('auto')]
    if not seen: return []
    choice = lambda r: 'edited' if r.get('edited') else 'used the fix' if r['final'] == r['proposal'] else 'approved as written'
    would = [r for r in seen if not auto_problems(r)]
    out = ['Points you already reviewed that had a fix: ' + str(len(seen)) + '. These rules would have cleared ' + str(len(would)) + ' of them.']
    if would:
        tally = {}
        for r in would: tally[choice(r)] = tally.get(choice(r), 0) + 1
        out.append('  Of those ' + str(len(would)) + ', you ' + ', '.join(k + ' on ' + str(n) for k, n in tally.items()) + '.')
    for r in seen:
        if r in would: out.append('  ' + r['id'] + ': would clear (' + auto_parts(r) + '). You ' + choice(r) + '.')
        else: out.append('  ' + r['id'] + ': would stay for you (' + '; '.join(auto_problems(r)) + '). You ' + choice(r) + '.')
    return out

def autoreview(work, meta, repo, dry):
    """Clears the safe flagged points of one course with the checker's fix, keeping 1 in AUTO_SPOT_EVERY as spot checks."""
    recs = meta_recs(work, meta)
    waiting = [r for r in recs if r['stage'] == 'review' and not (r.get('auto') or {}).get('spot')]
    held = {r['id']: auto_problems(r) for r in waiting}
    ok = [r for r in waiting if not held[r['id']]]
    # The fix passed the content check when it was written. It runs again, in case the check has changed since.
    probs = check_points({r['id']: r['proposal'] for r in ok}, meta['kind'], repo, work.dir, meta.get('subject'))
    st = auto_state(work)
    n, cleared, spots = st['decided'], [], []
    for r in ok:
        if probs.get(r['id']):
            held[r['id']] = ['the fix fails the content check']
            if not dry: r['proposal_problems'] = probs[r['id']]; work.put(r)
            continue
        n += 1
        spot = (n - 1) % AUTO_SPOT_EVERY == 0
        (spots if spot else cleared).append(r)
        if dry: continue
        r['auto'] = {'at': now(), 'rules': AUTO_RULES, 'n': n, 'decision': 'used the fix', 'spot': spot, 'sure': r['check']['sure'],
                     'problems': r['check']['problems'], 'flags': r.get('flags') or []}
        if spot:
            log(r, 'autoreview: picked as a spot check. It would have been cleared with the fix (' + auto_parts(r) + ')')
        else:
            r.update(stage='cleared', final=r['proposal'], cleared_by='auto'); log(r, 'autoreview: cleared with the fix (' + auto_parts(r) + ')')
        work.put(r)
    if not dry and (cleared or spots):
        st['decided'] = n; write_json(auto_path(work), st)
    say(meta['name'] + ' (' + meta['id'] + '):')
    say('  ' + ('Would clear' if dry else 'Cleared') + ' automatically with the checker\'s fix: ' + str(len(cleared)) + '.')
    for r in cleared: say('    ' + r['id'] + ' (' + auto_parts(r) + ')')
    say('  ' + ('Would keep' if dry else 'Kept') + ' for you as spot checks (1 in ' + str(AUTO_SPOT_EVERY) + '): ' + str(len(spots)) + '.')
    for r in spots: say('    ' + r['id'] + ' (' + auto_parts(r) + ')')
    reasons, left = {}, 0
    for r in recs:
        if r in spots or r['stage'] == 'review' and (r.get('auto') or {}).get('spot'): why = ['a spot check']
        elif r['stage'] == 'review' and held.get(r['id']): why = held[r['id']]
        elif r['stage'] == 'failed': why = ['not written']
        elif r['stage'] == 'match-review': why = ['a possible match in the bank']
        else: continue
        left += 1
        for w in why: reasons[w] = reasons.get(w, 0) + 1
    say('  Left for you in the review list' + (' after this' if dry else '') + ': ' + str(left) + '.' + (' Why (a point can have more than one reason):' if reasons else ''))
    for w, k in sorted(reasons.items(), key=lambda x: -x[1]): say('    ' + w + ': ' + str(k))
    later = len([r for r in recs if r['stage'] in WAITING + CC_STAGES])
    if later: say('  Not checked yet: ' + str(later) + '. Run autoreview again after the run finishes.')
    for line in auto_lines(work, recs): say('  ' + line)
    if dry:
        for line in auto_replay(recs): say('  ' + line)

def auto_undo(work, meta, point, dry):
    """Sends points autoreview or recheck cleared back to the review list. They are never cleared automatically again."""
    recs = [r for r in meta_recs(work, meta) if r.get('cleared_by') in ('auto', 'recheck') and (not point or r['id'] == point)]
    if point and not recs: raise Stop(point + ' was not cleared automatically in ' + meta['name'] + '.')
    say(meta['name'] + ' (' + meta['id'] + '): ' + str(len(recs)) + (' would go' if dry else ' went') + ' back to the review list.')
    for r in recs:
        say('    ' + r['id'])
        if dry: continue
        r['auto_undone'] = dict(r.pop('auto'), undone=now())
        r['stage'] = 'review'; r.pop('final', None); r.pop('cleared_by', None)
        log(r, 'autoreview: undone, back to the review list')
        work.put(r)
    if recs and not dry:
        say('  If this course was published, run publish again: a chapter with a point waiting for you shows as Coming soon until you clear it.')

def cmd_autoreview(args):
    repo = args.repo or REPO
    root = work_root(args, repo)
    if args.point and not args.undo: raise Stop('--point works with --undo.')
    courses = auto_courses(args, root)
    if args.point and len(courses) != 1: raise Stop('--point needs the one outline its point is in.')
    if not courses:
        say('No courses to review in ' + root + '. Run the run command first.'); return
    if args.dry_run: say('Dry run: nothing is changed.')
    for i, (work, meta) in enumerate(courses):
        if i: say('')
        if args.undo: auto_undo(work, meta, args.point, args.dry_run)
        else: autoreview(work, meta, repo, args.dry_run)
    if not args.dry_run and not args.undo: say('\nNext: py content\\pipeline.py review')


# ---------- recheck: a fresh Opus check of each fix waiting for the owner ----------
RECHECK_PROBLEM = 'the fresh check found a problem'

def topic_named(rec):
    """True when a checker named a sensitive topic for this point."""
    return any(s and s != 'none' for s in [rec.get('sensitive'), (rec.get('check') or {}).get('sensitive'), rec.get('screen_sensitive')])

def recheck_skip(rec):
    """Why a point waiting for the owner is not rechecked, or None if its fix can be sent for a fresh check."""
    if rec['stage'] != 'review': return 'not waiting for you'
    if (rec.get('auto') or {}).get('spot'): return 'a spot check'
    if rec.get('auto_undone'): return 'you undid its automatic decision'
    if topic_named(rec): return 'a sensitive topic'
    if rec.get('recheck'): return 'rechecked already'
    if not rec.get('check') or not rec.get('proposal'): return 'no fix'
    if rec.get('proposal_problems'): return 'the fix fails the content check'
    if not auto_problems(rec): return 'autoreview can clear it, with no API call'
    return None

def recheck_why(p, c):
    """Why a fresh check of the fix p keeps it with the owner. An empty list means the check agrees with the fix on every count."""
    norm = lambda s: re.sub(r'\s+', ' ', s.strip().lower())
    why = []
    if c['sensitive'] != 'none': why.append('the fresh check named a sensitive topic')
    if c['sure'] != 'high': why.append('the fresh check was not highly sure')
    for k in ['a', 'b']:
        if norm(c[k]['best']) != norm(p[k]['opts'][0]): why.append('the fresh check picked another answer')
        if any(norm(o) != norm(c[k]['best']) for o in c[k]['also_right']): why.append('the fresh check says another option could also be right')
    if c['problems']: why.append(RECHECK_PROBLEM)
    return list(dict.fromkeys(why))

def recheck_requests(job):
    """A check request for the fix of every point that can be rechecked. The checker gets the fix as if it were a
    new point: never the first draft, the first check's problems or the right answers."""
    out, items = [], {}
    nb = len(job.work.state['batches'])
    for pt in job.course['points']:
        rec = job.work.load(pt['id'])
        if not rec or recheck_skip(rec): continue
        n = rec.get('sent', {}).get('recheck', 0)
        cid = 'r_' + hashlib.sha1((job.course['id'] + pt['id'] + 'recheck' + str(n) + str(nb)).encode()).hexdigest()[:24]
        out.append(request('check', job.course, pt, {'id': rec['id'], 'draft': rec['proposal']}, None, cid, job.cfg))
        items[cid] = {'pid': pt['id'], 'stage': 'recheck', 'model': job.cfg['check']['model']}
    return out, items

def recheck_collect(work, item, r, at_now):
    """Saves the fresh check of one fix. If it agrees with the fix on every count, the point is cleared with the fix,
    apart from 1 in AUTO_SPOT_EVERY, which stays with the owner as a spot check."""
    rec = work.load(item['pid'])
    if rec is None: return
    kind = r.result.type
    if kind == 'succeeded': charge(work, [rec], r.result.message.usage, item, at_now)
    # Decided while the batch ran: the money counts, but the answer is not used.
    if rec['stage'] != 'review' or not rec.get('proposal') or rec.get('recheck'): return work.put(rec)
    def keep(why, data=None):
        rec['recheck'] = {'at': now(), 'result': 'kept', 'why': why}
        if data: rec['recheck'].update(check=data, flags=flags_for({'draft': rec['proposal']}, data)[0])
        log(rec, 'recheck: kept for you (' + '; '.join(why) + ')'); work.put(rec)
    m = r.result.message if kind == 'succeeded' else None
    if m and m.stop_reason == 'refusal': return keep(['the fresh check declined to answer'])
    data = answer_text(m) if m else None
    if data is None:
        t = rec['recheck_tries'] = rec.get('recheck_tries', 0) + 1
        if t >= TRIES: return keep(['the fresh check failed ' + str(TRIES) + ' times'])
        log(rec, 'recheck: ' + ('the answer was cut off or not JSON' if m else 'the API had an error' if kind == 'errored' else 'the batch ' + kind) + ', will try again')
        return work.put(rec)
    why = recheck_why(rec['proposal'], data)
    if why: return keep(why, data)
    st = auto_state(work)
    n = st['rechecked'] = st.get('rechecked', 0) + 1
    spot = (n - 1) % AUTO_SPOT_EVERY == 0
    write_json(auto_path(work), st)
    rec['recheck'] = {'at': now(), 'result': 'spot check' if spot else 'cleared', 'why': [], 'check': data, 'flags': []}
    rec['auto'] = {'at': now(), 'rules': AUTO_RULES, 'by': 'recheck', 'n': n, 'decision': 'used the fix', 'spot': spot, 'sure': data['sure'],
                   'problems': rec['check']['problems'], 'flags': rec.get('flags') or []}
    if spot:
        log(rec, 'recheck: the fresh check agreed with the fix, and it was picked as a spot check')
    else:
        rec.update(stage='cleared', final=rec['proposal'], cleared_by='recheck'); log(rec, 'recheck: the fresh check agreed with the fix, cleared with the fix')
    work.put(rec)

def recheck_lines(recs):
    """Lines for a course's summary: what the fresh checks of the fixes decided."""
    done = [r for r in recs if r.get('recheck')]
    if not done: return []
    tally = lambda res: len([r for r in done if r['recheck']['result'] == res])
    spots = [r for r in done if r['stage'] == 'review' and (r.get('auto') or {}).get('spot')]
    out = ['Fixes rechecked: ' + str(len(done)) + '. Cleared with the fix: ' + str(tally('cleared')) + '. Spot checks waiting for you: ' + str(len(spots)) +
           '. Kept for you: ' + str(tally('kept')) + '.']
    why = {}
    for r in done:
        for w in r['recheck']['why']: why[w] = why.get(w, 0) + 1
    if why: out.append('Kept for you because (a point can have more than one reason):')
    out += ['  ' + w + ': ' + str(n) for w, n in sorted(why.items(), key=lambda x: -x[1])]
    return out

def run_open(work):
    """True while a run's batch, not a recheck's or a rebalance's, is sent and not collected yet."""
    open_ = [b['items'] for b in work.state['batches'] if not b.get('collected')] + ([work.state['sending']['items']] if work.state.get('sending') else [])
    return any(it['stage'] not in ('recheck', 'rebalance', 'rebalance-check') for its in open_ for it in its.values())

def outline_syllabus(cid, args, repo):
    """The syllabus line from a course's outline, for a work folder whose course.json is from before it was saved there."""
    paths = (outline_paths(args.outline) if args.outline else []) + [os.path.join(repo, 'content', 'outlines', cid + '.yaml')]
    for path in paths:
        if not os.path.exists(path): continue
        yaml, text = load_yaml(path)
        try:
            o = yaml.safe_load(text)
        except yaml.YAMLError:
            continue
        if isinstance(o, dict) and o.get('id') == cid: return o.get('syllabus')
    return None

def recheck_job(work, meta, args, repo):
    """A Job for one course's recheck, from its work folder: the checker is told the course and chapter as before."""
    course = dict(meta, points=[pt for u in meta['units'] for c in u['chapters'] for pt in c['points']])
    if 'syllabus' not in meta: course['syllabus'] = outline_syllabus(meta['id'], args, repo)
    name = work.state.get('settings') or OLD_COURSE
    cfg = dict(SETTINGS[name], trial=False)
    cfg['recheck'] = cfg['check']
    job = Job(repo, None, course, work, cfg, name)
    job.saved, job.requests = name, lambda: recheck_requests(job)
    return job

def cmd_recheck(args):
    if args.max_dollars is None and not args.dry_run:
        raise Stop('Add --max-dollars, the most these courses may cost in total, counting what earlier runs spent. '
                   'Run it with --dry-run first to see what is spent so far and what the recheck would cost.')
    repo = args.repo or REPO
    root = work_root(args, repo)
    courses = auto_courses(args, root)
    if not courses:
        say('No courses to recheck in ' + root + '. Run the run command first.'); return
    if args.dry_run: say('Dry run: nothing is sent or changed.')
    exact = bool(os.environ.get('ANTHROPIC_API_KEY'))
    api = client() if exact or not args.dry_run else None
    jobs, highs, total = [], [], [0, 0]
    for i, (work, meta) in enumerate(courses):
        if i: say('')
        say(meta['name'] + ' (' + meta['id'] + '):')
        if run_open(work):
            say('  A run\'s batch is still open. Run the run command to collect it, then recheck.'); continue
        job = recheck_job(work, meta, args, repo)
        # The fix passed the content check when it was written. It runs again, in case the check has changed since.
        recs = [work.load(pt['id']) for pt in job.course['points']]
        ready = [r for r in recs if r and not recheck_skip(r)]
        probs = check_points({r['id']: r['proposal'] for r in ready}, meta['kind'], repo, work.dir, meta.get('subject'))
        for r in ready:
            if probs.get(r['id']) and not args.dry_run: r['proposal_problems'] = probs[r['id']]; work.put(r)
        reqs, items = job.requests()
        if args.dry_run: reqs = [q for q in reqs if not probs.get(items[q['custom_id']]['pid'])]
        skipped = {}
        for r in recs:
            why = 'the fix fails the content check' if r and probs.get(r['id']) else recheck_skip(r) if r else None
            if r and r['stage'] == 'review' and why: skipped[why] = skipped.get(why, 0) + 1
        say('  Fixes to recheck: ' + str(len(reqs)) + '.')
        for q in reqs: say('    ' + items[q['custom_id']]['pid'])
        if skipped:
            say('  Not rechecked, and left for you:')
            for w, n in sorted(skipped.items(), key=lambda x: -x[1]): say('    ' + w + ': ' + str(n))
        open_ = any(not b.get('collected') for b in work.state['batches']) or work.state.get('sending')
        if open_: say('  A recheck batch sent before is still open. It is collected first.')
        if not reqs and not open_: continue
        lo = hi = 0
        if reqs:
            cost = request_costs(request_tokens(api, reqs, items), reqs, items, job.cfg, False)
            lo, hi = sum(c[0] for c in cost), sum(c[1] for c in cost)
            say('  Estimate' + ('' if exact else ' (rough: set the API key for an exact count of the prompts)') + ': ' + money(lo) + ' to ' + money(hi) +
                ', in one batch, ' + MODEL_NAMES.get(job.cfg['check']['model'], job.cfg['check']['model']) + ', ' + job.cfg['check']['effort'] + ' effort.')
        say('  Spent on this course so far: ' + money(work.state['spent']['usd']) + '.')
        jobs.append(job); highs.append(hi); total = [total[0] + lo, total[1] + hi]
    if len(jobs) > 1: say('\nEstimate for all ' + str(len(jobs)) + ' courses: ' + money(total[0]) + ' to ' + money(total[1]) + '.')
    if not jobs:
        say('\nNothing to recheck.'); return
    if args.dry_run: return
    if len(jobs) == 1: jobs[0].limit = args.max_dollars
    else:
        for j, s_ in zip(jobs, shares(jobs, highs, args.max_dollars)):
            j.limit = s_
            say('  ' + j.label + ': its share of --max-dollars is ' + money(s_) + ', counting the ' + money(j.work.state['spent']['usd']) + ' spent already.')
    say('')
    drive(api, jobs, args, many=len(jobs) > 1)


# ---------- autoreject: a rewrite for a point whose fix the fresh check found a problem in ----------
# What a rejection clears, and what it replaces. A copy is kept with each decision, so --undo can put them back.
AUTOREJECT_KEEPS = DRAFT_KEYS + ['note', 'rejected']

def only_a_problem(rec):
    """True when recheck kept a point for one reason: the fresh check found a problem in the fix."""
    rc = rec.get('recheck') or {}
    return rc.get('result') == 'kept' and rc.get('why') == [RECHECK_PROBLEM]

def autoreject_skip(rec, pt):
    """Why a point is not rejected automatically, or None if it can be. The word check is on purpose stricter than the
    checkers: a word in another sense (an economic depression) only leaves the point with the owner."""
    if rec['stage'] == 'match-review': return 'a possible match in the bank'
    if rec['stage'] == 'failed': return 'not written'
    if rec['stage'] != 'review': return 'not waiting for you'
    if (rec.get('auto') or {}).get('spot'): return 'a spot check'
    if rec.get('auto_undone'): return 'you undid its automatic decision'
    if topic_named(rec): return 'a sensitive topic'
    if SENSITIVE.search(pt['title'] + ' ' + pt['brief'] + ' ' + json.dumps([rec.get('draft'), rec.get('proposal')], ensure_ascii=False)): return 'a word that may mean a sensitive topic'
    if not rec.get('recheck'): return 'not rechecked'
    if not only_a_problem(rec): return 'the fresh check kept it for another reason'
    if rec.get('proposal_problems'): return 'the fix fails the content check'
    if rewrites(rec) >= AUTOREJECT_MOST: return 'rewritten ' + str(AUTOREJECT_MOST) + ' times already'
    return None

def autoreject_lines(recs):
    """Lines for a course's summary. They count the decisions in each point's file, because recheck's entry goes with a
    rejection and cleared_by changes once the rewrite is decided."""
    made = [e for r in recs for e in r.get('autoreject', []) if not e.get('undone')]
    held = [r for r in recs if r['stage'] == 'review' and only_a_problem(r) and rewrites(r) >= AUTOREJECT_MOST]
    if not made and not held: return []
    waiting = [r for r in recs if r['stage'] == 'write' and r.get('cleared_by') == 'autoreject']
    return ['Rejected automatically and sent for a rewrite: ' + str(len(made)) + '. Waiting to be rewritten: ' + str(len(waiting)) +
            '. Left for you after ' + str(AUTOREJECT_MOST) + ' rewrites: ' + str(len(held)) + '.']

def autoreject(work, meta, dry):
    """Rejects, as the owner would, each point recheck kept only because the fresh check found a problem. The writer gets
    the fix, since that is the version the fresh check read, and the problems as the note."""
    recs = meta_recs(work, meta)
    pts = {pt['id']: pt for u in meta['units'] for c in u['chapters'] for pt in c['points']}
    why = {r['id']: autoreject_skip(r, pts[r['id']]) for r in recs}
    ready = [r for r in recs if not why[r['id']]]
    parts = {r['id']: auto_parts({'check': r['recheck']['check']}) for r in ready}
    say(meta['name'] + ' (' + meta['id'] + '):')
    say('  ' + ('Would reject' if dry else 'Rejected') + ' and send for a rewrite: ' + str(len(ready)) + '.')
    for r in ready:
        say('    ' + r['id'] + ' (' + parts[r['id']] + ')')
        if dry: continue
        flags, saved = r['recheck']['flags'], {k: r[k] for k in AUTOREJECT_KEEPS if k in r}
        reject(r, r['proposal'], 'A fresh check found these problems in this version. Fix each one, and keep everything that is right:\n- ' + '\n- '.join(flags))
        r['cleared_by'] = 'autoreject'
        r.setdefault('autoreject', []).append({'at': now(), 'rules': AUTO_RULES, 'rewrites': r['rewrites'], 'flags': flags, 'saved': saved})
        log(r, 'autoreject: rejected, to be written again (' + parts[r['id']] + ')')
        work.put(r)
    left = {}
    for w in why.values():
        if w and w != 'not waiting for you': left[w] = left.get(w, 0) + 1
    say('  Left for you in the review list: ' + str(sum(left.values())) + '.' + (' Why:' if left else ''))
    for w, k in sorted(left.items(), key=lambda x: -x[1]): say('    ' + w + ': ' + str(k))
    for line in autoreject_lines(recs): say('  ' + line)
    return len(ready)

def autoreject_undo(work, meta, point, dry):
    """Puts points autoreject rejected back in the review list as they were, with the fresh check of the fix. A rewrite
    made since is kept in the decision, as replaced. A rewrite something has cleared or the owner rejected has its own
    decision, so it stays. These points are never rejected or cleared automatically again."""
    recs = [r for r in meta_recs(work, meta) if r.get('cleared_by') == 'autoreject' and (not point or r['id'] == point)]
    if point and not recs: raise Stop(point + ' has no automatic rejection to undo in ' + meta['name'] + '. Once its rewrite is cleared, the rewrite stands.')
    say(meta['name'] + ' (' + meta['id'] + '): ' + str(len(recs)) + (' would go' if dry else ' went') + ' back to the review list.')
    for r in recs:
        say('    ' + r['id'])
        if dry: continue
        entry = r['autoreject'][-1]
        if r['stage'] == 'write': r['rewrites'] -= 1
        else: entry['replaced'] = {k: r[k] for k in AUTOREJECT_KEEPS if k in r}
        for k in AUTOREJECT_KEEPS: r.pop(k, None)
        r.update(entry.pop('saved'), stage='review', auto_undone={'by': 'autoreject', 'undone': now()})
        entry['undone'] = now()
        r.pop('cleared_by')
        log(r, 'autoreject: undone, back to the review list')
        work.put(r)

def cmd_autoreject(args):
    repo = args.repo or REPO
    root = work_root(args, repo)
    if args.point and not args.undo: raise Stop('--point works with --undo.')
    courses = auto_courses(args, root)
    if args.point and len(courses) != 1: raise Stop('--point needs the one outline its point is in.')
    if not courses:
        say('No courses to look at in ' + root + '. Run the run command first.'); return
    if args.dry_run: say('Dry run: nothing is changed.')
    sent = 0
    for i, (work, meta) in enumerate(courses):
        if i: say('')
        if args.undo:
            # A rewrite still in a batch would come back to a point that has moved on.
            if run_open(work): say(meta['name'] + ' (' + meta['id'] + '): a run\'s batch is still open. Run the run command to collect it, then undo.')
            else: autoreject_undo(work, meta, args.point, args.dry_run)
        else: sent += autoreject(work, meta, args.dry_run)
    if sent and not args.dry_run: say('\nNext: in the key window, run each of these courses again to rewrite them (content/README.md, step 7).')


# ---------- rebalance: wrong options as long and detailed as the right one ----------
MX = re.compile(r'\\\((.*?)\\\)')
MATRIX = re.compile(r'\\begin\{bmatrix\}(.*?)\\end\{bmatrix\}')

def matrix_rows(body):
    """The rows of a matrix's body (between \\begin{bmatrix} and \\end{bmatrix}), each a list of its entries: rows are split
    by \\\\ and entries by &, only outside braces. The same as matrixRows in content/latex.mjs."""
    rows, depth, cur, i = [[]], 0, '', 0
    while i < len(body):
        c = body[i]
        if c == '\\' and body[i + 1:i + 2] == '\\' and not depth: rows[-1].append(cur.strip()); rows.append([]); cur = ''; i += 2; continue
        if c == '\\': cur += body[i:i + 2]; i += 2; continue
        depth += c == '{'
        depth -= c == '}'
        if c == '&' and not depth: rows[-1].append(cur.strip()); cur = ''; i += 1; continue
        cur += c; i += 1
    rows[-1].append(cur.strip())
    return rows

def shown_maths(s):
    """A piece of LaTeX as it looks, roughly, one character for each character drawn: a fraction is as wide as its wider
    part, a command such as \\pi or \\le is one character. The same as shownMaths in content/latex.mjs."""
    wider = lambda m: m.group(1) if len(m.group(1)) >= len(m.group(2)) else m.group(2)
    # A matrix is as wide as its widest row, in square brackets.
    s = MATRIX.sub(lambda m: '[' + max(('  '.join(shown_maths(e) for e in row) for row in matrix_rows(m.group(1))), key=len) + ']', s)
    s = re.sub(r'\\(?:left|right)\b|\\[,;:!]|\\q?quad\b', '', s)
    s = re.sub(r'\\(?:text|mathrm|mathbb)\{([^{}]*)\}', r'\1', s)
    for _ in range(8):
        t = re.sub(r'\\[dt]?frac\{([^{}]*)\}\{([^{}]*)\}', wider, s)
        t = re.sub(r'\\binom\{([^{}]*)\}\{([^{}]*)\}', lambda m: '(' + wider(m) + ')', t)
        t = re.sub(r'\\sqrt(?:\[[^\]]*\])?\{([^{}]*)\}', r'√\1', t)
        if t == s: break
        s = t
    s = re.sub(r'\\(log|ln|sin|cos|tan|sec|csc|cot|lim|max|min|exp)(?![a-zA-Z])', r'\1', s)
    s = re.sub(r'\\[a-zA-Z]+', '#', s)
    s = re.sub(r'\\.', '#', s)
    return re.sub(r'\s+', ' ', re.sub(r'[{}^_]', '', s)).strip()

def shown_len(text):
    """How many characters an option takes on screen. Maths between \\( and \\) is measured as it is drawn (shown_maths)."""
    return len(MX.sub(lambda m: shown_maths(m.group(1)), text))

def clearly_longest(opts):
    """True when the right option (the first) is longer than every wrong option and at least LONG_MARGIN characters
    longer than their average, so a student could pick it by its length alone. Maths is measured as it looks."""
    n, rest = shown_len(opts[0]), [shown_len(o) for o in opts[1:]]
    return n > max(rest) and n - sum(rest) / len(rest) >= LONG_MARGIN

def rebalance_qs(p):
    """The questions of a point whose right option is clearly the longest: a, b, both or neither. A question whose
    options are graphs (optFigs) shows no option text, so its lengths give nothing away and it is never rebalanced."""
    return [k for k in ('a', 'b') if p[k].get('optFigs') is None and clearly_longest(p[k]['opts'])]

def rebalance_skip(rec):
    """Why a point is not rebalanced, or None if it can be (or its rewrite is waiting for the check). Only a point with a
    question that needs it is asked about."""
    if rec['stage'] != 'cleared' or not rec.get('final'): return 'not cleared yet, so it is decided on the review page first'
    rb = rec.get('rebalance')
    if rb and rb['result'] == 'checking': return None
    if rb: return 'rebalanced already'
    # You approved a sensitive point as written, so its options are not changed without you.
    if (rec.get('sensitive') or 'none') != 'none': return 'a sensitive topic'
    return None

def rebalance_needs(rec):
    """The questions of a point that need rebalancing, from the version students get (or will get, once it is cleared)."""
    p = rec.get('final') or rec.get('proposal') or rec.get('draft')
    return rebalance_qs(p) if p and rec['stage'] != 'reuse' else []

def rebalance_range(right):
    """The lengths a new wrong option may have: from 4 characters shorter than the right option to 4 longer, at most 60.
    Three wrong options in it are never clearly shorter on average. The request also asks for one at least as long as the
    right option, so across a course the right option stops being the longest more often than chance."""
    n = shown_len(right)
    return max(1, n - 4), min(60, n + 4)

def rebalance_user(course, pt, p, ks):
    card = '\n'.join(card_md(p))
    parts = [context(course, pt), '', 'Rewrite the wrong options of ' + ('question ' + ks[0] if len(ks) == 1 else 'both questions') + ' of this point.',
             '', 'Title: ' + p['title'], 'Card:', card, 'Remember: ' + p['remember']]
    for k in ks:
        q = p[k]
        lo, hi = rebalance_range(q['opts'][0])
        parts += ['', 'Question ' + k + ': ' + q['q']] + q_figs(q) + ['Right option, ' + str(shown_len(q['opts'][0])) + ' characters (keep it as it is): ' + q['opts'][0], 'Wrong options now:']
        parts += ['- ' + o + ' (' + str(shown_len(o)) + ' characters)' for o in q['opts'][1:]]
        parts += ['Why: ' + q['why'], 'Clue: ' + q['clue'], 'Write each new wrong option in ' + str(lo) + ' to ' + str(hi) + ' characters. '
                  'Make at least one of them as long as the right option or longer.']
    return '\n'.join(parts)

def rebalance_check_request(job, pt, rec, draft, n, nb):
    """A check of a point with its new options, sent to the course's checker as if it were a new point: never told the
    old options or that anything was rewritten."""
    cid = 'k_' + hashlib.sha1((job.course['id'] + pt['id'] + 'rebalance-check' + str(n) + str(nb)).encode()).hexdigest()[:24]
    req = request('check', job.course, pt, {'id': rec['id'], 'draft': draft}, None, cid, job.cfg)
    return req, {'pid': pt['id'], 'stage': 'rebalance-check', 'model': job.cfg['check']['model']}

def rebalance_requests(job, guess=False):
    """A rewrite for every cleared point with a question whose right option is clearly the longest, and a check for every
    rewrite that passed the content check. With guess, for the estimate: also the check each rewrite will need, made
    from the point as it is now, which is about the same size."""
    out, items = [], {}
    nb = len(job.work.state['batches'])
    for pt in job.course['points']:
        rec = job.work.load(pt['id'])
        if not rec or rebalance_skip(rec): continue
        rb = rec.get('rebalance')
        if rb:
            req, it = rebalance_check_request(job, pt, rec, rb['new'], rec.get('sent', {}).get('rebalance-check', 0), nb)
            out.append(req); items[req['custom_id']] = it
            continue
        ks = rebalance_qs(rec['final'])
        if not ks: continue
        n = rec.get('sent', {}).get('rebalance', 0)
        cid = 'b_' + hashlib.sha1((job.course['id'] + pt['id'] + 'rebalance' + str(n) + str(nb)).encode()).hexdigest()[:24]
        user = rebalance_user(job.course, pt, rec['final'], ks)
        out.append({'custom_id': cid, 'params': params('rebalance', job.cfg, prompt('rebalance.md'), user, obj({k: WRONG for k in ks}), MAX_TOKENS['rebalance'])})
        items[cid] = {'pid': pt['id'], 'stage': 'rebalance', 'model': job.cfg['rebalance']['model'], 'ks': ks}
        if guess:
            req, it = rebalance_check_request(job, pt, rec, rec['final'], 0, nb)
            out.append(req); items[req['custom_id']] = it
    return out, items

def rebalance_keep(work, rec, why, check=None):
    """The point keeps its old options, with the reason. A rewrite the check turned down is kept in the file too."""
    rb = rec.get('rebalance') or {}
    rec['rebalance'] = {'at': now(), 'result': 'kept', 'changed': [], 'why': rb.get('why', []) + why}
    if rb.get('new'): rec['rebalance'].update(tried=rb['new'], check=check)
    log(rec, 'rebalance: kept its old options (' + '; '.join(why) + ')'); work.put(rec)

def rebalance_collect(work, item, r, at_now, rebalanced):
    """Reads the new wrong options for one point. Each question takes them only if they are three different options
    and the right option is no longer clearly the longest. The content check then runs on every point at once, in
    rebalance_finish."""
    rec = work.load(item['pid'])
    if rec is None: return
    kind = r.result.type
    if kind == 'succeeded': charge(work, [rec], r.result.message.usage, item, at_now)
    if rebalance_skip(rec) or rec.get('rebalance'): return work.put(rec)
    m = r.result.message if kind == 'succeeded' else None
    if m and m.stop_reason == 'refusal': return rebalance_keep(work, rec, ['Claude declined to rewrite them'])
    data = answer_text(m) if m else None
    if not isinstance(data, dict):
        t = rec['rebalance_tries'] = rec.get('rebalance_tries', 0) + 1
        if t >= TRIES: return rebalance_keep(work, rec, ['the rewrite failed ' + str(TRIES) + ' times'])
        log(rec, 'rebalance: ' + ('the answer was cut off or not JSON' if m else 'the API had an error' if kind == 'errored' else 'the batch ' + kind) + ', will try again')
        return work.put(rec)
    norm = lambda s: re.sub(r'\s+', ' ', s.strip().lower())
    old, new, changed, why = rec['final'], json.loads(json.dumps(rec['final'])), [], []
    for k in item['ks']:
        wrong = (data.get(k) or {}).get('wrong') if isinstance(data.get(k), dict) else None
        if not isinstance(wrong, list) or len(wrong) != 3 or not all(isinstance(w, str) and w.strip() for w in wrong):
            why.append('question ' + k + ': the answer was not three wrong options'); continue
        # The question and the right option are copied from the old version, so they can never change.
        opts = [old[k]['opts'][0]] + [w.strip() for w in wrong]
        if len({norm(o) for o in opts}) < 4:
            why.append('question ' + k + ': two options were the same'); continue
        if clearly_longest(opts):
            why.append('question ' + k + ': the right option was still clearly the longest'); continue
        new[k]['opts'] = opts; changed.append(k)
    rebalanced[rec['id']] = (new, changed, why)
    work.put(rec)

def rebalance_finish(work, rebalanced, course, repo):
    """Runs the content check on the rebalanced points. A point that fails keeps its old options. One that passes waits
    for the checker (rebalance_check_collect), which decides whether it gets the new ones."""
    probs = check_points({pid: new for pid, (new, changed, _) in rebalanced.items() if changed}, course['kind'], repo, work.dir, course.get('subject'))
    for pid, (new, changed, why) in rebalanced.items():
        rec = work.load(pid)
        if changed and probs.get(pid):
            why, changed = why + ['the new options failed the content check: ' + '; '.join(probs[pid])], []
        if not changed:
            rebalance_keep(work, rec, why); continue
        rec['rebalance'] = {'at': now(), 'result': 'checking', 'changed': changed, 'why': why, 'new': new}
        log(rec, 'rebalance: new wrong options for question ' + ' and '.join(changed) + ', waiting for the check' + (' (' + '; '.join(why) + ')' if why else ''))
        work.put(rec)

def rebalance_check_collect(work, item, r, at_now):
    """The checker's answer on a point with its new options. They are used only if the check picks the right answer to
    both questions, finds nothing else right, no problems and no sensitive topic, and is highly sure. Anything else keeps
    the old options, with the reason."""
    rec = work.load(item['pid'])
    if rec is None: return
    kind = r.result.type
    if kind == 'succeeded': charge(work, [rec], r.result.message.usage, item, at_now)
    rb = rec.get('rebalance')
    if rec['stage'] != 'cleared' or not rb or rb['result'] != 'checking': return work.put(rec)
    m = r.result.message if kind == 'succeeded' else None
    if m and m.stop_reason == 'refusal': return rebalance_keep(work, rec, ['the check declined to answer'])
    data = answer_text(m) if m else None
    if data is None:
        t = rec['rebalance_tries'] = rec.get('rebalance_tries', 0) + 1
        if t >= TRIES: return rebalance_keep(work, rec, ['the check failed ' + str(TRIES) + ' times'])
        log(rec, 'rebalance check: ' + ('the answer was cut off or not JSON' if m else 'the API had an error' if kind == 'errored' else 'the batch ' + kind) + ', will try again')
        return work.put(rec)
    why = [w.replace('the fresh check', 'the check') for w in recheck_why(rb['new'], data)]
    if why: return rebalance_keep(work, rec, why, data)
    rec['rebalance'] = {'at': now(), 'result': 'changed', 'changed': rb['changed'], 'why': rb['why'], 'check': data,
                        'old': {k: rec['final'][k]['opts'] for k in rb['changed']}}
    rec['final'] = rb['new']
    log(rec, 'rebalance: the check agreed, new wrong options used for question ' + ' and '.join(rb['changed']))
    work.put(rec)

def rebalance_lines(recs):
    """Lines for a course's summary: what rebalance changed and what it left as it was."""
    done = [r for r in recs if r.get('rebalance')]
    if not done: return []
    changed = [r for r in done if r['rebalance']['result'] == 'changed']
    waiting = len([r for r in done if r['rebalance']['result'] == 'checking'])
    out = ['Rebalanced: ' + many_of(sum(len(r['rebalance']['changed']) for r in changed), 'question') + ' in ' + many_of(len(changed), 'point') +
           '. Kept their old options: ' + str(len(done) - len(changed) - waiting) + '.' + (' Waiting for the check: ' + str(waiting) + '.' if waiting else '')]
    why = {}
    for r in done:
        if r['rebalance']['result'] == 'checking': continue
        for w in r['rebalance']['why']:
            w = re.sub(r'^question [ab]: ', '', w); w = w.split(': ')[0] if w.startswith('the new options failed') else w
            why[w] = why.get(w, 0) + 1
    if why: out.append('Not rebalanced because (a point can have more than one reason):')
    out += ['  ' + w + ': ' + str(n) for w, n in sorted(why.items(), key=lambda x: -x[1])]
    return out

def rebalance_job(work, meta, args, repo):
    """A Job for one course's rebalance, from its work folder."""
    course = dict(meta, points=[pt for u in meta['units'] for c in u['chapters'] for pt in c['points']])
    if 'syllabus' not in meta: course['syllabus'] = outline_syllabus(meta['id'], args, repo)
    name = work.state.get('settings') or OLD_COURSE
    cfg = dict(SETTINGS[name], trial=False, rebalance=REBALANCE)
    cfg['rebalance-check'] = cfg['check']
    job = Job(repo, None, course, work, cfg, name)
    job.saved, job.requests = name, lambda: rebalance_requests(job)
    return job

def up_cents(usd):
    """Dollars rounded up to the cent, for a number to pass to --max-dollars."""
    return '{:.2f}'.format(-(-round(usd * 1e6) // 10000) / 100)

def cmd_rebalance(args):
    if args.max_dollars is None and args.max_new_dollars is None and not args.dry_run:
        raise Stop('Add --max-new-dollars, the most this rebalance may spend, or --max-dollars, the most these courses may cost in total, '
                   'counting what earlier runs spent. Run it with --dry-run first to see the estimate.')
    repo = args.repo or REPO
    root = work_root(args, repo)
    courses = auto_courses(args, root)
    if not courses:
        say('No courses to rebalance in ' + root + '. Run the run command first.'); return
    if args.dry_run: say('Dry run: nothing is sent or changed.')
    exact = bool(os.environ.get('ANTHROPIC_API_KEY'))
    api = client() if exact or not args.dry_run else None
    jobs, highs, total = [], [], [0, 0]
    for i, (work, meta) in enumerate(courses):
        if i: say('')
        say(meta['name'] + ' (' + meta['id'] + '):')
        if run_open(work):
            say('  A run\'s batch is still open. Run the run command to collect it, then rebalance.'); continue
        job = rebalance_job(work, meta, args, repo)
        recs = [r for r in (work.load(pt['id']) for pt in job.course['points']) if r]
        reqs, items = rebalance_requests(job, guess=True)
        rewrites = [items[q['custom_id']] for q in reqs if items[q['custom_id']]['stage'] == 'rebalance']
        waiting = [r['id'] for r in recs if (r.get('rebalance') or {}).get('result') == 'checking']
        say('  Questions where the right option is clearly the longest: ' + str(sum(len(it['ks']) for it in rewrites)) + ', in ' + many_of(len(rewrites), 'point') + '.')
        for it in rewrites: say('    ' + it['pid'] + ' (question ' + ' and '.join(it['ks']) + ')')
        if waiting:
            say('  Rewritten already, waiting for the check: ' + str(len(waiting)) + '.')
            for pid in waiting: say('    ' + pid)
        skipped = {}
        for r in recs:
            why = rebalance_skip(r) if rebalance_needs(r) else None
            if why: skipped[why] = skipped.get(why, 0) + 1
        if skipped:
            say('  Not rebalanced:')
            for w, n in sorted(skipped.items(), key=lambda x: -x[1]): say('    ' + w + ': ' + str(n))
        open_ = any(not b.get('collected') for b in work.state['batches']) or work.state.get('sending')
        if open_: say('  A batch sent before is still open. It is collected first.')
        if not reqs and not open_: continue
        lo = hi = 0
        if reqs:
            cost = request_costs(request_tokens(api, reqs, items), reqs, items, job.cfg, False)
            part = lambda stage: [c for q, c in zip(reqs, cost) if items[q['custom_id']]['stage'] == stage]
            lo, hi = sum(c[0] for c in cost), sum(c[1] for c in cost)
            say('  Estimate' + ('' if exact else ' (rough: set the API key for an exact count of the prompts)') + ': ' + money(lo) + ' to ' + money(hi) + ', in batches.')
            rw, ck = part('rebalance'), part('rebalance-check')
            if rw: say('    Rewrites: ' + money(sum(c[0] for c in rw)) + ' to ' + money(sum(c[1] for c in rw)) + ', ' +
                       MODEL_NAMES[REBALANCE['model']] + ', ' + REBALANCE['effort'] + ' effort.')
            say('    Checks: ' + money(sum(c[0] for c in ck)) + ' to ' + money(sum(c[1] for c in ck)) + ', ' + MODEL_NAMES[job.cfg['check']['model']] + ', ' +
                job.cfg['check']['effort'] + ' effort, at most one for each point' + (' (counted as if every rewrite passes the content check)' if rw else '') + '.')
        say('  Spent on this course so far: ' + money(work.state['spent']['usd']) + '.')
        jobs.append(job); highs.append(hi); total = [total[0] + lo, total[1] + hi]
    if len(jobs) > 1: say('\nEstimate for all ' + str(len(jobs)) + ' courses: ' + money(total[0]) + ' to ' + money(total[1]) + '.')
    if not jobs:
        say('\nNothing to rebalance.'); return
    spent = sum(j.work.state['spent']['usd'] for j in jobs)
    say(('\n' if len(jobs) > 1 else '') + 'Spent on ' + ('these courses' if len(jobs) > 1 else 'this course') + ' so far: ' + money(spent) +
        '. --max-dollars counts that. To allow up to the highest estimate, pass --max-new-dollars ' + up_cents(total[1]) +
        ', which is the same as --max-dollars ' + up_cents(spent + total[1]) + '.')
    if args.dry_run: return
    limit = args.max_dollars if args.max_dollars is not None else spent + args.max_new_dollars
    if spent + total[1] > limit:
        raise Stop('Not sent: the rewrites and their checks could cost up to ' + money(total[1]) + ', and only ' + money(max(0, limit - spent)) +
                   ' is left under the limit. Raise it to go on, so no rewrite is paid for without its check.')
    if len(jobs) == 1: jobs[0].limit = limit
    else:
        for j, s_ in zip(jobs, shares(jobs, highs, limit)):
            j.limit = s_
            say('  ' + j.label + ': it may spend up to ' + money(s_ - j.work.state['spent']['usd']) + ' more.')
    say('')
    drive(api, jobs, args, many=len(jobs) > 1)
    if any((r.get('rebalance') or {}).get('result') == 'changed' for j in jobs for r in (j.work.load(pt['id']) for pt in j.course['points']) if r):
        say('Next: publish each course again, so the new options go into src/ (content/README.md, step 9).')


# ---------- feedback from students: Could we improve this? ----------
# Students flag a card or a question in the app (src/83-feedback.js). The owner downloads the feedback as CSV from
# the Supabase dashboard (moderation.feedback_by_point, in supabase/feedback.sql) and runs
#   python3 content/pipeline.py feedback import FILE
# Each point the content pipeline made goes back to the review list with the feedback beside it. A cleared point keeps
# its published version (live), so students still see it and its chapter stays in the app until the owner decides.
# No API calls, keys or secrets. Importing the same file again adds nothing: each piece of feedback has its id.
#
# Students' notes never go into content/work, which is committed to this public repository. A point's file keeps only
# each piece's id (the database's number for it, so nothing is imported twice) and its reason. Everything else (the
# note, the part, the day, the course and the app's version) goes into one local file, FEEDBACK_LOCAL, which .gitignore
# keeps out of git. The review page reads it. On another computer, or if it is deleted, the page shows the reasons only.
FEEDBACK_LOCAL = os.path.join('content', 'local', 'feedback.json')
FEEDBACK_KEPT = ('id', 'reason')
FEEDBACK_REASONS = {'wrong': 'The answer is wrong', 'unclear': 'The question is unclear', 'typo': 'There\u2019s a typo', 'other': 'Something else'}
FEEDBACK_PART = re.compile(r'card|card ([1-9]|1[0-9]|20)|a|b|example|question')

def part_words(part):
    """Which part a piece of feedback is about, in words."""
    if part == 'card': return 'the card'
    if part.startswith('card '): return 'card line ' + part[5:]
    return {'a': 'question a (the check question)', 'b': 'question b (the practice question)', 'example': 'the worked example', 'question': 'a question'}.get(part, part)

def feedback_rows(path):
    """The feedback in a CSV file: {point id: [{id, at, part, reason, note, course, version}]}, and the rows skipped.
    It reads the view as the dashboard exports it (a point and its items as JSON), or one row per piece of feedback
    (the table, with id, at, point, part, reason, note, course and version)."""
    csv.field_size_limit(min(sys.maxsize, 2 ** 31 - 1))
    try:
        with open(path, encoding='utf-8-sig', newline='') as f: rows = list(csv.DictReader(f))
    except (OSError, UnicodeDecodeError, csv.Error) as e:
        raise Stop('Could not read ' + path + ': ' + str(e))
    found, skipped = {}, []
    def item(pid, x, where):
        x = {k: (x.get(k) if x.get(k) not in ('', None, 'NULL', 'null') else None) for k in ('id', 'at', 'part', 'reason', 'note', 'course', 'version')}
        if not re.fullmatch(r'[a-z0-9-]{1,80}', pid or '') or not x['id'] or x['reason'] not in FEEDBACK_REASONS or not FEEDBACK_PART.fullmatch(x['part'] or ''):
            skipped.append(where); return
        x['id'] = str(x['id']).strip()
        if x['note']: x['note'] = str(x['note'])[:300]
        found.setdefault(pid, [])
        if all(y['id'] != x['id'] for y in found[pid]): found[pid].append(x)
    for n, r in enumerate(rows, 2):
        r = {(k or '').strip().lower(): (v.strip() if isinstance(v, str) else v) for k, v in r.items()}
        pid = r.get('point')
        if r.get('items'):
            try: its = json.loads(r['items'])
            except ValueError: skipped.append('line ' + str(n)); continue
            for x in its if isinstance(its, list) else []:
                if isinstance(x, dict): item(pid, x, 'line ' + str(n))
        elif r.get('reason'):
            item(pid, r, 'line ' + str(n))
        else:
            skipped.append('line ' + str(n))
    if not rows or (not found and not skipped):
        raise Stop(path + ' has no feedback in it. Download moderation.feedback_by_point as CSV (content/README.md, step 15).')
    for pid in found: found[pid].sort(key=lambda x: x['at'] or '', reverse=True)
    return found, skipped

def feedback_local_path(repo):
    return os.path.join(repo, FEEDBACK_LOCAL)

def feedback_local(repo):
    """The local file's pieces of feedback, by id: {id: {id, at, part, reason, note, course, version, point}}."""
    data = read_json(feedback_local_path(repo))
    return data if isinstance(data, dict) else {}

def feedback_shown(items, local):
    """A point's feedback for the review page: what its file keeps, with the details from the local file put back."""
    return [dict(local.get(str(x.get('id'))) or {}, **x) for x in items or []]

def feedback_owner(root, pid):
    """The course and record of the point the content pipeline made with this id, or (None, None). Trials are left out."""
    for cid in sorted(os.listdir(root)) if os.path.isdir(root) else []:
        meta = read_json(os.path.join(root, cid, 'course.json'))
        if not meta or meta.get('trial_of'): continue
        rec = Work(root, cid).load(pid)
        if rec and rec['stage'] != 'reuse': return cid, rec
    return None, None

def feedback_import(args, repo):
    root = work_root(args, repo)
    found, skipped = feedback_rows(args.file)
    dry = args.dry_run
    sent, added, waiting, by_hand, old = [], [], [], [], 0
    local = feedback_local(repo)
    for pid, items in found.items():
        for x in items: local[x['id']] = dict(x, point=pid)
    when = lambda x: (local.get(str(x.get('id'))) or {}).get('at') or ''
    for pid, items in sorted(found.items()):
        cid, rec = feedback_owner(root, pid)
        if not rec:
            by_hand.append((pid, items)); continue
        seen = {str(x.get('id')) for x in (rec.get('feedback') or []) + (rec.get('feedback_done') or [])}
        new = [x for x in items if x['id'] not in seen]
        old += len(items) - len(new)
        if not new: continue
        # Only the id and the reason go into the point's file. The note and the rest are in the local file.
        kept = [{k: x[k] for k in FEEDBACK_KEPT} for x in new]
        rec['feedback'] = sorted((rec.get('feedback') or []) + kept, key=when, reverse=True)
        words = ', '.join(sorted({FEEDBACK_REASONS[x['reason']].lower() for x in new}))
        if rec['stage'] == 'cleared':
            # Back to the review list, as it is now. Students keep seeing this version until it is cleared again.
            rec['live'] = rec.get('live') or rec['final']
            for k in DRAFT_KEYS + ['cleared_by']: rec.pop(k, None)
            rec.update(stage='review', draft=copy.deepcopy(rec['final']), local=[])
            log(rec, 'student feedback: back to the review list (' + many_of(len(new), 'piece') + ' of feedback: ' + words + ')')
            sent.append((cid, pid, new))
        elif rec['stage'] in ('review', 'match-review', 'failed'):
            log(rec, 'student feedback added (' + many_of(len(new), 'piece') + ': ' + words + ')')
            added.append((cid, pid, new))
        else:
            log(rec, 'student feedback added while it is ' + STAGE_WORDS.get(rec['stage'], rec['stage']))
            waiting.append((cid, pid, new, rec['stage']))
        if not dry: Work(root, cid).put(rec)
    if not dry: write_json(feedback_local_path(repo), local)
    say(('Would import' if dry else 'Imported') + ' feedback from ' + args.file + ': ' + many_of(sum(len(v) for v in found.values()), 'piece') +
        ' on ' + many_of(len(found), 'point') + '.')
    def show(head, items):
        say('  ' + head)
        for x in items:
            say('    ' + FEEDBACK_REASONS[x['reason']] + ', ' + part_words(x['part']) + (' (' + x['course'] + ')' if x.get('course') else '') + (': ' + x['note'] if x.get('note') else ''))
    if sent:
        say('\nBack to the review list (' + str(len(sent)) + '). Students see the published version until you decide:')
        for cid, pid, new in sent: show(pid + ' in ' + cid, new)
    if added:
        say('\nAdded to points already waiting for you (' + str(len(added)) + '):')
        for cid, pid, new in added: show(pid + ' in ' + cid, new)
    if waiting:
        say('\nKept with points being written or checked now (' + str(len(waiting)) + '). The feedback shows if the point comes to the review list:')
        for cid, pid, new, stage in waiting: say('  ' + pid + ' in ' + cid + ', ' + STAGE_WORDS.get(stage, stage))
    if by_hand:
        say('\nNot made by the content pipeline (' + str(len(by_hand)) + '): NSW Economics, the Economics bank (econ-points.js) and Maths are written by hand. Change these in src/ yourself:')
        for pid, items in by_hand: show(pid, items)
    if old: say('\nAlready imported before, so left as they are: ' + many_of(old, 'piece') + '.')
    if skipped: say('\nSkipped, not in the shape the dashboard exports: ' + ', '.join(skipped[:10]) + (' and ' + str(len(skipped) - 10) + ' more' if len(skipped) > 10 else '') + '.')
    if dry: say('\nA dry run: nothing was changed.')
    else: say('\nStudents\u2019 notes are kept only on this computer, in ' + FEEDBACK_LOCAL + ', which git never commits.')
    if not dry and (sent or added): say('\nNext: python3 content/pipeline.py review, then publish each course you change (content/README.md, step 15).')

def cmd_feedback(args):
    if args.action != 'import': raise Stop('Use: feedback import FILE')
    feedback_import(args, args.repo or REPO)


# ---------- the review page ----------
def review_items(root, repo):
    """Every point waiting for the owner, in every course in the work folder. Trials are left out: they never publish."""
    d = dump(repo)
    local = feedback_local(repo)
    courses, items = [], []
    for cid in sorted(os.listdir(root)) if os.path.isdir(root) else []:
        meta = read_json(os.path.join(root, cid, 'course.json'))
        if not meta or meta.get('trial_of'): continue
        work = Work(root, cid)
        tally = {}
        for ui, u in enumerate(meta['units']):
            for ci, c in enumerate(u['chapters']):
                for pt in c['points']:
                    rec = work.load(pt['id'])
                    if not rec: continue
                    tally[rec['stage']] = tally.get(rec['stage'], 0) + 1
                    if rec['stage'] not in ('review', 'match-review', 'failed'): continue
                    # The Opus match check's answer when there was one, or else the first look's.
                    match = rec.get('confirm') or rec.get('match') or {}
                    items.append({'course': cid, 'courseName': meta['name'], 'unit': 'Unit ' + str(ui + 1) + ': ' + u['title'],
                                  'chapter': 'Chapter ' + str(ci + 1) + ': ' + c['title'], 'id': rec['id'], 'title': pt['title'], 'brief': pt['brief'],
                                  'stage': rec['stage'], 'draft': rec.get('draft'), 'proposal': rec.get('proposal'),
                                  'proposalProblems': rec.get('proposal_problems') or [], 'flags': rec.get('flags') or [],
                                  'summary': (rec.get('check') or {}).get('summary'), 'sure': (rec.get('check') or {}).get('sure'),
                                  'sensitive': rec.get('sensitive'), 'local': rec.get('local') or [], 'error': rec.get('error'),
                                  'spot': bool(rec['stage'] == 'review' and (rec.get('auto') or {}).get('spot')),
                                  'spotBy': (rec.get('auto') or {}).get('by', 'autoreview'),
                                  'recheck': recheck_item(rec.get('recheck')),
                                  'writtenBy': rec.get('written_by'), 'checkedBy': rec.get('checked_by'),
                                  'claudeCode': cc_left_item(rec),
                                  'feedback': feedback_shown(rec.get('feedback'), local), 'live': bool(rec.get('live')),
                                  'match': dict(match, point=bank_point(d, match['same']), usedIn=used_text(d, match['same']),
                                                by=MODEL_NAMES.get(match.get('model'), '')) if match.get('same') else None})
        courses.append({'id': cid, 'name': meta['name'], 'counts': tally})
    return {'courses': courses, 'items': items, 'trials': len(trials(root))}

def cc_left_item(rec):
    """What the review page shows when the Claude Code reviewer looked at a point and left it for the owner."""
    e = cc_last(rec)
    if not e or e.get('result') != 'left': return None
    return {'decision': e['decision'], 'sure': e['sure'], 'reason': e['reason'], 'why': e.get('why')}

def recheck_item(rc):
    """What the review page shows of a fresh check of the fix."""
    if not rc: return None
    c = rc.get('check') or {}
    return {'result': rc['result'], 'why': rc['why'], 'flags': rc.get('flags') or [], 'summary': c.get('summary'), 'sure': c.get('sure')}

def decide(root, repo, body, by='owner'):
    """Saves one decision from the review page (by the owner) or from the Claude Code reviewer (by claude-code).
    Returns {ok, message, problems}."""
    cid, pid, action = body.get('course'), body.get('id'), body.get('action')
    if not cid or cid not in os.listdir(root) or not re.fullmatch(r'[a-z0-9-]+', pid or ''): return {'ok': False, 'message': 'Unknown point.'}
    meta = read_json(os.path.join(root, cid, 'course.json'))
    if not meta or meta.get('trial_of'): return {'ok': False, 'message': 'A trial is for comparing only. Nothing in it is reviewed or published.'}
    work = Work(root, cid)
    rec = work.load(pid)
    if not rec or rec['stage'] not in ('review', 'match-review', 'failed'): return {'ok': False, 'message': 'This point is not waiting for review.'}
    spot = rec['stage'] == 'review' and (rec.get('auto') or {}).get('spot')
    res = decide_rec(rec, body, by, lambda p: check_points({pid: p}, meta['kind'], repo, work.dir, meta.get('subject')).get(pid, []))
    if res['ok']:
        work.put(rec)
        if spot: auto_answer(work, pid, action, by)
    return res

def decide_rec(rec, body, by='owner', content_check=None):
    """Makes one review decision on a point's record, without saving it. by is owner or claude-code: the point is
    marked cleared_by it, and its log says who decided. content_check runs the content check on an edited point."""
    action = body.get('action')
    spot = rec['stage'] == 'review' and (rec.get('auto') or {}).get('spot')
    def done(text):
        if spot and rec.get('auto'): rec['auto']['owner' if by == 'owner' else 'claude_code'] = action
        log(rec, ('review: ' if by == 'owner' else 'claude-code review: ') + text + (' (a spot check)' if spot else ''))
        # Student feedback on the point is answered by this decision: it moves to the point's history.
        if rec.get('feedback'):
            rec.setdefault('feedback_done', []).extend(dict(x, decided=now(), decision=text, by=by) for x in rec.pop('feedback'))
        return {'ok': True, 'message': text}
    if rec['stage'] == 'match-review':
        m = rec.get('confirm') or rec.get('match') or {}
        if action == 'reuse':
            rec.update(stage='reuse', reuse=m['same'], matched={'verdict': 'reuse', 'from': m['same'], 'by': by, 'at': now()})
            if by != 'owner': rec['cleared_by'] = by
            return done('reusing ' + m['same'])
        if action == 'adapt':
            start_adapt(rec, m['same'], body.get('changes') or m.get('changes'), by)
            if by != 'owner': rec['cleared_by'] = by
            return done('adapting ' + m['same'] + ' on the next run')
        if action == 'reject':
            rec.update(stage='write', match_rejected=True)
            if by != 'owner': rec['cleared_by'] = by
            return done('match rejected, to be written')
        return {'ok': False, 'message': 'Reuse, adapt or reject this match.'}
    if action == 'approve':
        if not rec.get('draft'): return {'ok': False, 'message': 'There is nothing written to approve. Edit it, or reject it with a note.'}
        if rec.get('local'): return {'ok': False, 'message': 'This version fails the content check. Use Edit to fix it first.', 'problems': rec['local']}
        rec.update(stage='cleared', final=rec['draft'], cleared_by=by); return done('approved as written')
    if action == 'fix':
        if not rec.get('proposal'): return {'ok': False, 'message': 'There is no suggested fix.'}
        if rec.get('proposal_problems'): return {'ok': False, 'message': 'The fix fails the content check. Use Edit to fix it first.', 'problems': rec['proposal_problems']}
        rec.update(stage='cleared', final=rec['proposal'], cleared_by=by); return done('approved with the fix')
    if action == 'edit' and by == 'owner':
        p = body.get('point')
        try:
            # The figures come along when there are any (cardFigs, and fig or optFigs on a question): the content check
            # holds them to the format like the rest.
            q = lambda x, ks: dict({k: x[k] for k in ks}, **{k: x[k] for k in ('fig', 'optFigs') if x.get(k) is not None})
            p = dict({'title': p['title']}, **({'summary': p['summary'].strip()} if (p.get('summary') or '').strip() else {}), card=p['card'],
                     **({'cardFigs': p['cardFigs']} if p.get('cardFigs') else {}),
                     remember=p['remember'], a=q(p['a'], ['q', 'opts', 'why', 'clue']), b=q(p['b'], ['d', 'q', 'opts', 'why', 'clue']))
        except (KeyError, TypeError):
            return {'ok': False, 'message': 'The edited point is missing a part.'}
        probs = content_check(p)
        if probs: return {'ok': False, 'message': 'The content check found problems. Fix them and save again.', 'problems': probs}
        rec.update(stage='cleared', final=p, cleared_by='owner', edited=True); return done('edited and approved')
    if action == 'reject':
        note = (body.get('note') or '').strip()[:1000]
        reject(rec, rec.get('draft'), note)
        rec.pop('cleared_by', None)   # a rewrite autoreject asked for is decided now, so --undo leaves it
        if by != 'owner': rec['cleared_by'] = by
        return done('rejected, to be written again' + (' with a note' if note else ''))
    return {'ok': False, 'message': 'Unknown action.'}

def trials(root):
    """The trial folders whose course has a work folder too: [(trial name, its course.json, the course's course.json)]."""
    out = []
    for name in sorted(os.listdir(root)) if os.path.isdir(root) else []:
        meta = read_json(os.path.join(root, name, 'course.json'))
        if not meta or not meta.get('trial_of'): continue
        base = read_json(os.path.join(root, meta['trial_of'], 'course.json'))
        if base and not base.get('trial_of'): out.append((name, meta, base))
    return out

def side(rec):
    """One run's version of a point, for the Compare tab."""
    if not rec or rec['stage'] == 'reuse': return None
    p = rec.get('final') or rec.get('proposal') or rec.get('draft')
    return {'point': p, 'which': 'final' if rec.get('final') else 'the fix' if rec.get('proposal') else 'draft', 'stage': STAGE_WORDS.get(rec['stage'], rec['stage']),
            'clearedBy': rec.get('cleared_by') if rec['stage'] == 'cleared' else None, 'flags': rec.get('flags') or [], 'summary': (rec.get('check') or {}).get('summary'),
            'screen': (rec.get('screen') or {}).get('summary'), 'screenPassed': bool(rec.get('screen_passed')), 'toOpus': rec.get('to_opus'),
            'usd': round(sum((rec.get('usd') or {}).values()), 4) if rec.get('usd') else None}

def compare_items(root):
    """Every trial next to its course: each point's two versions, the numbers for both runs, and the owner's picks."""
    out = []
    for name, meta, base in trials(root):
        A, B = Work(root, meta['trial_of']), Work(root, name)
        picks = read_json(os.path.join(B.dir, 'compare.json'), {})
        pts = [dict(pt, chapter='Chapter ' + str(ci + 1) + ': ' + c['title']) for u in meta['units'] for ci, c in enumerate(u['chapters']) for pt in c['points']]
        pairs = [{'id': pt['id'], 'title': pt['title'], 'chapter': pt['chapter'], 'a': side(A.load(pt['id'])), 'b': side(B.load(pt['id'])), 'pick': picks.get(pt['id'])}
                 for pt in pts]
        num = lambda w, s: dict({k: v for k, v in stats(w, pts).items() if k != 'pointUsd'}, settings=w.state.get('settings') or (OLD_COURSE if w.existed else NEW_COURSE))
        out.append({'trial': name, 'base': meta['trial_of'], 'name': base['name'], 'a': num(A, 'a'), 'b': num(B, 'b'), 'pairs': pairs})
    return {'trials': out}

def pick(root, body):
    """Saves the owner's pick for one point on the Compare tab: a (the course), b (the trial), same, or none."""
    name, pid, choice = body.get('trial'), body.get('id'), body.get('pick')
    found = [t for t in trials(root) if t[0] == name]
    if not found or choice not in ('a', 'b', 'same', None): return {'ok': False, 'message': 'Unknown trial or pick.'}
    if pid not in {pt['id'] for u in found[0][1]['units'] for c in u['chapters'] for pt in c['points']}: return {'ok': False, 'message': 'Unknown point.'}
    path = os.path.join(root, name, 'compare.json')
    picks = read_json(path, {})
    if choice: picks[pid] = choice
    else: picks.pop(pid, None)
    write_json(path, picks)
    return {'ok': True}

def review_server(root, repo, port):
    token = secrets.token_urlsafe(24)
    with open(os.path.join(HERE, 'review', 'index.html'), encoding='utf-8') as f: page = f.read().replace('{{TOKEN}}', token)
    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a): pass
        def allowed(self):
            # Only this computer, and only this page: the Host must be this server, and each change carries the
            # page's token, so another website open in the browser cannot change anything.
            host = (self.headers.get('Host') or '').split(':')[0]
            return host in ('127.0.0.1', 'localhost')
        def send(self, code, body, kind='application/json'):
            data = body if isinstance(body, bytes) else body.encode('utf-8') if isinstance(body, str) else json.dumps(body, ensure_ascii=False).encode('utf-8')
            self.send_response(code)
            self.send_header('Content-Type', kind + ('' if isinstance(body, bytes) else '; charset=utf-8'))
            self.send_header('Cache-Control', 'no-store')
            self.end_headers(); self.wfile.write(data)
        def do_GET(self):
            if not self.allowed(): return self.send(403, {'ok': False})
            path = urllib.parse.urlparse(self.path).path
            if path == '/': return self.send(200, page, 'text/html')
            # MathLive, which draws the maths written in LaTeX, from the app's own copy in lab/mathlive: only its script
            # and its fonts, by name, so no other file on the computer can be asked for.
            m = re.fullmatch(r'/mathlive/(mathlive\.min\.js|fonts/[A-Za-z0-9_-]+\.woff2)', path)
            if m:
                f = os.path.join(repo, 'lab', 'mathlive', *m.group(1).split('/'))
                if not os.path.isfile(f): return self.send(404, {'ok': False})
                with open(f, 'rb') as fh: return self.send(200, fh.read(), 'text/javascript' if f.endswith('.js') else 'font/woff2')
            # The app's figure code, to draw a point's graphs as the app does: the Maths Lab's reader, then src/06-figure.js.
            if path == '/figure.js':
                code = ''.join(open(os.path.join(repo, *f), encoding='utf-8').read() + '\n' for f in (('lab', 'maths.js'), ('src', '06-figure.js')))
                # The picture records, as build.py puts them in, so the page shows each picture at its size with its credit.
                pics = json.dumps(pic_records(repo), ensure_ascii=False).replace('</', '<\\/')
                code = code.replace('/*PICS*/{"images": {}, "diagrams": {}}/*PICS-END*/', '/*PICS*/' + pics + '/*PICS-END*/')
                return self.send(200, code, 'text/javascript')
            # The picture files a figure shows (pictures/diagrams and pictures/images), and nothing else from the repository.
            m = re.fullmatch(r'/pictures/(diagrams/[a-z0-9-]+\.svg|images/[a-z0-9-]+\.(?:jpg|png|webp))', path)
            if m:
                f = os.path.join(repo, 'pictures', *m.group(1).split('/'))
                if not os.path.isfile(f): return self.send(404, {'ok': False})
                kind = {'svg': 'image/svg+xml', 'jpg': 'image/jpeg', 'png': 'image/png', 'webp': 'image/webp'}[f.rsplit('.', 1)[1]]
                with open(f, 'rb') as fh: return self.send(200, fh.read(), kind)
            if path in ('/api/items', '/api/compare'):
                if self.headers.get('X-Review-Token') != token: return self.send(403, {'ok': False})
                try: return self.send(200, review_items(root, repo) if path == '/api/items' else compare_items(root))
                except Stop as e: return self.send(500, {'ok': False, 'message': str(e)})
            self.send(404, {'ok': False})
        def do_POST(self):
            if not self.allowed() or self.headers.get('X-Review-Token') != token: return self.send(403, {'ok': False, 'message': 'Refused.'})
            path = urllib.parse.urlparse(self.path).path
            if path not in ('/api/decide', '/api/pick'): return self.send(404, {'ok': False})
            try:
                body = json.loads(self.rfile.read(min(int(self.headers.get('Content-Length') or 0), 200000)).decode('utf-8'))
                return self.send(200, decide(root, repo, body) if path == '/api/decide' else pick(root, body))
            except (ValueError, Stop) as e:
                return self.send(400, {'ok': False, 'message': str(e)})
    return http.server.HTTPServer(('127.0.0.1', port), Handler)

def cmd_review(args):
    repo = args.repo or REPO
    root = work_root(args, repo)
    server = review_server(root, repo, args.port)
    url = 'http://localhost:' + str(server.server_address[1]) + '/'
    say('The review page is at', url, '(only on this computer). Leave this window open while you review, and press Ctrl+C to stop.')
    if not args.no_browser:
        import webbrowser
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        say('\nStopped the review page. Your decisions are saved.')


# ---------- Claude Code: steps a Claude Code session does instead of the API ----------
# These use the owner's Claude plan, not the API key, and make no API calls. Each step has two commands: export writes a
# task file for each point into content/work/_claude-code/<step>/, a Claude Code session answers each task with a JSON
# file next to it, and import reads the answers and puts each point back into the normal flow.
#   write   the points waiting for a rewrite (rejected by the owner, by autoreject or by the Claude Code reviewer, or
#           failing the content check), with the same prompt the API writer would get. Import runs the content check,
#           records the version as written by claude-code, and sends the point to the Claude Code check. run leaves it.
#   check   the points Claude Code wrote, with the same prompt the API checker gets. A separate subagent answers each
#           task, seeing only its task file: never the writer's reasoning, and never told the point was rewritten.
#           Import records the answer as an Opus check is recorded, so autoreview, recheck and autoreject work as usual.
#   review  the points in the review list it may decide: spot checks, possible matches and flagged points with a fix
#           that passes the content check. Never a sensitive topic, an English course, or a point the owner sent back.
#           Import applies only highly sure decisions, as the review page would, marked cleared_by claude-code.
CC_DIR = '_claude-code'          # a folder name no course id can have, so the commands that read every course skip it
CC_STAGES = ('cc-check',)        # waiting for a Claude Code step: run never sends these to the API
REVIEW_SCHEMA = obj({'decision': {'type': 'string', 'enum': ['fix', 'approve', 'reject', 'reuse', 'adapt', 'new', 'leave']},
                     'sure': {'type': 'string', 'enum': ['high', 'medium', 'low']}, 'reason': STR, 'note': STR,
                     'changes': {'type': 'array', 'items': STR}})
CC_ALLOWED = {'review': ['fix', 'approve', 'reject', 'leave'], 'match-review': ['reuse', 'adapt', 'new', 'leave']}
CC_DECISION = {'fix': 'used the fix', 'approve': 'approved as written', 'reject': 'rejected, to be written again', 'reuse': 'reused the bank point',
               'adapt': 'adapted the bank point', 'new': 'wrote a new point'}

def fits(data, schema, where='the answer'):
    """What is wrong with some data against one of the JSON shapes above. An empty list means it fits. The API holds
    its answers to the shape; a Claude Code answer is held to it here."""
    t, out = schema.get('type'), []
    if t == 'object':
        if not isinstance(data, dict): return [where + ' must be a JSON object']
        if 'properties' not in schema: return []
        out += [where + ' is missing ' + k for k in schema.get('required', []) if k not in data]
        out += [where + ' has ' + k + ', which is not part of the shape' for k in data if k not in schema['properties']]
        for k, s in schema['properties'].items():
            if k in data: out += fits(data[k], s, where + '.' + k)
        return out
    if t == 'array':
        if not isinstance(data, list): return [where + ' must be a list']
        return [p for i, x in enumerate(data) for p in fits(x, schema['items'], where + '[' + str(i) + ']')]
    if t == 'string' and not isinstance(data, str): return [where + ' must be text']
    if t == 'integer' and (not isinstance(data, int) or isinstance(data, bool)): return [where + ' must be a whole number']
    if t == 'boolean' and not isinstance(data, bool): return [where + ' must be true or false']
    if 'enum' in schema and data not in schema['enum']: return [where + ' must be one of ' + ', '.join(map(str, schema['enum']))]
    return []

def cc_hash(*texts):
    return hashlib.sha1('\n\0\n'.join(texts).encode('utf-8')).hexdigest()[:16]

def cc_state(rec):
    """A point's record as a hash, leaving out its log and its Claude Code history, to tell whether it changed."""
    return cc_hash(json.dumps({k: v for k, v in rec.items() if k not in ('log', 'claude_code')}, ensure_ascii=False, sort_keys=True))

def cc_folder(args, repo, step):
    return os.path.join(work_root(args, repo), CC_DIR, step)

def shown(path):
    """A path to print: from the current folder when it is inside it, with forward slashes, which every shell takes."""
    try:
        p = os.path.relpath(path)
    except ValueError:
        # On Windows a path on another drive (D: when the current folder is on C:) has no relative form.
        p = '..'
    return (path if p.startswith('..') else p).replace(os.sep, '/')

def cc_job(work, meta, args, repo, d):
    """A Job for one course from its work folder, as recheck makes one, with the banks for the writer's examples."""
    course = dict(meta, points=[pt for u in meta['units'] for c in u['chapters'] for pt in c['points']])
    if 'syllabus' not in meta: course['syllabus'] = outline_syllabus(meta['id'], args, repo)
    name = work.state.get('settings') or OLD_COURSE
    return Job(repo, d, course, work, dict(SETTINGS[name], trial=False), name)

def cc_tasks(folder):
    return read_json(os.path.join(folder, 'tasks.json'))

def cc_start(folder, step):
    """Empties a step's folder for a new export. Stops if answers are waiting to be imported, so none is lost."""
    t = cc_tasks(folder) or {}
    waiting = [x for x in t.get('tasks', []) if os.path.exists(os.path.join(folder, x['answer']))]
    if waiting:
        raise Stop(many_of(len(waiting), 'answer') + ' in ' + shown(folder) + ' ' + ('is' if len(waiting) == 1 else 'are') + ' waiting to be imported. '
                   'Run py content/pipeline.py cc-' + step + ' import first. To throw them away instead, delete that folder.')
    if os.path.isdir(folder): shutil.rmtree(folder)

def cc_read(path):
    """A JSON answer, allowing for a ```json fence around it. Returns (data, problems)."""
    with open(path, encoding='utf-8') as f: text = f.read().strip()
    text = re.sub(r'^```(?:json)?\s*|\s*```$', '', text)
    try:
        return json.loads(text), []
    except ValueError as e:
        return None, ['the answer is not valid JSON: ' + str(e)]

def point_md(p, right=True):
    """A point as plain text lines, with the right option marked, for a review task."""
    out = ['Title: ' + p['title']] + (['Summary: ' + p['summary']] if p.get('summary') else []) + ['Card:'] + card_md(p) + ['Remember: ' + p['remember']]
    for k in 'ab':
        q = p[k]
        out += ['', 'Question ' + k + (' (difficulty ' + str(q['d']) + ')' if 'd' in q else '') + ': ' + q['q']] + q_figs(q)
        figs = q.get('optFigs') if isinstance(q.get('optFigs'), list) else []
        for i, o in enumerate(q['opts']):
            out.append('- ' + o + (' (right)' if right and i == 0 else ''))
            if i < len(figs): out.append('  Its graph, as data: ' + fig_text(figs[i]))
        out += ['Why: ' + q['why'], 'Clue: ' + q['clue']]
    return out

def answer_md(answer, schema, what):
    return ['## Your answer', '', what, '', 'Write it, as JSON only with no other text, to:', answer, '', 'The shape, as a JSON schema:', '',
            json.dumps(schema, ensure_ascii=False, separators=(',', ':'))]

def cc_rewrite(rec):
    """True for a point waiting for a rewrite: rejected, or written again because its last version failed the content check."""
    return rec['stage'] == 'write' and ('rejected' in rec or bool(rec.get('redo')))

def cc_ask(job, step, pt, rec):
    """The system prompt and the request the API would get for this point at this step: (system, user)."""
    if step == 'write':
        sib = siblings(job.course, job.work, pt) if job.cfg['chapters'] else None
        p = request('write', job.course, pt, rec, job.d, 'x', job.cfg, siblings=sib)['params']
    else:
        p = request('check', job.course, pt, rec, None, 'x', job.cfg)['params']
    return p['system'][0]['text'], p['messages'][0]['content']

def cc_courses(args, repo, step):
    """The courses a step looks at, as autoreview does. A course with a run's batch open is left until it is collected."""
    out = []
    for work, meta in auto_courses(args, work_root(args, repo)):
        if step == 'write' and run_open(work):
            say(meta['name'] + ' (' + meta['id'] + '): a run\'s batch is still open, so its rewrites are left. Run the run command to collect it first.'); continue
        out.append((work, meta))
    return out

def cc_save_tasks(folder, step, tasks):
    """Saves the tasks still waiting. With none, the step's folder goes, and _claude-code too once it is empty."""
    if tasks: return write_json(os.path.join(folder, 'tasks.json'), {'step': step, 'made': now(), 'tasks': tasks})
    if os.path.isdir(folder): shutil.rmtree(folder)
    parent = os.path.dirname(folder)
    if os.path.isdir(parent) and not os.listdir(parent): os.rmdir(parent)

def cc_export(args, repo):
    """Writes a task file for each point the step has work for. The only change to a point is the review step saving
    that a fix now fails the content check, as autoreview does."""
    step = args.step
    folder = cc_folder(args, repo, step)
    cc_start(folder, step)
    d = dump(repo)
    tasks, left = [], {}
    for work, meta in cc_courses(args, repo, step):
        job = cc_job(work, meta, args, repo, d)
        recs = [(pt, work.load(pt['id'])) for pt in job.course['points']]
        recs = [(pt, r) for pt, r in recs if r]
        if step == 'write': todo = [(pt, r) for pt, r in recs if cc_rewrite(r)]
        elif step == 'check': todo = [(pt, r) for pt, r in recs if r['stage'] == 'cc-check']
        else:
            todo = []
            for pt, r in recs:
                if r['stage'] not in ('review', 'match-review', 'failed'): continue
                why = cc_review_skip(r, pt, meta, d)
                if why: left[why] = left.get(why, 0) + 1
                else: todo.append((pt, r))
            # The fix passed the content check when it was written. It runs again, in case the check has changed since.
            probs = check_points({r['id']: r['proposal'] for _, r in todo if r['stage'] == 'review'}, meta['kind'], repo, work.dir, meta.get('subject'))
            for pt, r in [x for x in todo if probs.get(x[1]['id'])]:
                todo.remove((pt, r)); r['proposal_problems'] = probs[r['id']]; work.put(r)
                left['the fix fails the content check'] = left.get('the fix fails the content check', 0) + 1
        if not todo: continue
        here = os.path.join(folder, meta['id'])
        if step == 'write': write_text(os.path.join(here, '_writer.md'), writer_system(job.course, d) + '\n')
        for pt, rec in todo:
            task, answer = os.path.join(here, rec['id'] + '.md'), os.path.join(here, rec['id'] + '.json')
            if step == 'review':
                kind = rec['stage']
                text = '\n'.join(cc_review_md(rec, pt, meta, d) + [''] + answer_md(shown(answer), REVIEW_SCHEMA, 'Decide as _reviewer.md in the folder above says. '
                                                                                  'You may answer: ' + ', '.join(CC_ALLOWED[kind]) + '.')) + '\n'
            else:
                system, user = cc_ask(job, step, pt, rec)
                if step == 'write':
                    text = '\n'.join(['# Write a point: ' + pt['title'], '', 'Course: ' + meta['name'] + '. Point id: ' + rec['id'] + '.', '',
                                      'The writer\'s rules and examples are in _writer.md, in this folder. Follow them exactly: they are what the API writer is told.',
                                      'Every point has a summary, the lead line above its card: one or two sentences, at most 30 words, on what the card covers '
                                      '(Summary in _writer.md). Import refuses an answer without one.',
                                      '', '## The request', '', user, ''] +
                                     answer_md(shown(answer), POINT_SCHEMA, 'The point, in the JSON shape the rules describe. The right answer is always the first option.')) + '\n'
                else:
                    # Only what the API checker gets: its instructions and the point, with the options in a random order.
                    text = '\n'.join([system, '', '---', '', user, '', '---', '',
                                      'Read no other file and run no command. Copy each option exactly as it is written above.', ''] +
                                     answer_md(shown(answer), CHECK_SCHEMA, 'Your check, in this shape.')) + '\n'
            write_text(task, text)
            tasks.append({'course': meta['id'], 'id': rec['id'], 'hash': cc_state(rec), 'task': os.path.relpath(task, folder).replace(os.sep, '/'),
                          'answer': os.path.relpath(answer, folder).replace(os.sep, '/')})
    if step == 'review' and tasks: write_text(os.path.join(folder, '_reviewer.md'), prompt('reviewer.md') + '\n')
    cc_save_tasks(folder, step, tasks)
    what = {'write': 'rewrites', 'check': 'checks', 'review': 'review decisions'}[step]
    if not tasks:
        say('Nothing to ' + {'write': 'rewrite', 'check': 'check', 'review': 'review'}[step] + ' with Claude Code.')
    else:
        say('Exported ' + many_of(len(tasks), 'task') + ' for Claude Code (' + what + ') in ' + shown(folder) + ':')
        for t in tasks: say('  ' + shown(os.path.join(folder, t['task'])) + '  ->  ' + shown(os.path.join(folder, t['answer'])))
    if left:
        say('Left for you, and not exported:')
        for w, n in sorted(left.items(), key=lambda x: -x[1]): say('  ' + w + ': ' + str(n))
    if tasks:
        say('Next: answer each task with its JSON file, then run py content/pipeline.py cc-' + step + ' import (content/README.md, Claude Code instead of the API).')

def cc_import(args, repo):
    """Reads the answers waiting in a step's folder and puts each point back into the normal flow. A task with no answer
    yet, or an answer with a problem, stays in the folder. A task whose point has moved on since the export is dropped."""
    step, dry = args.step, args.dry_run
    folder = cc_folder(args, repo, step)
    t = cc_tasks(folder)
    if not t or not t.get('tasks'):
        say('Nothing to import: no tasks in ' + shown(folder) + '. Run py content/pipeline.py cc-' + step + ' export first.'); return
    if dry: say('Dry run: nothing is changed.')
    root, d = work_root(args, repo), dump(repo)
    only = {m['id'] for _, m in auto_courses(args, root)} if args.outline else None
    keep, done, stale, waiting, bad = [], [], [], [], []
    by_course = {}
    for task in t['tasks']:
        if only is not None and task['course'] not in only: keep.append(task); continue
        by_course.setdefault(task['course'], []).append(task)
    lines = []
    for cid, tasks in by_course.items():
        meta = read_json(os.path.join(root, cid, 'course.json'))
        if not meta:
            stale += tasks; continue
        work = Work(root, cid)
        job = cc_job(work, meta, args, repo, d)
        got = {}
        for task in tasks:
            rec, pt = work.load(task['id']), next((p for p in job.course['points'] if p['id'] == task['id']), None)
            if not rec or not pt or cc_moved(step, pt, rec, meta, d, task):
                stale.append(task); continue
            path = os.path.join(folder, task['answer'])
            if not os.path.exists(path):
                waiting.append(task); keep.append(task); continue
            data, probs = cc_read(path)
            if not probs: probs = fits(data, {'write': POINT_SCHEMA, 'check': CHECK_SCHEMA, 'review': REVIEW_SCHEMA}[step])
            if not probs and step == 'check': probs = cc_check_problems(rec, data)
            if not probs and step == 'review': probs = cc_review_problems(rec, data)
            if not probs and step == 'write':
                try: data = to_bank(data)
                except (KeyError, TypeError, AttributeError): probs = ['the answer is not in the right shape']
            if probs:
                bad.append((task, probs)); keep.append(task); continue
            got[task['id']] = (rec, pt, data, task)
        if not got: continue
        if step == 'write': lines += cc_import_write(work, meta, repo, got, dry)
        elif step == 'check': lines += cc_import_check(work, got, dry)
        else: lines += cc_import_review(work, meta, root, repo, got, dry)
        done += [x[3] for x in got.values()]
    for line in lines: say(line)
    if not dry:
        for task in stale + done:
            for k in ('task', 'answer'):
                p = os.path.join(folder, task[k])
                if os.path.exists(p): os.remove(p)
        cc_save_tasks(folder, step, keep)
    if stale:
        say(('Would drop' if dry else 'Dropped') + ' ' + many_of(len(stale), 'task') + ' whose point changed since the export: ' + ', '.join(x['id'] for x in stale) + '.')
    if waiting: say('Not answered yet: ' + ', '.join(x['id'] for x in waiting) + '.')
    if bad:
        say('Answers with a problem, kept in the folder. ' + ('Fix each one and import again:' if step != 'check' else
            'Delete each one, have a fresh subagent check it again, and import again:'))
        for task, probs in bad: say('  ' + shown(os.path.join(folder, task['answer'])) + ': ' + '; '.join(probs))
    if not dry and step == 'write' and any('to be written once more' in l for l in lines):
        say('Next: py content/pipeline.py cc-write export, to write the ones that failed the content check once more.')
    elif not dry and step == 'write' and done:
        say('Next: py content/pipeline.py cc-check export, so a separate subagent checks each one.')

def cc_moved(step, pt, rec, meta, d, task):
    """True when a point changed since its task was exported: its answer would be about a version that is gone. Only the
    point's own record counts, so a change to another point in the chapter never throws an answer away."""
    if cc_state(rec) != task['hash']: return True
    if step == 'write': return not cc_rewrite(rec)
    if step == 'check': return rec['stage'] != 'cc-check'
    return rec['stage'] not in ('review', 'match-review') or cc_review_skip(rec, pt, meta, d) is not None

def cc_import_write(work, meta, repo, got, dry):
    """Each new version gets the content check. One that fails is written once more, as the API writer's is. The rest go
    to the Claude Code check, never to the API."""
    probs = check_points({pid: data for pid, (_, _, data, _) in got.items()}, meta['kind'], repo, work.dir, meta.get('subject'), need_summary=True)
    out, n, again = [], 0, []
    for pid, (rec, pt, p, _) in got.items():
        pr = probs.get(pid, [])
        rec.setdefault('claude_code', []).append({'at': now(), 'step': 'write', 'version': p, 'problems': pr})
        rec['written_by'] = 'claude-code'
        if pr and not rec.get('redone'):
            rec.update(draft=p, redo=pr, redone=True); again.append(pid)
            log(rec, 'claude-code write: failed the content check, to be written once more')
        else:
            rec.update(draft=p, local=pr, stage='cc-check'); rec.pop('redo', None); n += 1
            log(rec, 'claude-code write: done' + (' (still fails the content check)' if pr else '') + ', waiting for the Claude Code check')
        if not dry: work.put(rec)
    out.append(meta['name'] + ' (' + meta['id'] + '): ' + ('would import ' if dry else 'imported ') + many_of(len(got), 'rewrite') + '.')
    if n: out.append('  Waiting for the Claude Code check: ' + str(n) + '.')
    if again: out.append('  Failed the content check, to be written once more: ' + ', '.join(again) + '.')
    return out

def cc_check_problems(rec, data):
    """A check whose picks are not the point's options can't be read the way the API checker's is."""
    norm = lambda s: re.sub(r'\s+', ' ', s.strip().lower())
    out = []
    for k in 'ab':
        opts = {norm(o) for o in rec['draft'][k]['opts']}
        for o in [data[k]['best']] + data[k]['also_right']:
            if norm(o) not in opts: out.append('question ' + k + ': “' + o + '” is not one of its options, copied exactly')
    return out

def cc_import_check(work, got, dry):
    """Records each check as the Opus checker's answer is recorded: cleared, to the fix, or to the owner."""
    tally, out = {}, []
    for pid, (rec, pt, data, _) in got.items():
        log(rec, 'claude-code check: answered by a separate subagent')
        checked(rec, data)
        rec['checked_by'] = 'claude-code'
        rec.setdefault('claude_code', []).append({'at': now(), 'step': 'check', 'check': data})
        res = {'cleared': 'cleared', 'fix': 'flagged, waiting for a fix', 'review': 'for you to review'}[rec['stage']]
        tally[res] = tally.get(res, 0) + 1
        if not dry: work.put(rec)
    meta = read_json(os.path.join(work.dir, 'course.json'))
    out.append(meta['name'] + ' (' + meta['id'] + '): ' + ('would import ' if dry else 'imported ') + many_of(len(got), 'check') + ': ' +
               ', '.join(str(n) + ' ' + k for k, n in tally.items()) + '.')
    if tally.get('flagged, waiting for a fix'):
        out.append('  A flagged point gets its fix from the API: run the course in the key window (content/README.md, step 7), then review.')
    return out

# ---------- the Claude Code reviewer ----------
def cc_last(rec, step='review'):
    return next((e for e in reversed(rec.get('claude_code', [])) if e['step'] == step), None)

def cc_review_skip(rec, pt, meta, d):
    """Why a point in the review list stays with the owner, or None if the Claude Code reviewer may decide it."""
    if rec['stage'] == 'failed': return 'not written'
    if meta['kind'] == 'english': return 'an English course, whose points always come to you'
    if rec.get('auto_undone'): return 'you undid an automatic decision on it'
    if topic_named(rec): return 'a sensitive topic'
    m = rec.get('confirm') or rec.get('match') or {}
    bank = bank_point(d, m['same']) if rec['stage'] == 'match-review' and m.get('same') else None
    if SENSITIVE.search(pt['title'] + ' ' + pt['brief'] + ' ' + json.dumps([rec.get('draft'), rec.get('proposal'), bank], ensure_ascii=False)):
        return 'a word that may mean a sensitive topic'
    if rec['stage'] == 'match-review':
        if not bank: return 'no bank point to compare'
    elif not rec.get('proposal'): return 'no fix'
    elif rec.get('proposal_problems'): return 'the fix fails the content check'
    last = cc_last(rec)
    if last and last.get('result') == 'left' and last.get('item') == cc_state(rec):
        return 'Claude Code left it for you already'
    return None

def cc_review_md(rec, pt, meta, d):
    """What the reviewer reads about one point: the point, the checker's flags, the fix and any fresh check, or the
    possible match."""
    spot = rec['stage'] == 'review' and (rec.get('auto') or {}).get('spot')
    kind = 'Spot check' if spot else 'Possible match' if rec['stage'] == 'match-review' else 'Flagged'
    ui, ci = pt['unit'], pt['chapter']
    u = meta['units'][ui]; ch = u['chapters'][ci]
    out = ['# ' + kind + ': ' + pt['title'], '', 'Course: ' + meta['name'] + ' (' + meta.get('about', '') + '). Unit ' + str(ui + 1) + ': ' + u['title'] +
           '. Chapter ' + str(ci + 1) + ': ' + ch['title'] + '.', 'Point id: ' + rec['id'] + '.', '', 'The owner\'s brief: ' + pt['brief'], '',
           'The other points in this chapter:'] + ['- ' + p['title'] + ': ' + p['brief'] for p in ch['points'] if p['id'] != pt['id']]
    if rec['stage'] == 'match-review':
        m = rec.get('confirm') or rec.get('match') or {}
        out += ['', '## The possible match', '', 'The bank point ' + m['same'] + ', used in ' + used_text(d, m['same']) + '.',
                (MODEL_NAMES.get(m.get('model'), 'The matcher')) + ' said ' + str(m.get('verdict') or 'reuse') + ', ' + str(m.get('sure') or 'not') + ' sure: ' + (m.get('reason') or '')]
        if m.get('changes'): out += ['Changes it named for this course:'] + ['- ' + c for c in m['changes']]
        out += ['', '## The bank point, as students see it now', ''] + point_md(bank_point(d, m['same']))
        return out
    if spot:
        out += ['', 'A spot check: ' + ('a fresh check of the fix agreed with it, so recheck would have cleared this point with the fix.'
                                        if (rec.get('auto') or {}).get('by') == 'recheck' else 'autoreview would have cleared this point with the fix.') +
                ' Decide it as the owner would decide any other point.']
    out += ['', '## The point as written', ''] + point_md(rec['draft'])
    if rec.get('local'): out += ['', 'It fails the content check: ' + '; '.join(rec['local'])]
    c = rec.get('check') or {}
    out += ['', '## What the checker said', ''] + ['- ' + f for f in rec.get('flags') or []] + ['Summary: ' + (c.get('summary') or ''), 'Sure: ' + (c.get('sure') or '')]
    out += ['', '## The fix', ''] + point_md(rec['proposal'])
    rc = rec.get('recheck')
    if rc:
        out += ['', '## A fresh check of the fix', '', 'Result: ' + rc['result'] + ('. Kept because: ' + '; '.join(rc['why']) if rc.get('why') else '') + '.']
        out += ['- ' + f for f in rc.get('flags') or []] + (['Summary: ' + rc['check'].get('summary', '')] if rc.get('check') else [])
    return out

def cc_review_problems(rec, data):
    """An answer the reviewer may not give for this point."""
    kind = rec['stage']
    if data['decision'] not in CC_ALLOWED[kind]:
        return ['decision ' + data['decision'] + ' is not one of ' + ', '.join(CC_ALLOWED[kind]) + ' for this point']
    if data['decision'] == 'reject' and not data['note'].strip(): return ['a reject needs a note for the writer, naming each problem']
    if data['decision'] == 'approve' and rec.get('local'): return ['this version fails the content check, so it cannot be approved as written']
    return []

def cc_import_review(work, meta, root, repo, got, dry):
    """Applies each decision the reviewer was highly sure of, as the review page would. Anything else stays with the
    owner, with the reviewer's reason. Each decision keeps a copy of the point as it was, for --undo."""
    out, tally, left = [], {}, []
    for pid, (rec, pt, data, task) in got.items():
        entry = {'at': now(), 'step': 'review', 'decision': data['decision'], 'sure': data['sure'], 'reason': data['reason'].strip(), 'item': task['hash']}
        if data['note'].strip(): entry['note'] = data['note'].strip()[:1000]
        if data['decision'] == 'leave' or data['sure'] != 'high':
            entry['result'] = 'left'; left.append(pid)
            rec.setdefault('claude_code', []).append(entry)
            log(rec, 'claude-code review: left for you (' + ('not highly sure' if data['decision'] != 'leave' else 'it chose to leave it') + ')')
            if not dry: work.put(rec)
            continue
        saved = {k: v for k, v in copy.deepcopy(rec).items() if k not in ('log', 'claude_code')}
        saved['rewrites'] = rewrites(rec)   # kept as a number, so the log line of this decision is never counted after an undo
        spot = rec['stage'] == 'review' and (rec.get('auto') or {}).get('spot')
        action = 'reject' if data['decision'] == 'new' else data['decision']
        res = decide_rec(rec, {'action': action, 'note': data['note'], 'changes': data['changes'] if data['decision'] == 'adapt' else None}, 'claude-code')
        if not res['ok']:
            entry.update(result='left', why=res['message']); left.append(pid)
            rec.setdefault('claude_code', []).append(entry)
            log(rec, 'claude-code review: left for you (' + res['message'] + ')')
            if not dry: work.put(rec)
            continue
        entry.update(result='decided', saved=saved, after=cc_state(rec))
        rec.setdefault('claude_code', []).append(entry)
        tally[data['decision']] = tally.get(data['decision'], 0) + 1
        if not dry:
            work.put(rec)
            if spot: auto_answer(work, pid, action, 'claude-code')
    out.append(meta['name'] + ' (' + meta['id'] + '): ' + ('would decide ' if dry else 'decided ') + str(sum(tally.values())) + ' and ' +
               ('would leave ' if dry else 'left ') + str(len(left)) + ' for you.')
    for k, n in tally.items(): out.append('  ' + CC_DECISION[k][0].upper() + CC_DECISION[k][1:] + ': ' + str(n) + '.')
    if left: out.append('  Left for you: ' + ', '.join(left) + '.')
    return out

def cc_undo(args, repo):
    """Sends the points the Claude Code reviewer decided back to the review list, as they were. A point that has moved on
    since (written again, or adapted) stands. These points are never decided automatically again."""
    root = work_root(args, repo)
    if args.dry_run: say('Dry run: nothing is changed.')
    courses = auto_courses(args, root)
    if args.point and len(courses) != 1: raise Stop('--point needs the one outline its point is in.')
    for work, meta in courses:
        if run_open(work):
            say(meta['name'] + ' (' + meta['id'] + '): a run\'s batch is still open. Run the run command to collect it, then undo.'); continue
        recs = []
        for r in meta_recs(work, meta):
            e = cc_last(r)   # only its last look: an older decision was replaced by what came after it
            if e and e.get('result') == 'decided' and not e.get('undone') and (not args.point or r['id'] == args.point): recs.append((r, e))
        if args.point and not recs: raise Stop(args.point + ' has no Claude Code review decision to undo in ' + meta['name'] + '.')
        back, stays = [], []
        for r, e in recs:
            mine = r.get('cleared_by') == 'claude-code' and (r['stage'] == 'cleared' or r['stage'] == 'reuse' or cc_state(r) == e['after'])
            (back if mine else stays).append((r, e))
        say(meta['name'] + ' (' + meta['id'] + '): ' + str(len(back)) + (' would go' if args.dry_run else ' went') + ' back to the review list.')
        for r, e in back: say('    ' + r['id'] + ' (' + CC_DECISION[e['decision']] + ')')
        if stays:
            say('  Moved on since, so ' + ('they stand' if len(stays) > 1 else 'it stands') + '. Decide the new version in the review list:')
            for r, e in stays: say('    ' + r['id'] + ' (' + CC_DECISION[e['decision']] + ')')
        if args.dry_run: continue
        st, spots = auto_state(work), False
        for r, e in back:
            history, lines = r.get('claude_code', []), r.get('log', [])
            saved = e.pop('saved')
            e['undone'] = now()
            r.clear(); r.update(saved, claude_code=history, log=lines, auto_undone={'by': 'claude-code', 'undone': now()})
            log(r, 'claude-code review: undone, back to the review list')
            work.put(r)
            for a in st['spot_answers']:
                if a['id'] == r['id'] and a.get('by') == 'claude-code' and not a.get('undone'): a['undone'] = now(); spots = True
        if spots: write_json(auto_path(work), st)
        if back: say('  If this course was published, run publish again: a chapter with a point waiting for you shows as Coming soon until you clear it.')

def cc_lines(recs):
    """Lines for a course's summary: what Claude Code wrote, checked and decided in review."""
    out = []
    wrote = sum(1 for r in recs for e in r.get('claude_code', []) if e['step'] == 'write')
    checks = sum(1 for r in recs for e in r.get('claude_code', []) if e['step'] == 'check')
    waiting = len([r for r in recs if r['stage'] == 'cc-check'])
    if wrote or checks or waiting:
        out.append('Claude Code wrote ' + many_of(wrote, 'version') + ' and checked ' + many_of(checks, 'point') + '.' +
                   (' Waiting for the Claude Code check: ' + str(waiting) + '.' if waiting else ''))
    decided = [e for r in recs for e in r.get('claude_code', []) if e['step'] == 'review' and e.get('result') == 'decided' and not e.get('undone')]
    left = [r for r in recs if r['stage'] in ('review', 'match-review') and (cc_last(r) or {}).get('result') == 'left']
    if decided or left:
        tally = {}
        for e in decided: tally[e['decision']] = tally.get(e['decision'], 0) + 1
        out.append('Decided by Claude Code in review: ' + str(len(decided)) + (' (' + ', '.join(CC_DECISION[k] + ' ' + str(n) for k, n in tally.items()) + ')' if tally else '') +
                   '. Left for you after its look: ' + str(len(left)) + '.')
    return out

# ---------- pictures: diagrams and images, added by Claude Code ----------
# The API writer can draw graphs and charts as data, but it cannot draw a diagram or find a photo. So it marks where a
# picture would help, as a want on the point: where it goes, the kind (diagram or image, or a chart or graph it could not write),
# what it shows and why it helps. The owner can add a want too (want-picture). Then, with no API calls:
#   cc-picture export|import         a Claude Code session draws each diagram as SVG, finds each image on Wikimedia
#                                    Commons (only an allowed licence), or writes each chart, saves the files in
#                                    pictures/ and answers with the figure and its record. Import runs the content check
#                                    on the point with its picture, and keeps it waiting for the check.
#   cc-picture-check export|import   a fresh Opus subagent for each point, which sees the point, the right answers and
#                                    each picture (a diagram drawn as the app draws it), checks it against the text, the
#                                    right answer and the licence. Import keeps a picture only when the check is highly
#                                    sure and finds nothing wrong. Otherwise the picture goes, its files too, and the want
#                                    comes back with what was wrong, for one more try, then for the owner.
# Only cleared points get pictures, so the picture is checked against text that will not change. publish writes the
# point with its pictures, and leaves its wants out of the bank.
PICTURE_KINDS = ('diagram', 'image', 'chart', 'graph')
PICTURE_TRIES = 2                 # a want whose picture the check turns down this many times goes to the owner
ANY_OBJ = {'type': 'object'}      # any JSON object: the content check holds a figure to the format
PICTURE_SCHEMA = obj({'pictures': {'type': 'array', 'items': obj({
    'want': {'type': 'integer'}, 'skip': STR, 'figures': {'type': 'array', 'items': ANY_OBJ}, 'records': ANY_OBJ})}})
PICTURE_CHECK_SCHEMA = obj({'pictures': {'type': 'array', 'items': obj({
    'want': {'type': 'integer'}, 'verdict': {'type': 'string', 'enum': ['keep', 'redo', 'drop']},
    'matches_text': {'type': 'boolean'}, 'agrees_with_answer': {'type': 'boolean'}, 'gives_answer_away': {'type': 'boolean'},
    'labels_correct': {'type': 'boolean'}, 'readable': {'type': 'boolean'}, 'licence_ok': {'type': 'boolean'},
    'problems': {'type': 'array', 'items': STR}, 'sure': {'type': 'string', 'enum': ['high', 'medium', 'low']}})}})
PICS_FILE = os.path.join('pictures', 'licences.json')

def want_problems(wants, p):
    """What is wrong with a point's wants: each names a place the point has, a kind, and says what to show."""
    if not isinstance(wants, list): return ['wants must be a list']
    out = []
    for n, w in enumerate(wants, 1):
        if not isinstance(w, dict): out.append('want ' + str(n) + ' is not an object'); continue
        if w.get('kind') not in PICTURE_KINDS: out.append('want ' + str(n) + ' needs kind: diagram, image, chart or graph')
        if not picture_place(w.get('at'), p): out.append('want ' + str(n) + ' has at ' + json.dumps(w.get('at')) + ', which this point does not have. Use card 1 to card ' + str(len(p['card'])) + ', a, b, a options or b options')
        if len(str(w.get('brief') or '').split()) < 5: out.append('want ' + str(n) + ' needs a brief: what the picture shows, with every label')
    return out

def picture_place(at, p):
    """Where a want's picture goes, as (part, key): ('card', '2'), ('a', 'fig') or ('b', 'optFigs'). None if the point has
    no such place."""
    m = re.fullmatch(r'card ([1-4])|([ab])( options)?', str(at or '').strip())
    if not m: return None
    if m.group(1): return ('card', m.group(1)) if int(m.group(1)) <= len(p['card']) else None
    return (m.group(2), 'optFigs' if m.group(3) else 'fig')

def picture_taken(p, place):
    """True when a point already has a figure where a want would put one."""
    part, k = place
    return (p.get('cardFigs') or {}).get(k) is not None if part == 'card' else p[part].get(k) is not None

def put_picture(p, place, figs):
    """The point with figures put in a place: one figure, or four for an option's place."""
    p = json.loads(json.dumps(p))
    part, k = place
    if part == 'card':
        cf = dict(p.get('cardFigs') or {}, **{k: figs[0]})
        p = dict(list((x, y) for x, y in p.items() if x != 'cardFigs')[:2] + [('cardFigs', dict(sorted(cf.items())))] + list((x, y) for x, y in p.items() if x != 'cardFigs')[2:])
    else: p[part][k] = figs if k == 'optFigs' else figs[0]
    return p

def take_picture(p, place):
    """The point with the figure in a place taken out."""
    p = json.loads(json.dumps(p))
    part, k = place
    if part == 'card':
        cf = dict(p.get('cardFigs') or {}); cf.pop(k, None)
        if cf: p['cardFigs'] = cf
        else: p.pop('cardFigs', None)
    else: p[part].pop(k, None)
    return p

def pic_records(repo):
    return read_json(os.path.join(repo, PICS_FILE), {'images': {}, 'diagrams': {}})

def pic_srcs(figs):
    return [f['src'] for f in figs if isinstance(f, dict) and f.get('kind') in ('diagram', 'image') and isinstance(f.get('src'), str)]

def drop_picture_files(srcs, repo, keep_ids=()):
    """Takes picture files and their records out, unless a published point still shows them."""
    recs, d = pic_records(repo), dump(repo)
    shown = json.dumps([p for bank in d['banks'].values() for pid, p in bank.items() if pid not in keep_ids], ensure_ascii=False)
    gone = []
    for src in srcs:
        if '"' + src + '"' in shown: continue
        for group in ('images', 'diagrams'): recs[group].pop(src, None)
        path = os.path.join(repo, src)
        if os.path.exists(path): os.remove(path); gone.append(src)
    write_json(os.path.join(repo, PICS_FILE), recs)
    return gone

def want_line(n, w):
    return (str(n) + '. ' + w['kind'] + ' at ' + w['at'] + ': ' + w['brief'] + (' Why: ' + w['why'] if w.get('why') else '') +
            (' It replaces the figure there now, which stays until this one passes the check. Save it as a new file with a new name, and leave the old file as it is. The figure there now: ' + fig_text(w['replaces']) if w.get('replaces') is not None else '') +
            (' Last time the check found: ' + '; '.join(w['notes'][-1]) if w.get('notes') else ''))

def open_wants(rec):
    """A cleared point's wants still to be drawn: not held for the owner after too many tries."""
    if rec.get('stage') != 'cleared' or rec.get('picture_draft'): return []
    return [(n, w) for n, w in enumerate((rec.get('final') or {}).get('wants') or [], 1) if (w.get('tries') or 0) < PICTURE_TRIES]

def cmd_want_picture(args):
    """Adds a want to a cleared point, for the cc-picture step."""
    repo = args.repo or REPO
    root = work_root(args, repo)
    cid = None
    for path in outline_paths([args.outline]):
        yaml, text = load_yaml(path)
        cid = (yaml.safe_load(text) or {}).get('id')
    work = Work(root, cid)
    rec = work.load(args.point)
    if not rec: raise Stop('No point ' + args.point + ' in ' + cid + '.')
    if rec['stage'] != 'cleared': raise Stop(args.point + ' is not cleared yet. A picture is added once its text is settled.')
    p = rec['final']
    if rec.get('picture_draft'): raise Stop(args.point + ' has a picture waiting for the check. Run cc-picture-check first.')
    w = {'at': args.at, 'kind': args.kind, 'brief': args.brief}
    if args.why: w['why'] = args.why
    probs = want_problems([w], p)
    if probs: raise Stop('; '.join(probs))
    place = picture_place(args.at, p)
    # A want for the same place that the check turned down twice waits for the owner: a new ask takes its place.
    same = [x for x in p.get('wants') or [] if picture_place(x.get('at'), p) == place]
    if [x for x in same if (x.get('tries') or 0) < PICTURE_TRIES]: raise Stop(args.point + ' already asks for a picture at ' + args.at + '.')
    if same:
        p['wants'] = [x for x in p['wants'] if x not in same]
        rec.setdefault('pictures', []).append({'want': same, 'status': 'replaced by the owner\'s new ask', 'at_time': now()})
    if picture_taken(p, place):
        if not args.replace: raise Stop(args.point + ' already has a figure at ' + args.at + '. Add --replace to ask for a new one in its place.')
        # The figure there stays on the point until its replacement passes the check.
        part, k = place
        w['replaces'] = (p.get('cardFigs') or {}).get(k) if part == 'card' else p[part][k]
    p.setdefault('wants', []).append(w)
    log(rec, 'pictures: the owner asked for ' + ('an ' if args.kind == 'image' else 'a ') + args.kind + ' at ' + args.at + (', in place of the one there' if w.get('replaces') else ''))
    work.put(rec)
    say('Added to ' + args.point + ': ' + ('an ' if args.kind == 'image' else 'a ') + args.kind + ' at ' + args.at + '. Next: py content/pipeline.py cc-picture export')

def render_diagrams(srcs, folder, repo):
    """Draws each diagram as the app does, light and dark, at 360 px, as PNGs for the checker to look at
    (content/render.mjs). Returns {src: [png paths]}, or {} when the browser is not installed."""
    if not srcs: return {}
    try:
        out = node([os.path.join('content', 'render.mjs'), folder] + srcs, repo)
        return json.loads(out)
    except (Stop, ValueError):
        return {}

def picture_tasks(args, repo, step, held=None):
    """(work, meta, pt, rec) for each point a picture step has work for. held, a list, gets 'id: kind at place' for each
    want the check turned down PICTURE_TRIES times, which waits for the owner."""
    out = []
    for work, meta in cc_courses(args, repo, step):
        course = [pt for u in meta['units'] for c in u['chapters'] for pt in c['points']]
        for pt in course:
            rec = work.load(pt['id'])
            if not rec: continue
            if held is not None and rec.get('stage') == 'cleared':
                held += [rec['id'] + ': ' + w['kind'] + ' at ' + w['at'] for w in (rec.get('final') or {}).get('wants') or [] if (w.get('tries') or 0) >= PICTURE_TRIES]
            if step == 'picture' and open_wants(rec): out.append((work, meta, pt, rec))
            if step == 'picture-check' and rec.get('picture_draft'): out.append((work, meta, pt, rec))
    return out

def cc_picture_export(args, repo):
    step = args.step
    folder = cc_folder(args, repo, step)
    cc_start(folder, step)
    tasks, held = [], []
    for work, meta, pt, rec in picture_tasks(args, repo, step, held):
        here = os.path.join(folder, meta['id'])
        task, answer = os.path.join(here, rec['id'] + '.md'), os.path.join(here, rec['id'] + '.json')
        p = rec['final'] if step == 'picture' else rec['picture_draft']
        head = ['Course: ' + meta['name'] + '. Point id: ' + rec['id'] + '.', '']
        if step == 'picture':
            wants = open_wants(rec)
            text = ['# Pictures for a point: ' + p['title'], ''] + head + [
                'The rules are in _pictures.md, in the folder above. Follow them exactly.', '', '## The point', ''] + point_md(p) + [
                '', '## The pictures it wants', ''] + [want_line(n, w) for n, w in wants] + [''] + answer_md(
                shown(answer), PICTURE_SCHEMA, 'One entry for each want above, by its number: its figures (one, or four for an option\'s place) and '
                'records (an object with the record of each new diagram or image file by its src, as pictures/licences.json holds them), '
                'or a skip with the reason and no figures.')
        else:
            new = rec['pictures_waiting']
            srcs = [s for x in new for s in pic_srcs(x['figures'])]
            # Charts and graphs are drawn too, from their data, so the checker sees what a student sees.
            charts = {}
            for x in new:
                for i, f in enumerate(x['figures'], 1):
                    if f.get('kind') in ('chart', 'graph'):
                        path = os.path.join(here, rec['id'], f['kind'] + '-' + str(x['want']) + '-' + str(i) + '.json')
                        write_json(path, f); charts[id(f)] = os.path.relpath(path, repo)
            pngs = render_diagrams(srcs + list(charts.values()), os.path.join(here, rec['id']), repo)
            recs = pic_records(repo)
            text = [rec['id'] + ': check the pictures on this point.', '', open(os.path.join(HERE, 'prompts', 'picture-checker.md'), encoding='utf-8').read().strip(), '',
                    '---', '', '## The point, with the right answers marked', ''] + point_md(p) + ['', '## The new pictures', '']
            for x in new:
                text += ['Picture ' + str(x['want']) + ': ' + ('an ' if x['kind'] == 'image' else 'a ') + x['kind'] + ' at ' + x['at'] + '. It was asked for as: ' + x['brief'], '']
                for f in x['figures']:
                    text.append('Its figure, as data: ' + fig_text(f))
                    for png in pngs.get(charts.get(id(f), ''), []): text.append('As the app draws it: ' + shown(png) + '. Open it to see it.')
                    if f.get('kind') in ('diagram', 'image'):
                        group = 'images' if f['kind'] == 'image' else 'diagrams'
                        text.append('Its file: ' + shown(os.path.join(repo, f['src'])) + '. Open it to see it.')
                        for png in pngs.get(f['src'], []): text.append('As the app draws it: ' + shown(png) + '. Open it to see it.')
                        text.append('Its record in pictures/licences.json: ' + json.dumps(recs.get(group, {}).get(f['src']), ensure_ascii=False))
                text.append('')
            text += ['---', '', 'Read only the files named above. Change no file, and run no command but to open a source page named in a record.', ''] + answer_md(
                shown(answer), PICTURE_CHECK_SCHEMA, 'One entry for each picture above, by its number.')
        write_text(task, '\n'.join(text) + '\n')
        tasks.append({'course': meta['id'], 'id': rec['id'], 'hash': cc_state(rec), 'task': os.path.relpath(task, folder).replace(os.sep, '/'),
                      'answer': os.path.relpath(answer, folder).replace(os.sep, '/')})
    if step == 'picture' and tasks:
        write_text(os.path.join(folder, '_pictures.md'), prompt('pictures.md') + '\n\n' + prompt('figures.md') + '\n')
    cc_save_tasks(folder, step, tasks)
    if held and step == 'picture':
        say('Waiting for you, after ' + str(PICTURE_TRIES) + ' pictures were turned down (content/README.md, step 14):')
        for h in held: say('  ' + h)
    if not tasks:
        say('No pictures to ' + ('draw or find' if step == 'picture' else 'check') + ' with Claude Code.'); return
    say('Exported ' + many_of(len(tasks), 'task') + ' for Claude Code (' + ('pictures' if step == 'picture' else 'picture checks') + ') in ' + shown(folder) + ':')
    for t in tasks: say('  ' + shown(os.path.join(folder, t['task'])) + '  ->  ' + shown(os.path.join(folder, t['answer'])))
    say('Next: answer each task with its JSON file, then run py content/pipeline.py cc-' + step + ' import (content/README.md, step 14).')

def cc_picture_import(args, repo):
    step, dry = args.step, args.dry_run
    folder = cc_folder(args, repo, step)
    t = cc_tasks(folder)
    if not t or not t.get('tasks'):
        say('Nothing to import: no tasks in ' + shown(folder) + '. Run py content/pipeline.py cc-' + step + ' export first.'); return
    if dry: say('Dry run: nothing is changed.')
    root = work_root(args, repo)
    keep, done, stale, bad, lines = [], [], [], [], []
    for task in t['tasks']:
        meta = read_json(os.path.join(root, task['course'], 'course.json'))
        work = Work(root, task['course']) if meta else None
        rec = work.load(task['id']) if work else None
        if not rec or cc_state(rec) != task['hash']: stale.append(task); continue
        path = os.path.join(folder, task['answer'])
        if not os.path.exists(path): keep.append(task); continue
        data, probs = cc_read(path)
        if not probs: probs = fits(data, PICTURE_SCHEMA if step == 'picture' else PICTURE_CHECK_SCHEMA)
        if not probs:
            probs, line = (picture_import_one if step == 'picture' else picture_check_one)(work, meta, rec, data, repo, dry)
            if line: lines.append(line)
        if probs: bad.append((task, probs)); keep.append(task); continue
        done.append(task)
    for line in lines: say(line)
    if not dry:
        for task in stale + done:
            for k in ('task', 'answer'):
                p = os.path.join(folder, task[k])
                if os.path.exists(p): os.remove(p)
        cc_save_tasks(folder, step, keep)
    if stale: say(('Would drop' if dry else 'Dropped') + ' ' + many_of(len(stale), 'task') + ' whose point changed since the export: ' + ', '.join(x['id'] for x in stale) + '.')
    if bad:
        say('Answers with a problem, kept in the folder. ' + ('Fix each one and import again:' if step == 'picture' else 'Delete each one, have a fresh subagent check it again, and import again:'))
        for task, probs in bad: say('  ' + shown(os.path.join(folder, task['answer'])) + ': ' + '; '.join(probs))
    if not dry and step == 'picture' and done: say('Next: py content/pipeline.py cc-picture-check export, so a fresh subagent checks each picture.')
    if not dry and step == 'picture-check' and done: say('Next: publish each course whose points changed, as content/README.md step 9 says.')

def picture_import_one(work, meta, rec, data, repo, dry):
    """One point's pictures: put them in, record their files, and run the content check. Returns (problems, line)."""
    p, wants = rec['final'], open_wants(rec)
    by_n = dict(wants)
    got = {x['want']: x for x in data['pictures']}
    probs = ['the answer has no entry for want ' + str(n) for n in by_n if n not in got]
    probs += ['the answer has want ' + str(n) + ', which is not one of the point\'s open wants' for n in got if n not in by_n]
    if probs: return probs, ''
    new, skipped, recs = p, [], pic_records(repo)
    added_recs, waiting = {}, []
    for n, x in sorted(got.items()):
        w = by_n[n]
        if x['skip'].strip():
            if x['figures']: probs.append('want ' + str(n) + ' is skipped but has figures')
            skipped.append((n, x['skip'].strip())); continue
        place = picture_place(w['at'], p)
        need = 4 if place[1] == 'optFigs' else 1
        if len(x['figures']) != need: probs.append('want ' + str(n) + ' needs ' + str(need) + ' figure' + ('s' if need > 1 else '')); continue
        if picture_taken(new, place) and not w.get('replaces'): probs.append('want ' + str(n) + ' goes where the point already has a figure: ' + w['at']); continue
        kinds = {f.get('kind') for f in x['figures']}
        if kinds != {w['kind']}: probs.append('want ' + str(n) + ' asked for a ' + w['kind'] + ', but the answer has ' + ', '.join(sorted(map(str, kinds))))
        srcs = pic_srcs(x['figures'])
        for src in srcs:
            group = 'images' if src.startswith('pictures/images/') else 'diagrams'
            r = x['records'].get(src) or recs.get(group, {}).get(src)
            if r is None: probs.append('want ' + str(n) + ' has no record for ' + src); continue
            added_recs[(group, src)] = r
        for src in x['records']:
            if src not in srcs: probs.append('want ' + str(n) + ' has a record for ' + src + ', which none of its figures shows')
        new = put_picture(new, place, x['figures'])
        waiting.append(dict({'want': n, 'at': w['at'], 'kind': w['kind'], 'brief': w['brief'], 'figures': x['figures'], 'by': 'claude-code', 'made': now()},
                            **({'replaces': w['replaces']} if w.get('replaces') else {})))
    if probs: return probs, ''
    # The content check reads pictures/licences.json, so the records go in first, and come out again if it fails.
    before = json.loads(json.dumps(recs))
    for (group, src), r in added_recs.items(): recs.setdefault(group, {})[src] = r
    write_json(os.path.join(repo, PICS_FILE), recs)
    check = dict(new); check.pop('wants', None)
    found = check_points({rec['id']: check}, meta['kind'], repo, work.dir, meta.get('subject')).get(rec['id'], [])
    if found or dry: write_json(os.path.join(repo, PICS_FILE), before)
    if found: return ['the point with its pictures fails the content check: ' + '; '.join(found)], ''
    line = rec['id'] + ': ' + (many_of(len(waiting), 'picture') + ' waiting for the check' if waiting else 'no pictures') + \
        (', ' + many_of(len(skipped), 'want') + ' skipped (' + '; '.join(s for _, s in skipped) + ')' if skipped else '')
    if dry: return [], line
    left = [w for n, w in enumerate(p.get('wants') or [], 1) if n not in got]
    for n, why in skipped:
        rec.setdefault('pictures', []).append({'want': by_n[n], 'status': 'skipped', 'why': why, 'by': 'claude-code', 'at_time': now()})
    if waiting:
        draft = dict(new)
        draft['wants'] = left + [dict(by_n[x['want']], waiting=True) for x in waiting]
        rec['picture_draft'] = draft
        rec['pictures_waiting'] = waiting
    rec['final'] = dict(p, wants=left + [by_n[x['want']] for x in waiting])
    if not rec['final']['wants']: rec['final'].pop('wants', None)
    log(rec, 'pictures: ' + line.split(': ', 1)[1])
    work.put(rec)
    return [], line

def picture_ok(c):
    """A picture the check passed: highly sure, keep, and nothing wrong."""
    return (c['verdict'] == 'keep' and c['sure'] == 'high' and c['matches_text'] and c['agrees_with_answer'] and c['labels_correct'] and
            c['readable'] and c['licence_ok'] and not c['gives_answer_away'] and not c['problems'])

def picture_check_one(work, meta, rec, data, repo, dry):
    """One point's picture checks. A picture the check passes goes into the point; any other comes out with its files,
    and its want comes back with what was wrong, for another try or, after PICTURE_TRIES, for the owner."""
    waiting = rec['pictures_waiting']
    got = {x['want']: x for x in data['pictures']}
    probs = ['the answer has no entry for picture ' + str(x['want']) for x in waiting if x['want'] not in got]
    if probs: return probs, ''
    draft, final = rec['picture_draft'], rec['final']
    kept, dropped = [], []
    for x in waiting:
        c = got[x['want']]
        (kept if picture_ok(c) else dropped).append((x, c))
    line = rec['id'] + ': ' + ', '.join(([many_of(len(kept), 'picture') + ' kept'] if kept else []) + ([many_of(len(dropped), 'picture') + ' turned down'] if dropped else []))
    for x, c in dropped:
        line += '. Picture ' + str(x['want']) + ' (' + x['kind'] + ' at ' + x['at'] + '): ' + c['verdict'] + ', ' + c['sure'] + ' sure' + ('. ' + '; '.join(c['problems']) if c['problems'] else '')
    if dry: return [], line
    point = draft
    for x, c in dropped:
        place = picture_place(x['at'], final)
        point = take_picture(point, place)
        if x.get('replaces') is not None: point = put_picture(point, place, x['replaces'] if place[1] == 'optFigs' else [x['replaces']])
    wants = []
    for w in point.get('wants') or []:
        if not w.get('waiting'): wants.append(w); continue
        x, c = next(((x, c) for x, c in dropped if x['at'] == w['at'] and x['kind'] == w['kind']), (None, None))
        if x is None: continue          # its picture was kept
        w = {k: v for k, v in w.items() if k != 'waiting'}
        w['tries'] = (w.get('tries') or 0) + 1
        w['notes'] = (w.get('notes') or []) + [c['problems'] or ['the check was ' + c['sure'] + ' sure and said ' + c['verdict']]]
        wants.append(w)
    point = dict(point)
    if wants: point['wants'] = wants
    else: point.pop('wants', None)
    rec['final'] = point
    for x, c in kept + dropped:
        rec.setdefault('pictures', []).append(dict(x, status='kept' if (x, c) in kept else 'turned down', check=c, checked_by='claude-code', checked=now()))
        # The picture a kept one replaced: its files go once publish has taken it off every point (replaced_srcs).
        if (x, c) in kept and x.get('replaces') is not None:
            old = x['replaces'] if isinstance(x['replaces'], list) else [x['replaces']]
            rec['pictures'].append({'status': 'replaced', 'figures': old, 'by': x['at'], 'at_time': now()})
    rec.pop('picture_draft', None); rec.pop('pictures_waiting', None)
    gone = drop_picture_files([s for x, _ in dropped for s in pic_srcs(x['figures'])], repo)
    held = [w for w in wants if (w.get('tries') or 0) >= PICTURE_TRIES]
    if held: line += '. Now waiting for you: ' + ', '.join(w['kind'] + ' at ' + w['at'] for w in held)
    log(rec, 'pictures: ' + line.split(': ', 1)[1] + ('. Took out ' + ', '.join(gone) if gone else ''))
    work.put(rec)
    return [], line


def cmd_cc(args):
    words = list(args.words)
    step = args.cmd[3:]
    action = words.pop(0) if words and words[0] in ('export', 'import') else None
    args.step, args.outline = step, words
    repo = args.repo or REPO
    if getattr(args, 'undo', False):
        if action: raise Stop('--undo works on its own: py content/pipeline.py cc-review --undo')
        return cc_undo(args, repo)
    if getattr(args, 'point', None): raise Stop('--point works with --undo.')
    if not action: raise Stop('Say export or import, such as: py content/pipeline.py cc-' + step + ' export')
    if action == 'export':
        if args.dry_run: raise Stop('--dry-run works with import' + (' and --undo' if step == 'review' else '') + '. Export changes no point.')
        return (cc_picture_export if step.startswith('picture') else cc_export)(args, repo)
    return (cc_picture_import if step.startswith('picture') else cc_import)(args, repo)


def main(argv=None):
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    ap = argparse.ArgumentParser(prog='pipeline.py', description='The Stratos content pipeline. See content/README.md.')
    ap.add_argument('--work', help=argparse.SUPPRESS)
    ap.add_argument('--repo', help=argparse.SUPPRESS)
    sub = ap.add_subparsers(dest='cmd', required=True)
    settings = 'which settings to use: ' + ', '.join(SETTINGS) + '. A course keeps the ones it started with unless you name others'
    for name, text in [('estimate', 'what the rest of a course (or several) will cost'), ('status', 'where each point is, with no API calls'),
                       ('run', 'write and check the points'), ('run-many', 'write and check several courses, sharing each batch'),
                       ('publish', 'write the cleared points into src/')]:
        s = sub.add_parser(name, help=text)
        s.add_argument('outline', nargs='+' if name in ('estimate', 'run-many') else None,
                       help='outline files, or folders of them' if name in ('estimate', 'run-many') else 'the outline file')
        if name in ('estimate', 'run', 'status'):
            s.add_argument('--as', dest='as_name', help='a trial: run the outline again under this name, to compare on the review page')
        if name in ('estimate', 'run', 'run-many'):
            s.add_argument('--settings', choices=list(SETTINGS), help=settings)
        if name in ('run', 'run-many'):
            s.add_argument('--max-dollars', type=float, help='the most this course (with run-many, all of them together) may cost in total, counting earlier runs')
            s.add_argument('--now', action='store_true', help='send to the normal API instead of batches: done in minutes, at twice the price')
            s.add_argument('--no-wait', action='store_true', help='send or collect once, then stop instead of waiting for a batch')
    a = sub.add_parser('autoreview', help='clear safe flagged points with the checker\'s fix, with no API calls')
    a.add_argument('outline', nargs='*', help='outline files, or folders of them. With none, every course in content/work')
    a.add_argument('--dry-run', action='store_true', help='show what it would do, and change nothing')
    a.add_argument('--undo', action='store_true', help='send the points it cleared back to the review list')
    a.add_argument('--point', help='with --undo, only this point id')
    rc = sub.add_parser('recheck', help='send each fix waiting for you to the Opus checker as a fresh check, and clear it if the check agrees')
    rc.add_argument('outline', nargs='*', help='outline files, or folders of them. With none, every course in content/work')
    rc.add_argument('--max-dollars', type=float, help='the most these courses may cost in total, counting earlier runs')
    rc.add_argument('--dry-run', action='store_true', help='show what it would recheck and the estimate, and send nothing')
    rc.add_argument('--no-wait', action='store_true', help='send or collect once, then stop instead of waiting for the batch')
    rc.set_defaults(now=False)
    aj = sub.add_parser('autoreject', help='send each point recheck kept only because the fresh check found a problem for a rewrite, with no API calls')
    aj.add_argument('outline', nargs='*', help='outline files, or folders of them. With none, every course in content/work')
    aj.add_argument('--dry-run', action='store_true', help='show what it would do, and change nothing')
    aj.add_argument('--undo', action='store_true', help='send the points it rejected back to the review list')
    aj.add_argument('--point', help='with --undo, only this point id')
    rb = sub.add_parser('rebalance', help='rewrite the wrong options of questions whose right option is clearly the longest')
    rb.add_argument('outline', nargs='*', help='outline files, or folders of them. With none, every course in content/work')
    lim = rb.add_mutually_exclusive_group()
    lim.add_argument('--max-new-dollars', type=float, help='the most this rebalance may spend, not counting earlier runs')
    lim.add_argument('--max-dollars', type=float, help='the most these courses may cost in total, counting earlier runs')
    rb.add_argument('--dry-run', action='store_true', help='show which questions it would rewrite and the estimate, and send nothing')
    rb.add_argument('--no-wait', action='store_true', help='send or collect once, then stop instead of waiting for the batch')
    rb.set_defaults(now=False)
    for name, text in [('cc-write', 'Claude Code writes the points waiting for a rewrite, with no API calls'),
                       ('cc-check', 'a separate Claude Code subagent checks each point Claude Code wrote, with no API calls'),
                       ('cc-review', 'Claude Code decides the review list\'s spot checks, possible matches and clear fixes, with no API calls')]:
        c = sub.add_parser(name, help=text)
        c.add_argument('words', nargs='*', metavar='export|import [outline ...]',
                       help='export writes the tasks, import reads the answers. Then outline files or folders; with none, every course in content/work')
        c.add_argument('--dry-run', action='store_true', help='with import' + (' or --undo' if name == 'cc-review' else '') + ', show what it would do, and change nothing')
        if name == 'cc-review':
            c.add_argument('--undo', action='store_true', help='send the points it decided back to the review list')
            c.add_argument('--point', help='with --undo, only this point id')
    for name, text in [('cc-picture', 'Claude Code draws the diagrams, finds the images and writes the charts that points want, with no API calls'),
                       ('cc-picture-check', 'a fresh Claude Code subagent checks each new picture against its point and its licence')]:
        c = sub.add_parser(name, help=text)
        c.add_argument('words', nargs='*', metavar='export|import [outline ...]',
                       help='export writes the tasks, import reads the answers. Then outline files or folders; with none, every course in content/work')
        c.add_argument('--dry-run', action='store_true', help='with import, show what it would do, and change nothing')
    wp = sub.add_parser('want-picture', help='ask for a picture on a cleared point, for cc-picture')
    wp.add_argument('outline', help='the outline file of the course the point is in')
    wp.add_argument('--point', required=True, help='the point id')
    wp.add_argument('--at', required=True, help='where it goes: card 1 to card 4, a, b, a options or b options')
    wp.add_argument('--kind', required=True, choices=list(PICTURE_KINDS))
    wp.add_argument('--brief', required=True, help='what it shows, with every label')
    wp.add_argument('--why', help='how it helps a student')
    wp.add_argument('--replace', action='store_true', help='ask for a new picture where the point already has one; the old one stays until the new one passes the check')
    fb = sub.add_parser('feedback', help='send points students flagged in the app (a CSV from the Supabase dashboard) back to the review list, with no API calls')
    fb.add_argument('action', choices=['import'])
    fb.add_argument('file', help='the CSV of moderation.feedback_by_point, downloaded from the Supabase dashboard')
    fb.add_argument('--dry-run', action='store_true', help='show what it would do, and change nothing')
    r = sub.add_parser('review', help='the review page, on this computer only')
    r.add_argument('--port', type=int, default=8765)
    r.add_argument('--no-browser', action='store_true')
    args = ap.parse_args(argv)
    try:
        {'estimate': cmd_estimate, 'status': cmd_status, 'run': cmd_run, 'run-many': cmd_run_many, 'publish': cmd_publish, 'review': cmd_review,
         'autoreview': cmd_autoreview, 'recheck': cmd_recheck, 'autoreject': cmd_autoreject, 'rebalance': cmd_rebalance,
         'cc-write': cmd_cc, 'cc-check': cmd_cc, 'cc-review': cmd_cc, 'cc-picture': cmd_cc, 'cc-picture-check': cmd_cc,
         'want-picture': cmd_want_picture, 'feedback': cmd_feedback}[args.cmd](args)
    except Stop as e:
        say(str(e))
        return 1
    return 0

if __name__ == '__main__':
    sys.exit(main())
