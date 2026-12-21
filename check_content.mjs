// Checks the study content: shape, option lengths, banned words and punctuation.
// Maths is checked for words and punctuation here. tests/maths-content.mjs checks its maths.
// The Economics point bank (econ-points.js) gets the same checks as content.js, and each course that lists its
// points (edexcel-content.js) is checked too: every id it lists is in the bank, every bank point is used,
// and every chapter is marked draft or checked.
// The courses the content pipeline made (src/bank and src/courses, see src/made.js) get the same checks, and more:
// each bank's ids start with its name, each course is for Years 7 to 12 and names a place, and an English course
// never quotes more than 10 words in a row.
// It also warns when a course's right answer is the longest option far more often than chance, which lets a student
// guess by length. content/pipeline.py rebalance fixes a course already written.
// No two questions may ask the same thing word for word, in any bank or in NSW Economics (content.js). The tests find
// each answer by its question's text, and a student studying two courses would meet one question with two answers.
// Maths in a point is LaTeX between \( and \) (content/latex.mjs). Every piece must parse, a title has no maths, and a
// maths point may not write maths as plain text anywhere (a slash as a fraction, a caret, log_, sqrt, <=, ² and the like,
// PLAIN in latex.mjs). Every maths point is in LaTeX now, so this fails in the full check and in --json alike. Options are measured as they look on screen (shown in latex.mjs).
// In any course, a line may not write ordered pairs both in maths and as plain text, such as (1, 2) beside \((1, 5)\),
// and a set in braces is never plain text: it is one piece of maths, \(\{(1, 2), (3, 4)\}\) (pairProblems in latex.mjs).
// A point's figures (cardFigs, q.fig and q.optFigs, see src/06-figure.js) must match the format and their data must agree
// with itself (FIG.pointProblems). Their words go through the same word and maths checks as the rest of the point. A
// question with graphs as its options shows no option text, so it is left out of the longest-option count.
// Figures are graphs, charts, diagrams and images. A chart's stated values and the text beside it are held to its data.
// A diagram or image must have its file in pictures/, a record in pictures/licences.json (an image with its creator, an
// allowed licence and its source), a file under the size limit, and, for a diagram, nothing a diagram may not hold
// (content/pictures.mjs reads the files). Every picture file must have a record, and every record a point that shows it.
// A point's summary (summary, the lead line above its card) is one or two sentences, 30 words at most, ending with a full
// stop, starting with the content itself, never "In this page", "This page will" or "Learn about". It goes through the
// same word and maths checks as the rest of the point (summaryProblems). A point with no summary yet is only counted, in
// a warning: most points get theirs in later sessions.
//   node check_content.mjs                 checks everything in src/
//   node check_content.mjs --json FILE     checks only the points in FILE ({"kind": ..., "subject": ..., "points": {id: point}},
//                                          and "needSummary": true to fail a point with no summary)
//                                          and prints the problems for each as JSON. content/pipeline.py uses this.
import fs from 'fs';
import { loadContent, allBankPoints, unitCourses } from './content/load.mjs';
import { ready, latexProblems, plainMaths, pairProblems, shown, sameMaths, hasMaths } from './content/latex.mjs';
import { pictureEnv, folderProblems } from './content/pictures.mjs';
await ready();
const C = loadContent();
const {TOPIC, MATHS, ECON_POINTS} = C;
const MAKE = new Function(fs.readFileSync(new URL('./src/15-maths-make.js', import.meta.url), 'utf8') + '; return MAKE;')();
/* Figures (graphs stored as data with a point, src/06-figure.js) are checked by the app's own figure code, with the Maths
   Lab's reader for their functions: the shape, each point said to be on a line really on it, each intercept and turning
   point where it is said to be, coordinates written in a label matching the dot, a description, and everything fitting
   inside the axes at the size the app draws it. */
