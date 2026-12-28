// A point's summary: one or two sentences on what the point covers, shown as a quiet lead line above its card (leadHtml
// in src/40-home.js), on Learn cards and the point sheet.
// With no browser, through check_content.mjs --json as content/pipeline.py runs it: a good summary passes, with maths in
// it counting one word a piece; more than 30 words, more than two sentences, no full stop at the end, an opening that
// talks about the page or the student ("In this page", "This page will", "Learn about" and the like), naming the page
// or card anywhere, the remember line repeated, a banned word, a dash, maths as plain text in a maths course, LaTeX that
// does not parse and pairs half in maths and half as text all fail; "the point \((1, 2)\)" in maths passes; a missing
// summary passes, and fails only when the pipeline asks for one (needSummary, for points just written); and the full
// check passes, counts the points with no summary in a warning, and finds none missing in the pilot course.
// In v2, on the pilot course (Mathematics Advanced, Year 11), at 360 px in light and dark: the lead line under the title
// of a Learn card and at the top of the point sheet, above the card's lines, with its maths drawn, in the quieter ink,
// a touch larger than the card's lines, with no label, and no sideways scroll; and no lead line on a point with none.
// node summaries.mjs shots saves summary-card and summary-sheet, light and dark, at 390 by 844.
import fs from 'fs';
import os from 'os';
import path from 'path';
import { spawnSync } from 'child_process';
import { fileURLToPath } from 'url';
import { open, check, SHOTS } from './lib.mjs';
import { loadContent } from '../content/load.mjs';
const R = [], SHOTS_ONLY = process.argv[2] === 'shots';
const ROOT = fileURLToPath(new URL('../', import.meta.url));
const PILOT = 'nsw-mat-adv-11';

