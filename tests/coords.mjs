// Coordinates, ordered pairs and sets in check_content.mjs, with no browser (pairProblems in content/latex.mjs). A line
// may not write ordered pairs both in maths and as plain text, such as (1, 2) beside \((1, 5)\), and a set in braces is
// never plain text. Words, citations and numbers in brackets still pass, and so does a plain coordinate on its own.
// Each case runs check_content.mjs --json, the way content/pipeline.py does.
import fs from 'fs';
import os from 'os';
import path from 'path';
import { spawnSync } from 'child_process';
import { fileURLToPath } from 'url';
import { check } from './lib.mjs';
const R = [];
const ROOT = fileURLToPath(new URL('../', import.meta.url));
const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'stratos-coords-'));

// A point that passes every check, with one card line set to the text being tried. option puts the text in as
// question a's right option instead.
const point = (line, option) => ({
  title: 'A plain point', remember: 'One line to remember.',
  card: ['The first line of the card.', option ? 'The second line of the card.' : line, 'The third line of the card.'],
  a: {q: 'Which option is right?', opts: [option ? line : 'The right one', 'A wrong one', 'Another wrong one', 'A third wrong one'], why: 'Because it is right.', clue: 'Read the card.'},
  b: {d: 2, q: 'Which option is right here?', opts: ['The right one', 'A wrong one', 'Another wrong one', 'A third wrong one'], why: 'Because it is right.', clue: 'Read the card.'}
});
// The problems the content check finds in one line, in a maths course unless another kind is given.
function problems(line, {kind = 'maths', subject = 'Mathematics', option = false} = {}) {
  const f = path.join(dir, 'in.json');
  fs.writeFileSync(f, JSON.stringify({kind, subject, points: {'tst-one': point(line, option)}}));
  const out = spawnSync('node', ['check_content.mjs', '--json', f], {cwd: ROOT, encoding: 'utf8'});
  return JSON.parse(out.stdout)['tst-one'];
}
const passes = (line, o) => { const p = problems(line, o); if (p.length) console.log('  unexpected: ' + p.join(' | ')); return p.length === 0; };
const mixed = (line, o) => problems(line, o).some(p => p.includes('both in maths and as plain text'));
const plainSet = (line, o) => problems(line, o).some(p => p.includes('writes a set in braces as plain text'));

check(passes('A plain line about nothing in particular.'), 'a plain line passes', R);

// Pairs half in maths, half in plain text, fail.
check(mixed('A relation links inputs to outputs. Example: {(1, 2), \\((1, 5)\\), (3, 4)}.'), 'the old mat-functions-relations card line is caught', R);
check(mixed('The line passes through (1, 7) and \\((4, 19)\\).'), 'a plain pair beside a pair in maths is caught', R);
check(mixed('At (0, 0) the sign is wrong, but at \\((2, -3)\\) it is right.'), 'a pair in maths with a negative number, beside a plain pair, is caught', R);
check(mixed('\\(P(2, -1)\\) and the point (3, 4) are on the line.'), 'a named point in maths beside a plain pair is caught', R);
check(mixed('The line cuts the circle at \\((1, \\sqrt{3})\\) and (1, -2).'), 'a pair with a root in maths beside a plain pair is caught', R);
check(mixed('The vertex is (h, k), here \\((3, -4)\\).'), 'a plain pair of letters beside a pair in maths is caught', R);
check(mixed('Move from (−2, 3) to \\((0, 3)\\).'), 'a plain pair with a minus sign beside a pair in maths is caught', R);
check(mixed('The point (1, 2, 3) and \\((4, 5, 6)\\) are in space.'), 'ordered triples are caught the same way', R);
check(mixed('Profit is highest at (6, 240) and \\((6, 240)\\) is the vertex.', {kind: 'standard', subject: 'Business Studies'}), 'a mixed line is caught in any course, not only maths', R);
check(mixed('{(1, 4), \\((2, 4)\\), (3, 7)}', {option: true}), 'a mixed option is caught', R);