const FIG = new Function(fs.readFileSync(new URL('./lab/maths.js', import.meta.url), 'utf8') + '\n' + fs.readFileSync(new URL('./src/06-figure.js', import.meta.url), 'utf8') + '; return FIG;')();
const PIC_ENV = pictureEnv();
FIG.use(PIC_ENV.records);
const BANK = allBankPoints(C);
const COURSES = unitCourses(C);
// key(?!nes) lets the economist Keynes through, as the ban is on the word key.
const BANNED = /\b(crucial|delve|enhance|foster|garner|highlight|interplay|intricate|key(?!nes)|landscape|meticulous|pivotal|showcase|tapestry|testament|underscore|valuable|vibrant|groundbreaking|renowned)\w*/i;
/* The banned words are a style rule, not a ban on subject vocabulary. These names and terms are taken out of the
   text before the check, so every other use is still caught: "testament" on its own, or "landscape" outside Geography.
   ALLOWED holds proper nouns, allowed in any subject. ALLOWED_IN holds a subject's literal terms, by the subject's name
   (a made course's course line, or the subject in a --json file): landscape in Geography; in Science the names of
   two things students are taught, the dichotomous key (a chart for identifying living things) and the enhanced
   greenhouse effect; and in Biology the lock and key model of how an enzyme fits its substrate, the syllabus's term. */
const ALLOWED = [/\b(?:New|Old) Testaments?\b/g];
const ALLOWED_IN = {Geography: [/\blandscapes?\b/gi], Science: [/\bdichotomous keys?\b/gi, /\benhanced greenhouse effect\b/gi],
  Biology: [/\block[- ]and[- ]key\b/gi]};