if (!SHOTS_ONLY) {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'stratos-summaries-'));
  // A point that passes every check, with its summary set to the text being tried.
  const point = summary => Object.assign({
    title: 'A plain point', remember: 'One line to remember.',
    card: ['The first line of the card.', 'The second line of the card.', 'The third line of the card.'],
    a: {q: 'Which option is right?', opts: ['The right one', 'A wrong one', 'Another wrong one', 'A third wrong one'], why: 'Because it is right.', clue: 'Read the card.'},
    b: {d: 2, q: 'Which option is right here?', opts: ['The right one', 'A wrong one', 'Another wrong one', 'A third wrong one'], why: 'Because it is right.', clue: 'Read the card.'}
  }, summary === undefined ? {} : {summary});
  // The problems the content check finds in one point, as the pipeline asks for them.
  function problems(summary, o = {}) {
    const f = path.join(dir, 'in.json');
    fs.writeFileSync(f, JSON.stringify({kind: o.kind || 'standard', subject: o.subject || 'Testing', ...(o.need ? {needSummary: true} : {}), points: {'tst-one': point(summary)}}));
    const out = spawnSync('node', ['check_content.mjs', '--json', f], {cwd: ROOT, encoding: 'utf8'});
    return JSON.parse(out.stdout)['tst-one'];
  }
  const passes = (s, o) => problems(s, o).length === 0;
  const caught = (s, word, o) => problems(s, o).some(p => p.includes(word));

  check(passes('How a firm sets its price, and why a higher price can lower the number of goods sold.'), 'a plain summary passes', R);
  check(passes('What a function is. How the vertical line test shows one on a graph.'), 'two sentences pass', R);
  check(passes('How the axis \\(x = -\\frac{b}{2a}\\) of \\(y = ax^{2} + bx + c\\) gives the vertex, the turning point, of the parabola.', {kind: 'maths', subject: 'Mathematics'}),
    'a summary with maths passes in a maths course', R);
  const long = 'How ' + Array.from({length: 30}, (_, i) => 'word' + i).join(' ') + ' here.';
  check(caught(long, 'Keep it to 30'), 'more than 30 words is caught', R);
  check(passes('How ' + Array.from({length: 26}, (_, i) => 'word' + i).join(' ') + ' and \\(y = \\frac{-b \\pm \\sqrt{b^{2} - 4ac}}{2a} + c\\).', {kind: 'maths', subject: 'Mathematics'}),
    'a piece of maths counts as one word, however long', R);
  check(caught('What it is. How it works. Why it matters.', 'Keep it to one or two'), 'three sentences are caught', R);
  check(caught('How a firm sets its price', 'full stop'), 'a summary with no full stop at the end is caught', R);
  for (const s of ['In this page, you find out how a firm sets its price.', 'This page will explain how a firm sets its price.', 'Learn about how a firm sets its price.',
    'This point covers how a firm sets its price.', 'Explore how a firm sets its price.', 'You will see how a firm sets its price.', 'Here we look at how firms set prices.',
    'An introduction to how a firm sets its price.', 'Covers how a firm sets its price.', 'About how a firm sets its price.', 'In the lesson, firms set prices.'])
    check(caught(s, 'starts by talking about the page'), 'an opening that talks about the page or the student is caught: ' + s, R);
  check(caught('How a firm sets its price, as this card shows.', 'talks about the page'), 'naming the card anywhere is caught', R);
  check(passes('How to find the gradient at the point \\((1, 2)\\) on a curve.', {kind: 'maths', subject: 'Mathematics'}), '"the point" followed by a coordinate is maths, not the page, so it passes', R);
  check(caught('One line to remember.', 'repeats its remember line'), 'a summary that repeats the remember line is caught', R);
  check(caught('How a firm makes a crucial choice about its price.', 'banned word'), 'a banned word is caught', R);
  check(caught('How a firm sets its price — and why.', 'dash'), 'a dash is caught', R);
  check(caught('How to solve x^2 = 9 by taking a square root.', 'writes maths as plain text', {kind: 'maths', subject: 'Mathematics'}), 'maths as plain text is caught in a maths course', R);
  check(caught('How to read \\(\\frac{1}{2\\).', 'brace', {kind: 'maths', subject: 'Mathematics'}) || problems('How to read \\(\\frac{1}{2\\).', {kind: 'maths', subject: 'Mathematics'}).length > 0,
    'LaTeX that does not parse is caught', R);
  check(problems('How the points (1, 2) and \\((3, 4)\\) give a gradient.', {kind: 'maths', subject: 'Mathematics'}).some(p => /pair|coordinate|maths and as plain text/i.test(p)),
    'pairs written half in maths and half as text are caught', R);
  check(problems('  ').some(p => p.includes('empty')), 'an empty summary is caught', R);
  check(passes(undefined), 'a point with no summary yet passes the check', R);
  check(caught(undefined, 'has no summary', {need: true}) && passes('How a firm sets its price.', {need: true}),
    'and fails it only when the pipeline asks for one, for a point just written', R);

  const all = spawnSync('node', ['check_content.mjs'], {cwd: ROOT, encoding: 'utf8'});
  const warned = /(\d+) points have no summary yet/.exec(all.stdout);
  check(all.status === 0 && /no problems found/.test(all.stdout) && warned && +warned[1] > 0, 'the full check passes, with a warning that counts the points with no summary yet (' + (warned && warned[1]) + ')', R);
  const block = all.stdout.split('\n').reduce((o, l) => (/^\S/.test(l) ? o.push([l]) : o.length && o[o.length - 1].push(l), o), []).find(b => /^Mathematics, Year 11:/.test(b[0]) && b.some(l => /56 points/.test(l)));
  check(block && !block.some(l => /no summary yet/.test(l)), 'the pilot course has no point without a summary', R);
  const C = loadContent(), pilot = C.MADE_COURSES.find(c => c.id === PILOT), ids = pilot.units.flatMap(u => u.chapters.flatMap(c => c.points));
  check(ids.length === 56 && ids.every(id => typeof C.MADE_BANKS.mat[id].summary === 'string' && Object.keys(C.MADE_BANKS.mat[id])[1] === 'summary'),
    'every one of its ' + ids.length + ' points has a summary, under its title in the bank', R);
  fs.rmSync(dir, {recursive: true, force: true});
}