// A set in braces written as plain text fails, whatever is in it.
check(plainSet('{(1, 4), (2, 4), (3, 7)}', {option: true}), 'a plain-text set of pairs as an option is caught', R);
check(plainSet('The relation {(1, 2), (3, 4)} has two pairs.'), 'a plain-text set of pairs in a card line is caught', R);
check(plainSet('The domain is {1, 2, 3} and the range is {4, 5}.'), 'a plain-text set of numbers is caught', R);
check(plainSet('The set {\\((1, 2)\\), \\((3, 4)\\)} has two pairs.'), 'plain braces around pairs in maths are caught', R);
check(plainSet('The whole numbers {0, 1, 2, ...} go on forever.'), 'a plain-text set ending in ... is caught', R);
check(plainSet('The set {a, b, c} has three letters.', {kind: 'standard', subject: 'Business Studies'}), 'a plain-text set is caught in any course', R);

// Written in maths, the same pairs and sets pass.
check(passes('Example: \\(\\{(1, 2), (1, 5), (3, 4)\\}\\) is a relation.'), 'a set of pairs in one piece of maths passes', R);
check(passes('\\(\\{(1, 4), (2, 4), (3, 7)\\}\\)', {option: true}), 'a set of pairs in maths as an option passes', R);
check(passes('The domain is \\(\\{1, 2, 3\\}\\) and the range is \\(\\{4, 5\\}\\).'), 'sets of numbers in maths pass', R);
check(passes('The line passes through \\((1, 7)\\) and \\((4, 19)\\).'), 'two pairs both in maths pass', R);
check(passes('The vertex is \\((3, -4)\\), and \\(a > 0\\).'), 'a pair in maths with other maths passes', R);

// A plain coordinate on its own is still allowed (PLAIN in latex.mjs), even beside other maths.
check(passes('A line passes through (1, 7) and (4, 19).'), 'plain pairs with no maths in the line pass', R);
check(passes('At (0, 0), \\(0 > 1\\) is false, so shade the other side.'), 'a plain pair beside maths that is not a pair passes', R);
check(passes('A relation pairs (x, y) values, and \\(f(x)\\) names the output.'), 'a plain pair beside f(x), which has no comma, passes', R);

// Brackets that are not ordered pairs pass beside a pair in maths.
check(passes('The vertex \\((3, -4)\\) was found first (Smith, 2004).'), 'a citation beside a pair in maths passes', R);
check(passes('The roots \\((1, 0)\\) and \\((5, 0)\\) are on the axis (1, 2 and 3 are not roots).'), 'a list in brackets beside a pair in maths passes', R);
check(passes('Step (2) finds the vertex \\((3, -4)\\).'), 'a number in brackets beside a pair in maths passes', R);
check(passes('The point \\((2, 5)\\) is on the line (see the graph, above).'), 'words in brackets beside a pair in maths pass', R);
check(passes('The interval \\([0, 5)\\) holds 0 (and 4, but not 5).'), 'an interval in maths beside words in brackets passes', R);
check(passes('Rows (3, 4, 5, 6) beside \\((1, 2)\\) are a list, not a pair.'), 'four numbers in brackets are a list, not a pair', R);
check(passes('Area grows like x^{2}, and \\(\\frac{1}{x}\\) shrinks.', {kind: 'standard', subject: 'Science'}), 'braces after ^, a letter or } are LaTeX, not a set', R);
check(passes('The firm had sales of 120 (in 2024) and costs of 80.', {kind: 'standard', subject: 'Business Studies'}), 'plain numbers in brackets pass in another course', R);

// The whole content in src/ passes, with every set and pair written whole.
const all = spawnSync('node', ['check_content.mjs'], {cwd: ROOT, encoding: 'utf8'});
check(all.status === 0 && /no problems found/.test(all.stdout), 'node check_content.mjs passes on everything in src/', R);

fs.rmSync(dir, {recursive: true, force: true});
console.log(R.join('\n'));
