// Runs every test file in turn and says how many checks passed. Build v2.html first: python3 build.py (py build.py on
// Windows). v2.html is not kept in git, so a fresh copy of the repository has none until it is built.
// The Maths Lab tests (lab-maths.mjs, lab.mjs) need no build: maths-lab.html is the page itself.
// maths-content.mjs checks the maths worked examples and templates without a browser. maths.mjs runs maths in v2,
// maths-practice.mjs runs a maths Practice flight, maths-back.mjs looking back from a maths question, and maths-games.mjs runs maths challenges and races. altitude.mjs checks altitude is written out in full and fits.
// preview.mjs checks the page titles, icons, link preview tags and web app manifests, with no browser.
// fullscreen.mjs checks both pages full screen on phones with safe areas.
// edexcel.mjs runs the Edexcel International A Level Economics course: switching to it, its own progress, Coming soon and Draft.
// places.mjs runs the subject sheet's steps: the country guessed from the phone, the country list and search, the state,
// the international courses in every country, and switching courses.
// intro.mjs checks the intro that plays when v2.html opens. Every other test skips it.
// merge.mjs checks how two copies of the progress are put together, and rls.mjs the rules in supabase/schema.sql,
// both with no browser. account.mjs runs signing in and sync against a fake Supabase.
// welcome.mjs checks the welcome screen on first open, the offer to save progress after the first chapter, and Home's
// top bar (Sign in while signed out, and the store). Every other test skips the welcome screen and the offer.
// first-open.mjs runs a device's first open: the intro, where you study, the course, the welcome screen, then Home.
// Every other test skips the course steps.
// start.mjs checks Where is your class up to?, asked the first time a course opens. Every other test skips it.
// friends-db.mjs checks the friends rules in supabase/friends.sql with no browser, and friends.mjs runs real friends
// (usernames, search, codes, requests, block) on several devices against the fake Supabase.
// messages-db.mjs checks the rules and the filter in supabase/messages.sql with no browser, and messages.mjs runs
// messages between real friends (requests, sending, refused messages, report, warnings and bans) on two devices.
// report-email.mjs checks the email to the owner on each report (supabase/report-email.sql), with no browser.
// challenges-db.mjs checks the challenge rules in supabase/challenges.sql with no browser, and challenges.mjs runs
// challenges between real friends (start, play, result, decline, limits, block) on two devices.
// live-db.mjs checks supabase/live.sql with no browser (who can see a student online, and who can join or send on a
// chat's Realtime channel), and live.mjs runs online status and the typing bubble on several devices.
// week-db.mjs checks the weekly table's rules in supabase/week.sql with no browser, and week.mjs runs the weekly table
// with real friends (sending right answers, the table, the switch, offline, sign out) on several devices.
// feedback-db.mjs checks the rules for Could we improve this? in supabase/feedback.sql with no browser, and feedback.mjs
// runs the link and its sheet (tap, keyboard, a screen reader's words, offline, 360 px in light, dark and Sky).
// inactive-db.mjs checks supabase/inactive.sql with no browser: accounts nobody has used for 2 years deleted with all
// their data, and what counts as use (a sign-in, a sign-in the phone refreshed, progress saved, a new account).
// switches-db.mjs checks supabase/switches.sql with no browser: the three sharing switches off for new accounts, accounts
// from before keeping theirs with a notice to see once, and running the file again changing nothing.
// switches.mjs runs them in v2: a new account's switches off, and the notice an account from before sees once.
// privacy.mjs checks the privacy policy page: the Privacy row on You, the link on the sign-in sheet, and the time limits
// it gives matching supabase/*.sql.
// pipeline.mjs runs the content pipeline's tests (content/test_pipeline.py) with a stand-in for the API, and made.mjs
// runs the course the pipeline made for those tests (tests/made/) in v2, built as v2-made.html.
// words.mjs checks the banned words in check_content.mjs with no browser: the names and subject terms it lets through.
// coords.mjs checks, with no browser, that no line writes ordered pairs both in maths and as plain text, and that no set
// in braces is plain text, while words, citations and numbers in brackets still pass.
// questions.mjs checks, with no browser, that check_content.mjs fails when two questions in any banks share the same text.
// latex.mjs checks the rules for maths written in LaTeX (content/latex.mjs) and convert_maths.py's safe swaps, with no
// browser, and maths-text.mjs draws that maths in v2 on the pilot chapter (Mathematics Advanced, Families of graphs).
// units.mjs runs two Victorian test courses the pipeline made (tests/units/) in v2, built as v2-units.html: courses
// grouped by Units 1 and 2 and Units 3 and 4, and a state's courses showing once it has one.
// point-sheets.mjs opens every maths point's sheet at 360 px and checks none scrolls sideways.
// summaries.mjs checks a point's summary: its rules in check_content.mjs with no browser, and the lead line above the card
// on Learn cards and the point sheet in v2, on the pilot course (Mathematics Advanced, Year 11).
// figures.mjs checks graphs stored as data (src/06-figure.js): the format and the content check's maths with no browser, and
// the pilot graphs in v2 (Edexcel's Price determination and Mathematics Advanced's Families of graphs), tapped and keyed.
// pictures.mjs checks charts, slope fields, diagrams and images (src/06-figure.js): their content checks with no browser,
// and the pilot pictures in v2 with a test course (tests/pictures/), pictures as options tapped and keyed.
// site.mjs builds the live site the way GitHub does (build.py --site) and checks every file the pages use is in it.
import { spawnSync } from 'child_process';
import { fileURLToPath } from 'url';
import fs from 'fs';
if (!fs.existsSync(new URL('../v2.html', import.meta.url))) {
  console.log('There is no v2.html to test. Build it first, from the repository folder: ' + (process.platform === 'win32' ? 'py' : 'python3') + ' build.py');
  process.exit(1);
}
const runs = [['flow.mjs'], ['social.mjs'], ['edge.mjs'], ['monkey.mjs', '1500', '7'], ['monkey.mjs', '1500', '4242'], ['lab-maths.mjs'], ['lab.mjs'], ['maths-content.mjs'], ['maths.mjs'], ['maths-practice.mjs'], ['maths-back.mjs'], ['maths-games.mjs'], ['edexcel.mjs'], ['places.mjs'], ['altitude.mjs'], ['preview.mjs'], ['fullscreen.mjs'], ['intro.mjs'], ['merge.mjs'], ['rls.mjs'], ['account.mjs'], ['friends-db.mjs'], ['friends.mjs'], ['messages-db.mjs'], ['report-email.mjs'], ['messages.mjs'], ['challenges-db.mjs'], ['challenges.mjs'], ['live-db.mjs'], ['live.mjs'], ['week-db.mjs'], ['week.mjs'], ['feedback-db.mjs'], ['inactive-db.mjs'], ['switches-db.mjs'], ['switches.mjs'], ['feedback.mjs'], ['privacy.mjs'], ['welcome.mjs'], ['first-open.mjs'], ['start.mjs'], ['pipeline.mjs'], ['made.mjs'], ['units.mjs'], ['words.mjs'], ['coords.mjs'], ['questions.mjs'], ['latex.mjs'], ['maths-text.mjs'], ['point-sheets.mjs'], ['summaries.mjs'], ['figures.mjs'], ['pictures.mjs'], ['site.mjs']];
let ok = 0, bad = 0;
for (const r of runs) {
  const out = spawnSync('node', r, {cwd: fileURLToPath(new URL('.', import.meta.url)), encoding: 'utf8'});
  const text = (out.stdout || '') + (out.stderr || '');
  const pass = (text.match(/^ok /gm) || []).length, fail = (text.match(/^FAIL /gm) || []).length;
  const broke = out.status !== 0 || /ERRORS after|PAGEERROR|errors: \[[^\]]/.test(text);
  ok += pass; bad += fail + (broke && !fail ? 1 : 0);
  console.log((broke ? 'FAILED ' : 'passed ') + r.join(' ') + ': ' + pass + ' checks ok' + (fail ? ', ' + fail + ' failed' : ''));
  if (broke) console.log(text.split('\n').filter(l => !l.startsWith('ok ')).join('\n'));
}
console.log(bad ? 'SOME TESTS FAILED' : 'all tests passed (' + ok + ' checks)');
process.exit(bad ? 1 : 0);