const banned = (t, subject) => BANNED.test([...ALLOWED, ...(ALLOWED_IN[subject] || [])].reduce((s, r) => s.replace(r, ''), t));
let problems = [];
const wordCheck = (id, t, subject) => {
  if (typeof t !== 'string') { problems.push(id + ' has a part that is not text'); return; }
  if (banned(t, subject)) problems.push(id + ' banned word in: ' + t);
  if (/[—–]/.test(t)) problems.push(id + ' dash in: ' + t);
  if (/\s{2,}/.test(t)) problems.push(id + ' double space in: ' + t);
};
/* A quote of more than 10 words, in straight or curly quote marks. English courses must not quote set texts at length. */
const longQuote = t => (t.match(/"[^"]*"|“[^”]*”|‘[^’]*’/g) || []).find(q => q.split(/\s+/).filter(Boolean).length > 10);
/* The right option is clearly the longest when it is longer than every wrong option and at least LONG_MARGIN characters
   longer than their average. content/pipeline.py uses the same rule (clearly_longest) to pick the questions to rebalance. */
const LONG_MARGIN = 5;
const clearlyLongest = len => len[0] > Math.max(...len.slice(1)) && len[0] - (len[1] + len[2] + len[3]) / 3 >= LONG_MARGIN;
/* A point's summary: what the point covers, in one or two sentences of at most SUMMARY_MOST words, a piece of maths
   counting as one word. It starts with the content, so it never opens by talking about the page or the student
   (SUMMARY_OPENING), and never names the page, card, lesson or section anywhere (SUMMARY_SELF). It must not repeat the
   remember line. Its words and maths are checked with the rest of the point's text in checkPoint. */
const SUMMARY_MOST = 30;
const SUMMARY_OPENING = /^(?:(?:in|on|with|for|across|throughout)\s+(?:this|the|today's|today’s)\s+(?:page|point|card|lesson|section|topic|chapter)\b|(?:this|the|today's|today’s)\s+(?:page|point|card|lesson|section|topic|chapter)\b|(?:learn|learning|discover|discovering|explore|exploring|explores|find out|understand|understanding|see|let's|let’s|lets|here|today|welcome|get to know|dive|you|we|an?\s+(?:introduction|overview|look|guide|summary))\b|(?:introduces?|introducing|covers?|covering|looks?\s+at|looking\s+at|overview|summary|about)\b)/i;
const SUMMARY_SELF = /\b(?:this|the next|today's|today’s)\s+(?:page|card|lesson|section)\b/i;
const mathsAsWord = t => t.replace(/\\\(.*?\\\)/g, ' M ');
function summaryProblems(p) {
  const s = p.summary;
  if (typeof s !== 'string' || !s.trim()) return ['has a summary that is empty or not text'];
  const out = [], plain = mathsAsWord(s).trim(), words = plain.split(/\s+/).filter(w => /[\p{L}\p{N}]/u.test(w)).length;
  const sentences = (plain.match(/[.!?](?=\s|$)/g) || []).length;
  if (words > SUMMARY_MOST) out.push('has a summary of ' + words + ' words. Keep it to ' + SUMMARY_MOST + ': ' + s);
  if (!/\.$/.test(plain)) out.push('has a summary that does not end with a full stop: ' + s);
  if (sentences > 2) out.push('has a summary of ' + sentences + ' sentences. Keep it to one or two: ' + s);
  if (SUMMARY_OPENING.test(plain.replace(/^["“‘']+/, ''))) out.push('has a summary that starts by talking about the page or the student. Start with the content itself: ' + s);
  else if (SUMMARY_SELF.test(plain)) out.push('has a summary that talks about the page. Say what it covers instead: ' + s);
  if (typeof p.remember === 'string' && sameText(s) === sameText(p.remember)) out.push('has a summary that repeats its remember line. Say what the point covers: ' + s);
  return out;
}
/* One point with a card and two questions. tally counts its questions and how often the right answer is longest.
   kind is the made course's kind (english, maths, theory or standard), for the rules that only some subjects have.
   subject is the course's subject, for the subject terms the banned words let through (ALLOWED_IN). */
function checkPoint(id, p, tally, kind, subject) {
  tally.pts++;
  if (!p.title) problems.push(id + ' has no title');
  if (!Array.isArray(p.card) || p.card.length < 3 || p.card.length > 4) { problems.push(id + ' card has ' + (p.card || []).length + ' lines'); if (!Array.isArray(p.card)) return; }
  if (!p.remember) problems.push(id + ' has no remember line');
  p.card.forEach(l => { if (Array.isArray(l) && (l.length !== 2 || !l[0] || !l[1])) problems.push(id + ' has a card line with a label that is not [label, text]'); });
  if (p.summary === undefined) tally.bare.push(id);
  else for (const m of summaryProblems(p)) problems.push(id + ' ' + m);
  const texts = [p.title, ...(typeof p.summary === 'string' ? [p.summary] : []), p.remember, ...p.card.flat()];
  for (const k of ['a', 'b']) {
    const q = p[k]; tally.qs++;
    if (!q || !q.q || !q.why || !q.clue) { problems.push(id + k + ' is missing a part'); continue; }
    if (!Array.isArray(q.opts) || q.opts.length !== 4 || new Set(q.opts).size !== 4) problems.push(id + k + ' needs four different options');
    if (k === 'b' && ![2, 3].includes(q.d)) problems.push(id + k + ' has no difficulty');
    const len = q.opts.map(o => shown(o).length), rest = Math.max(...len.slice(1));
    if (!q.optFigs) {
      if (len[0] > rest) tally.longest++;
      if (clearlyLongest(len)) tally.clear++;
      tally.margins.push([id + k, len[0] - rest, len.join('/')]);
    }
    q.opts.forEach(o => { if (shown(o).length > 60) problems.push(id + k + ' option is ' + shown(o).length + ' characters' + (hasMaths(o) ? ' as shown' : '') + ': ' + o); if (/[.]$/.test(o)) problems.push(id + k + ' option ends with a full stop: ' + o); });
    texts.push(q.q, q.why, q.clue, ...q.opts);
  }
  for (const w of FIG.of(p)) texts.push(...FIG.texts(w.fig));
  if (p.wants !== undefined) for (const m of wantProblems(p)) problems.push(id + ' ' + m);
  for (const m of FIG.pointProblems(p, PIC_ENV)) problems.push(id + ' ' + m);
  for (const t of texts) wordCheck(id, t, subject);
  for (const t of texts) for (const m of latexProblems(t)) problems.push(id + ' ' + m);
  for (const t of texts) for (const m of pairProblems(t)) problems.push(id + ' ' + m + ', in: ' + t);
  if (hasMaths(p.title)) problems.push(id + ' has maths in its title. Titles are words only: ' + p.title);
  if (kind === 'maths') {
    const found = texts.map(t => [t, plainMaths(t)]).filter(([, m]) => m.length);
    for (const [t, m] of found) problems.push(id + ' writes maths as plain text, ' + m.join('; ') + ', in: ' + t + ' Write the maths in LaTeX between \\( and \\).');
  }
  if (kind === 'english') for (const t of texts) { const q = typeof t === 'string' && longQuote(t); if (q) problems.push(id + ' quotes more than 10 words: ' + q); }
}
/* A point's wants: the pictures the writer could not draw itself, for content/pipeline.py cc-picture. Each names a place
   the point has and no figure fills yet, a kind, and what the picture shows. Publish leaves them out of the bank. */
const PLACE = /^(card [1-4]|[ab]( options)?)$/;
function wantProblems(p) {
  if (!Array.isArray(p.wants)) return ['has wants that are not a list' + (p.wants && p.wants.unreadable ? ' (they could not be read as JSON: ' + p.wants.unreadable + ')' : '') + '. Write pictures as a JSON list, or "" for none'];
  const out = [];
  p.wants.forEach((w, n) => {
    const at = w && typeof w.at === 'string' ? w.at.trim() : '', k = 'want ' + (n + 1) + ' ';
    if (!w || typeof w !== 'object') { out.push(k + 'is not an object'); return; }
    for (const key of Object.keys(w)) if (!['at', 'kind', 'brief', 'why', 'tries', 'notes', 'waiting', 'replaces'].includes(key)) out.push(k + 'has a part it does not take: ' + key);
    if (!['diagram', 'image', 'chart'].includes(w.kind)) out.push(k + 'needs kind: diagram, image or chart');
    if (!PLACE.test(at) || (at.startsWith('card') && +at.slice(5) > (p.card || []).length)) out.push(k + 'has at ' + JSON.stringify(w.at) + ', which the point does not have. Use card 1 to card ' + (p.card || []).length + ', a, b, a options or b options');
    else if (at.startsWith('card') ? (p.cardFigs || {})[at.slice(5)] : p[at[0]] && p[at[0]][at.endsWith('options') ? 'optFigs' : 'fig']) { if (!w.waiting && w.replaces === undefined) out.push(k + 'is for ' + at + ', which already has a figure'); }
    if (typeof w.brief !== 'string' || w.brief.trim().split(/\s+/).length < 5) out.push(k + 'needs a brief: what the picture shows, with every label');
  });
  return out;
}
/* A course's right option is the longest well above chance when the count is at least 2 standard deviations above a
   quarter of its questions (a binomial count with p = 1/4). By luck alone, that happens to about 1 course in 40. A course
   with fewer than 20 questions is too small to tell. A warning does not fail the check. */
const warnings = [];
const report = (name, t, id) => {
  console.log(name + ':', t.pts, 'points,', t.qs, 'questions');
  console.log('  correct option is the longest in', t.longest, 'of', t.qs, '(chance is about', Math.round(t.qs / 4) + '), clearly the longest in', t.clear);
  if (t.bare.length) console.log('  points with no summary yet:', t.bare.length, 'of', t.pts);
  console.log('  largest margins:', t.margins.sort((a, b) => b[1] - a[1]).slice(0, 8).map(m => m[0] + ' +' + m[1] + ' [' + m[2] + ']').join('\n    '));
  const chance = t.qs / 4, sd = Math.sqrt(t.qs * 3 / 16);
  if (t.qs >= 20 && t.longest >= chance + 2 * sd)
    warnings.push(name + (id ? ' (' + id + ')' : '') + ': the correct option is the longest in ' + t.longest + ' of ' + t.qs + ' questions, well above chance (about ' +
      Math.round(chance) + '). ' + t.clear + ' are clearly the longest. ' + (id ? 'Run: py content/pipeline.py rebalance content/outlines/' + id + '.yaml --dry-run' : 'Make the wrong options as long and detailed as the right one.'));
};
const tally = () => ({pts: 0, qs: 0, longest: 0, clear: 0, margins: [], bare: []});

/* Two questions share the same text when they match ignoring capitals, spaces and the mark at the end. asked() lists
   every question of NSW Economics and every bank, by its text, as [id, a or b], leaving out the points in skip. */
const sameText = q => sameMaths(q).toLowerCase().replace(/\s+/g, ' ').replace(/[\s?.!:]+$/, '').trim();
/* A question's text with its graphs, if it has any: "Which graph shows y = x^2?" over two different graphs is two
   different questions. */
const askedKey = q => sameText(q.q) + (q.fig || q.optFigs ? ' with figures ' + FIG.key([q.fig || null, q.optFigs || null]) : '');
function asked(skip) {
  const out = new Map(), add = (id, p) => { for (const k of ['a', 'b']) if (p[k] && typeof p[k].q === 'string') { const t = askedKey(p[k]); (out.get(t) || out.set(t, []).get(t)).push([id, k]); } };
  for (const ch of TOPIC.chapters) for (const p of ch.points) if (!skip.has(p.id)) add(p.id, p);
  for (const [id, p] of Object.entries(BANK)) if (!skip.has(id)) add(id, p);
  return {map: out, add: add};
}
const twins = (map, id, k, q) => (map.get(askedKey(q)) || []).filter(([i, j]) => i !== id || j !== k).map(([i, j]) => i + j);

/* --json FILE: check only the points in it, for content/pipeline.py, and print each point's problems. */
if (process.argv[2] === '--json') {
  const input = JSON.parse(fs.readFileSync(process.argv[3], 'utf8')), out = {};
  // A point in the file takes the place of the bank's copy with the same id, so a point is never its own copy.
  const qs = asked(new Set(Object.keys(input.points)));
  for (const [id, p] of Object.entries(input.points)) if (p && typeof p === 'object') qs.add(id, p);
  for (const [id, p] of Object.entries(input.points)) {
    problems = [];
    const t = tally();
    try { checkPoint(id, p, t, input.kind, input.subject); } catch (e) { problems.push(id + ' could not be checked: ' + e.message); }
    // A point just written or adapted must have a summary (needSummary, from content/pipeline.py). An older point only warns.
    if (input.needSummary && t.bare.length) problems.push(id + ' has no summary. Write one or two sentences, at most ' + SUMMARY_MOST + ' words, on what the card covers');
    for (const k of ['a', 'b']) {
      const q = p && p[k] && p[k].q, same = typeof q === 'string' ? twins(qs.map, id, k, p[k]) : [];
      if (same.length) problems.push(id + k + ' asks the same question, word for word, as ' + same.join(' and ') + ': ' + q.trim() + ' Word it differently.');
    }
    out[id] = problems;
  }
  // Exit only once the answer is written: a large answer through a pipe is cut short by an early exit.
  process.stdout.write(JSON.stringify(out) + '\n', () => process.exit(0));
  await new Promise(() => {});
}

const nsw = tally();
for (const ch of TOPIC.chapters) for (const p of ch.points) checkPoint(p.id, p, nsw);
report('NSW Economics', nsw);

const bank = tally(), used = new Set(), ids = new Set(), seen = new Set();
for (const id of Object.keys(ECON_POINTS)) {
  if (!/^e-[a-z]+$/.test(id)) problems.push(id + ' is not a bank id: e- then lower-case letters');
  seen.add(id);
  checkPoint(id, BANK[id], bank);
}
/* A made bank's ids start with its name and a dash, then lower-case words joined by dashes (bus-sole-trader). */
for (const [name, points] of Object.entries(C.MADE_BANKS)) {
  if (!/^[a-z]{2,4}$/.test(name) || name === 'e') problems.push(name + ' is not a bank name: 2 to 4 lower-case letters, not e');
  for (const id of Object.keys(points)) {
    if (!new RegExp('^' + name + '-[a-z0-9]+(-[a-z0-9]+)*$').test(id)) problems.push(id + ' is not a ' + name + ' bank id: ' + name + '- then lower-case words joined by dashes');
    if (seen.has(id)) problems.push(id + ' is in two banks');
    seen.add(id);
  }
}
const courseIds = new Set(), courseBare = [];
for (const c of COURSES) {
  const t = tally(), isMade = c !== C.EDEXCEL;
  if (!c.id || !c.course || !c.year || !c.name || !c.note) problems.push((c.id || 'a course') + ' is missing its id, course, year, name or note');
  if (courseIds.has(c.id) || ['eco', 'maths'].includes(c.id)) problems.push(c.id + ' is used by two courses');
  courseIds.add(c.id);
  if (isMade) {
    if (!c.row || !c.row.name || !c.row.about) problems.push(c.id + ' has no row name and line for the subject sheet');
    for (const p of [].concat(c.place)) if (p !== 'international' && !C.CURRICULA[p]) problems.push(c.id + ' names a place with no curriculum: ' + p);
    if (!Array.isArray(c.years) || !c.years.length || c.years.some(y => !(y >= 7 && y <= 12))) problems.push(c.id + ' must be for Years 7 to 12, not ' + c.years);
    if (!['standard', 'english', 'maths', 'theory'].includes(c.kind)) problems.push(c.id + ' has no kind: standard, english, maths or theory');
    if (!c.units.some(u => u.chapters.some(ch => ch.points.length))) problems.push(c.id + ' has no chapter with points');
    for (const t of [c.course, c.year, c.name, c.note, c.short, ...(c.row ? [c.row.name, c.row.about] : [])]) wordCheck(c.id, t, c.course);
  }
  for (const u of c.units) {
    if (!u.title) problems.push(c.id + ' has a unit with no title');
    wordCheck(c.id, u.title, c.course);
    for (const ch of u.chapters) {
      if (ids.has(ch.id)) problems.push(ch.id + ' is used by two chapters');
      ids.add(ch.id);
      if (ch.check !== 'draft' && ch.check !== 'checked') problems.push(ch.id + ' check must be draft or checked, not ' + ch.check);
      if (!Array.isArray(ch.points)) problems.push(ch.id + ' has no list of points');
      wordCheck(ch.id, ch.title, c.course);
      for (const pid of ch.points || []) {
        if (!BANK[pid]) { problems.push(ch.id + ' lists ' + pid + ', which is not in the bank'); continue; }
        if (ch.points.indexOf(pid) !== ch.points.lastIndexOf(pid)) problems.push(ch.id + ' lists ' + pid + ' twice');
        used.add(pid);
        checkPoint(pid, BANK[pid], t, c.kind, c.course);
      }
    }
  }
  courseBare.push(...t.bare);
  report(c.course + ', ' + c.year, t, isMade && c.id);
}
for (const [id, p] of Object.entries(BANK)) if (p.wants !== undefined) problems.push(id + ' has wants in the bank. Publish leaves them out: publish its course again');
for (const id of Object.keys(BANK)) if (!used.has(id)) problems.push(id + ' is in the bank but no course lists it');
for (const [q, where] of asked(new Set()).map) if (where.length > 1) problems.push(where.map(([i, k]) => i + k).join(' and ') + ' ask the same question, word for word: ' + q.replace(/ with figures .*/, ' (with the same figures)'));
/* The picture files: each has a record, each record a file and a point that shows it. */
const shownPics = new Set();
for (const p of [...TOPIC.chapters.flatMap(c => c.points), ...Object.values(BANK)]) for (const w of FIG.of(p)) if (w.fig && /^(diagram|image)$/.test(w.fig.kind)) shownPics.add(w.fig.src);
for (const m of folderProblems(shownPics)) problems.push(m);
for (const id of [...TOPIC.chapters.map(c => c.id), ...MATHS.chapters.map(c => c.id)]) if (ids.has(id)) problems.push(id + ' clashes with a course chapter id');
for (const id of ids) if (!/^[a-z0-9]+(-[a-z0-9]+)*$/.test(id)) problems.push(id + ' is not a chapter id: lower-case letters and numbers joined by dashes');

/* Points with no summary yet: a warning, not a failure, until every course has them. A point listed by several courses
   is counted once. */
const bare = new Set([...nsw.bare, ...bank.bare, ...courseBare]);
if (bare.size) warnings.push(bare.size + ' points have no summary yet. Each course above says how many of its points are missing one.');
let mpts = 0, mforms = 0;
for (const ch of MATHS.chapters) for (const p of ch.points) {
  mpts++; mforms += p.forms.length;
  const texts = [ch.title, p.title, p.intro, p.remember, ...p.forms.flatMap((f, i) => MAKE.question(p, {form: i, vals: f.ex}).steps.map(s => s.note))];
  for (const t of texts) wordCheck(p.id, t);
}
console.log('maths:', mpts, 'points,', mforms, 'question templates');
if (warnings.length) console.log('WARNINGS (these do not fail the check):\n  ' + warnings.join('\n  '));
console.log(problems.length ? 'PROBLEMS:\n  ' + problems.join('\n  ') : 'no problems found');
process.exitCode = problems.length ? 1 : 0;