// ---------- in v2 ----------
// Opens a course the way a reload after picking it does.
const useCourse = async (p, id) => { await p.evaluate(c => localStorage.setItem('stratos2.v1', JSON.stringify({subject: c, picked: 1})), id); await p.reload(); await p.waitForTimeout(300); };
const press = (p, act, data) => p.evaluate(([a, d]) => { const x = document.createElement('button'); x.dataset.act = a; Object.assign(x.dataset, d); document.querySelector('#v-home').append(x); x.click(); x.remove(); }, [act, data]);
const drawn = (p, sel) => p.waitForFunction(s => { const m = [...document.querySelectorAll(s + ' math-span')]; return m.length && m.every(x => x.shadowRoot && x.shadowRoot.querySelector('[part="render"]') && x.shadowRoot.querySelector('[part="render"]').innerHTML.length); }, sel, {timeout: 10000}).catch(() => {});
// The lead line and what is around it, as the page shows it.
const lead = (p, scope) => p.evaluate(s => {
  const el = document.querySelector(s + ' .lead'); if (!el) return null;
  const line = document.querySelector(s + ' .lines > p'), cs = getComputedStyle(el), ls = getComputedStyle(line);
  const prev = el.previousElementSibling, next = el.nextElementSibling;
  return {text: el.innerText, maths: el.querySelectorAll('math-span').length, size: parseFloat(cs.fontSize), lineSize: parseFloat(ls.fontSize), colour: cs.color, lineColour: ls.color,
    ink2: getComputedStyle(document.documentElement).getPropertyValue('--ink-2').trim(), bold: el.querySelector('b') !== null, prev: prev && prev.className, next: next && next.className,
    first: el === el.parentElement.firstElementChild, wide: Math.max(document.scrollingElement.scrollWidth - innerWidth, el.scrollWidth - el.clientWidth)};
}, scope);

// Serves the page with NSW Economics' first point as it was before its summary, to check a point with none.
const noSummary = ctx => ctx.route(/\/v2\.html/, async r => {
  const res = await r.fetch(), body = await res.text();
  const out = body.replace(/(\{id: 'c1p1', title: '[^']*',) summary: '(?:[^'\\]|\\.)*',/, '$1');
  if (out === body) throw new Error('noSummary found no summary on c1p1 to take out');
  await r.fulfill({response: res, body: out});
});

for (const scheme of ['light', 'dark']) {
  const {b, p, errs} = await open({w: SHOTS_ONLY ? 390 : 360, h: SHOTS_ONLY ? 844 : 760, scheme, route: noSummary});
  await useCourse(p, PILOT);
  // Learn: the first point of chapter 2 (Quadratic functions), whose summary has maths in it.
  await press(p, 'learnch', {ch: 'nsw-mat-adv-11-1-2'}); await p.waitForTimeout(400);
  await drawn(p, '#learnFeed .slide.card .lead'); await p.waitForTimeout(300);
  const card = await lead(p, '#learnFeed .slide.card');
  if (SHOTS_ONLY) await p.screenshot({path: SHOTS + 'summary-card-' + scheme + '.png'});
  else {
    check(card && /^How the parts of/.test(card.text) && card.maths === 1 && !/\\/.test(card.text), scheme + ': the Learn card shows the summary, with its maths drawn and no LaTeX', R);
    check(card && card.prev === 'ctitle' && card.next === 'lines', scheme + ': it sits under the title and above the card\'s lines', R);
    check(card && card.size > card.lineSize && card.colour !== card.lineColour && !card.bold, scheme + ': a touch larger than the lines (' + (card && card.size) + ' px), in the quieter ink, with no label', R);
    check(card && card.wide <= 0, scheme + ': no sideways scroll at 360 px', R);
  }
  // The point sheet: the summary first, above where the point stands and its card.
  await useCourse(p, PILOT);
  await press(p, 'point', {p: 'mat-circles'}); await p.waitForTimeout(300);
  await drawn(p, '#sheetBody .lead'); await p.waitForTimeout(200);
  const sheet = await lead(p, '#sheetBody');
  if (SHOTS_ONLY) await p.screenshot({path: SHOTS + 'summary-sheet-' + scheme + '.png'});
  else {
    check(sheet && /^How to read the centre and radius/.test(sheet.text) && sheet.maths === 1 && sheet.first && sheet.next === 'statusline', scheme + ': the point sheet opens with the summary, above where the point stands and its card', R);
    check(sheet && sheet.colour !== sheet.lineColour && sheet.wide <= 0, scheme + ': in the quieter ink, with no sideways scroll', R);
  }
  await p.click('#sheetClose'); await p.waitForTimeout(100);
  if (!SHOTS_ONLY) {
    // The page is served with the summary of c1p1 taken out (noSummary), so its sheet shows no lead line.
    await useCourse(p, 'eco');
    await press(p, 'point', {p: 'c1p1'}); await p.waitForTimeout(200);
    check(!(await p.locator('#sheetBody .lead').count()) && await p.locator('#sheetBody .lines > p').count() > 2, scheme + ': a point with no summary shows its card with no lead line', R);
    check(!errs.length, scheme + ': no script errors' + (errs.length ? ': ' + errs.join('; ') : ''), R);
  }
  await b.close();
}
console.log(R.join('\n'));
process.exit(0);
