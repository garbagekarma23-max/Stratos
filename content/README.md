# The content pipeline

Turns a course outline into study content for Stratos. You write the outline: the course, its units and chapters, and a short brief for each point, in your own words. First the pipeline looks for points already written, in any course, subject or state: a point can be reused as it is, adapted with small changes, or written new (see Reusing points from other courses and states). Then it sends each chapter to Claude, which writes the card, the remember line, the check question and the practice question for each point. The content check runs on each one, then a separate Claude call checks it for wrong answers, options that could also be right, and factual errors. You review only the points it flags, on a page on your own computer. Then the pipeline writes the cleared points into the app.

The commands below are for PowerShell on Windows. They also work in Git Bash, so Claude Code can run them as written.

## For Claude Code

If you are Claude Code helping the owner with these steps:

- Never ask for the API key, and never read, set, print or save it. The owner sets it in a PowerShell window of their own (step 5), and runs `run`, `run-many`, `recheck`, `rebalance` and the exact `estimate` there, with or without `--now`. When it is time, give them the command to paste.
- You can run every other step: `status`, `estimate` (a rough one, with no key), `autoreview` and `autoreject` (they make no API calls), `feedback import` (step 15, no API calls), `recheck --dry-run` and `rebalance --dry-run` (rough estimates, with no key), the Claude Code steps, `review`, `publish`, the build, the checks and git.
- `py content/pipeline.py review` keeps running until it is stopped: start it in the background, then tell the owner the address.
- The Claude Code steps (`cc-write`, `cc-check` and `cc-review`, step 11, and `cc-picture` and `cc-picture-check`, step 14) make no API calls. Run them when the owner pastes their prompt. Never check a point yourself: each check goes to a new subagent that sees only its task file.
- Never edit `src/bank/` or `src/courses/` by hand. A change to a point goes through the review page, then `publish`.
- Follow CLAUDE.md in the repository folder, as in any session.

## 1. Install the tools (once)

Open PowerShell and run:

```powershell
winget install --id Git.Git -e
winget install --id Python.Python.3.13 -e
winget install --id OpenJS.NodeJS.LTS -e
```

Close PowerShell and open it again, so it finds the new tools. Then check each one prints a version:

```powershell
git --version
py --version
node --version
```

If you don't have Claude Code yet, install it with `irm https://claude.ai/install.ps1 | iex`, then close and reopen PowerShell. The steps are at https://code.claude.com/docs if that line has changed.

## 2. Get the repository

```powershell
cd $HOME\Documents
git clone https://github.com/garbagekarma23-max/Stratos.git
cd Stratos
```

Every command from here on runs in this `Stratos` folder. To get the latest version later, run `git pull` in it.

## 3. Install the libraries (once)

```powershell
py -m pip install -r content/requirements.txt
cd tests
npm install
cd ..
```

The first line installs the Anthropic library and PyYAML for the pipeline. The other three install what the content's database tests need.

## 4. Set up the Anthropic Console (once)

1. Sign in at https://platform.claude.com and add a payment method under Billing.
2. Set a spending limit for the whole account: on the Billing page (https://platform.claude.com/settings/billing), under Spend limits, choose **Set limit** and enter a monthly amount, such as US$20.
3. Make a workspace just for this: Settings, then Workspaces, then create one called `Stratos content`. Give it its own spend limit, such as US$10 a month. (The default workspace can't have one.)
4. Make the API key inside that workspace: Settings, then API keys, then **Create key**, and pick the `Stratos content` workspace. Copy it. The Console shows it only once.
5. Keep the key in a password manager. Never put it in this folder, in a chat, in an email or in a screenshot.
6. If you pay with prepaid credits, buy a small amount and turn auto-reload off. That is a third limit.

When a limit is reached, the API stops answering, and the pipeline stops with a message saying so. Run it again once the limit allows.

## 5. Set the key for one PowerShell window

Open a **new** PowerShell window for this, separate from the one Claude Code runs in. Claude Code uses `ANTHROPIC_API_KEY` itself if it starts in a window that has it, which would bill its own work to this key.

```powershell
cd $HOME\Documents\Stratos
$k = Read-Host 'Anthropic API key' -AsSecureString
$env:ANTHROPIC_API_KEY = [System.Net.NetworkCredential]::new('', $k).Password
Remove-Variable k
```

Paste the key when it asks. It shows as stars, and it is not saved in PowerShell's history. The key lives only in this window and is gone when you close it. To check it is there without showing it:

```powershell
if ($env:ANTHROPIC_API_KEY) { 'The key is set.' }
```

## 6. Check the cost

```powershell
py content/pipeline.py estimate content/outlines/nsw-bus-11.yaml
```

In the key window, it counts the real prompts with the API, which is free. Anywhere else it gives a rough figure from the length of the prompts. The first time, it also writes an id under each chapter and point title in the outline.

It shows each step, the model that does it and how hard it thinks, then two totals: with batches (the default) and with `--now` (step 7), which costs twice as much. Add `--settings original` to see the cost with the first run's settings. Give it several outlines, or a folder of them, for one combined estimate.

There are two sets of settings to pick from, at the top of `content/pipeline.py`:

| Step | `original` (the first run) | `cheaper` (a new course) |
| --- | --- | --- |
| Match | Claude Opus 5.5, low effort. A match it is not highly sure of comes to you | Claude Haiku 5.5, medium effort. Every reuse, and an adapt it is not highly sure of, goes to Claude Opus 5.5, medium effort |
| Adapt | Claude Opus 5.5, medium effort | Claude Sonnet 5.5, low effort |
| Write | Claude Opus 5.5, medium effort, one point per request | Claude Sonnet 5.5, low effort, a chapter per request |
| Check | Claude Opus 5.5, high effort, every point | Claude Opus 5.5, high effort, every point |
| Fix | Claude Opus 5.5, medium effort | Claude Opus 5.5, medium effort |

The trial of nsw-bus-11 on `cheaper` (step 10) matched the first run's quality and flag rate, at about half the cost.

A third set, `screened`, is `cheaper` with a Claude Haiku 5.5 check before the Opus one: only the points Haiku flags or is not sure of go on to Opus. In the trial, Haiku sent all 20 points on, so it saved nothing. It stays in the code in case a later Haiku does better, and a course only uses it if you run it with `--settings screened`.

A course keeps the settings it started on. nsw-bus-11 started before there were settings, so it stays on `original` unless you run it with `--settings cheaper`.

For the Business Studies chapter (20 points), the estimate gives:

| | `original` | `cheaper` |
| --- | --- | --- |
| With batches | US$0.73 to US$0.90 (3.7 to 4.5 cents a point) | US$0.40 to US$0.54 (2 to 2.7 cents a point) |
| With `--now` | US$1.46 to US$1.79 | US$0.80 to US$1.07 |

These match what the two runs of nsw-bus-11 cost with batches: about 3.7 cents a point on `original` (US$0.73 for 20 points) and about 2 cents on `cheaper`. Claude's output, thinking included, is the uncertain part, and the estimate's guess for it at each step is set from those runs. Batch prices are half the normal price: per million tokens in and out, Opus US$2 and US$10, Sonnet US$1 and US$5, Haiku US$0.05 and US$0.25.

## 7. Write and check the points

In the key window:

```powershell
py content/pipeline.py run content/outlines/nsw-bus-11.yaml --max-dollars 5
```

- `--max-dollars` is the most this course may cost in total, counting earlier runs. The pipeline refuses to send a batch that could take it past that.
- Before sending anything, it shows how the points split (reuse, adapt, new, and how many are still to be matched) and the estimate, as `estimate` does. Once matching has decided more points, it shows the split again before the next batch.
- Each step is one batch, so a run waits for several in turn: matching (for points the shortlist found a likely bank point for), adapting, writing, checking and fixes. Batches usually take under an hour each, at most 24.
- `--now` sends the requests to the normal API instead, 4 at a time, so a run finishes in minutes. It costs twice as much, and it only runs when at most 50 points are waiting. Use it for tests and small courses:

  ```powershell
  py content/pipeline.py run content/outlines/nsw-bus-11.yaml --now --max-dollars 5
  ```

  If you press Ctrl+C during `--now`, the requests still running are lost but may be billed. The pipeline counts their highest possible cost as spent, so `--max-dollars` still holds.
- `--settings cheaper`, `--settings original` or `--settings screened` changes the course's settings, and they are saved for its next runs.
- You can press Ctrl+C at any time and run the same command later. Everything is saved as it arrives, in `content/work/nsw-bus-11/`, and nothing is sent twice.
- `--no-wait` sends or collects once, then stops instead of waiting.
- `py content/pipeline.py status content/outlines/nsw-bus-11.yaml` shows where each point is, with no API calls.
- At the end of each run it prints, for the course, the cost per point written, how many points were flagged for you, and how many went to the Opus checker (with `screened`, also why).

### Several courses at once

```powershell
py content/pipeline.py run-many content/outlines --max-dollars 20
```

`run-many` takes several outlines, or a folder of them. It shows the combined estimate first, then puts every course's requests for a round into one shared batch: all the writing together, then all the checks and all the fixes. A batch with more than 5,000 requests is split into several (`BATCH_MOST` at the top of `pipeline.py`), to stay inside the account's batch queue.

- `--max-dollars` is the most all the courses may cost together, counting earlier runs. Each course gets a share: what it has spent, plus the rest split by how much each could still cost. The shares are printed before anything is sent. A course that would pass its share is held back and the others carry on. Run the same command again to share out the money again.
- Each course keeps its own work folder, settings and costs, and a course whose outline has a problem, or that stops, does not hold up the others.
- `--now`, `--settings` and `--no-wait` work as with `run`. At the end it prints the numbers for each course.

## Reusing points from other courses and states

Many ideas are taught in more than one course: supply and demand in NSW Economics and in Victoria's, z-scores in two maths courses, the share market in Business Studies and Economics. A point reused as it is costs nothing more to write or check, and a student's progress on it counts in every course that has it. So before writing, each new point is matched against every point already published, in every bank.

### How a point is matched

1. **The shortlist, with no API call.** Every published point in every bank gets a score from the words it shares with the new point's title and brief (rare words count for more, and "multi-stage" counts the same as "multistage"). The score is lowered for a different subject (Business Studies and Economics count as the same, and so do the maths courses) and for years far apart. The best 5 (`MATCH_MOST`) that score at least 0.2 (`MATCH_MIN`) go on. A point with none is written new, with no match request at all. On the NSW courses, the 21 points you or the matcher already matched all came out top of their shortlists.
2. **The match: Claude Haiku 5.5.** It sees the new point, its course and state, and each shortlisted point in full (card and both questions), with the courses it is used in. It answers reuse, adapt or new, how sure it is, and for adapt, the changes needed.
3. **The match check: Claude Opus 5.5**, for every reuse Haiku names, however sure it is, because a reuse skips both the checker and you. Also for an adapt Haiku is not highly sure of. Opus gets the same request and is not told Haiku's answer. Its answer decides. An adapt Haiku is highly sure of, and a point it says is new, go straight on without Opus, because both are written and checked anyway.
4. **You**, only when Opus is not highly sure either. The review page shows it as a possible match.

### The three outcomes

- **Reuse**: the bank point fits as it is, and Opus has confirmed it. Nothing is written, checked or reviewed: the chapter lists the bank point's id, as `reuse:` in an outline does. A reuse still comes to you if it is about a sensitive topic or for an English course (those points are always reviewed), and is written new if the course already has that bank point. If the bank point fails the content check for this course (a word only another subject allows, such as landscape in Geography), it is adapted instead.
- **Adapt**: the bank point teaches the same idea at the right depth, but needs small changes for this syllabus: a term or notation, which formulas are given, a law or body that differs between states, or a local example. Claude Sonnet 5.5 gets the bank point part by part and the list of changes, and answers with only the parts it changes (`prompts/adapter.md`). Both questions are always worded afresh, because no two questions may share the same text (step 9). The adapted point is a new point in this course's bank, with its own id and its own progress, and goes through the content check, the checker, the fix, autoreview and recheck like any other. Its file has an `adapt` entry: the bank point it came from, the changes asked for, and the parts that changed.
- **New**: written from scratch, as before.

Each point's file keeps its `shortlist` (with the scores), Haiku's answer (`match`), Opus's (`confirm`) and what was decided (`matched` or `adapt`), with each step's cost.

### What it costs

The shortlist is free. A Haiku match is about 0.03 cents a point with batches, and an Opus match check about 1 to 2 cents. Every reuse costs one Opus match check, which is still far less than writing and checking a new point (about 4 cents). Before, every point in a course whose subject had a bank went to Opus with every point in that bank: Business Studies Year 12's 106 match requests cost US$0.77, and the four NSW wave 2 courses that matched spent US$2.37 on it. The ten other wave 2 courses were never matched at all.

The estimate counts a point still to be matched both ways: its low end as if it were reused (so with its Opus match check), its high end as if it were written new after the match check too. Plan for the high number.

### Courses from other states

- Name the state in `place`: `vic`, `qld`, `sa`, `wa`, `tas`, `act` or `nt` (or `nsw`, or `international`). A state's courses show on the subject sheet once its first course is published. Until then it says Courses coming, as now.
- Several states teach the Australian Curriculum (Version 9.0) for Years 7 to 10 instead of a curriculum of their own. One outline covers all of them: name them as a list, `place: [qld, sa, wa, tas, act, nt]`. The course is published once and listed under each state, and the writer and matcher are told every state named. The `ac-` outlines do this.
- Victoria and Queensland name their years by units, and South Australia and the Northern Territory by stages (Stage 1 and Stage 2). Give the outline a `level` line, such as `level: Units 1 and 2` or `level: Stage 1`, and keep `years` (`[11]` for Units 1 and 2 or Stage 1, `[12]` for Units 3 and 4 or Stage 2), which matching uses. The subject sheet lists the course under its level, as it lists NSW courses under Year 11 and Year 12, and Home names it "Economics, Units 1 and 2".
- Publish the courses you want reused first. Matching only sees published points, so two courses in the same `run-many` can't reuse each other's points.
- Haiku's matching has not been measured against Opus yet. For the first run of another state's courses, look over a few reuses and adapts before publishing: each point's file says which bank point it came from.

## 8. Review the flagged points

### Clear the safe ones first (optional)

`autoreview` clears some flagged points for you by using the checker's fix, the same as pressing **Use the fix**. It makes no API calls and needs no key, so it can run in any window. It only reads the checker's saved answers.

It clears a point only when all of these hold:

- The checker was highly sure.
- Every problem the checker named is of kind **wording** or **other**. Wording covers confusing words, a question whose wording gives the answer away, filler about the course, and "forces" or "always" where the card says "can" or "may". Other covers a term that belongs to another point, a remember line that splits ideas more neatly than the card or contradicts it, a clue that gives the answer away, and a why that contradicts the card.
- No problem's explanation uses "incorrect", "wrong", "false", "inaccurate", "not true", "error" or "mistake", whatever kind it is labelled.
- The checker picked the writer's answer to both questions, and said no other option could also be right.
- There is no sensitive topic.
- There is a fix, it passes the content check, and it keeps the same right answer to both questions.

Everything else stays for you: a possible factual error, a problem with the level, anything the checker was not highly sure of, a sensitive topic, a point with no fix, a possible match in the bank, and a point that could not be written.

After you merge this pull request, on your own computer:

```powershell
git checkout main
git pull
py content/pipeline.py autoreview --dry-run
```

With no outline it looks at every course in `content/work/` (trials are left out). To look at some courses only, name their outlines, or a folder of them:

```powershell
py content/pipeline.py autoreview content/outlines/nsw-bus-11.yaml --dry-run
```

The dry run changes nothing. For each course it prints how many points it would clear, which ones, how many it would keep as spot checks, and how many are left for you, with the reasons. It also replays the rules on the points you have already reviewed, next to what you chose, so you can see whether they agree with you. When the numbers look right, run it again without `--dry-run`:

```powershell
py content/pipeline.py autoreview
```

- **Spot checks**: 1 in 10 automatic decisions (the 1st, 11th, 21st and so on in each course) is not cleared. It stays in the review list labelled **Spot check**, with a note saying autoreview would have used the fix. Decide it as you would any other. If you reject one, every summary after that (`autoreview`, `status` and the end of a run) shows a warning. The rate is `AUTO_SPOT_EVERY` at the top of `content/pipeline.py`: 10 is 1 in 10, and 20 would be 1 in 20.
- **The record**: each point it clears gets an `auto` entry in its file in `content/work/<course>/points/`, with when, the problems and their kinds, how sure the checker was, and "used the fix", and a line in its log. The first draft stays in the file. `content/work/<course>/autoreview.json` counts the decisions and keeps your answer to each spot check.
- **Undo**: `py content/pipeline.py autoreview content/outlines/nsw-bus-11.yaml --undo` sends every point it cleared in that course back to the review list. Add `--point bus-business` for one point. Add `--dry-run` to see what would go back first. A point sent back is never cleared automatically again. If the course was already published, run `publish` again: a chapter with a point waiting for you shows as Coming soon until you clear it.
- Running it again never decides a point twice. Run it after each `run`, before you open the review page.
- Commit the work folders afterwards, as in step 9, so the decisions are kept.

### Recheck the fixes (optional)

Autoreview keeps a point for you when the fix changes a right answer or the checker named a possible factual error. Often the fix is fine, but you can't tell that from simple rewording without reading it closely. `recheck` sends each of those fixes to the Opus checker again, as a fresh check. The checker gets the fix as if it were a new point: never the first draft or the problems found in it. It costs about 1 cent a fix with batches.

It clears a point with the fix only when the fresh check:

- picks the fix's right answer to both questions,
- says no other option could also be right,
- finds no problems,
- names no sensitive topic,
- and is highly sure.

Anything else stays for you, with the fresh check's reasons on the review page under **Fresh check of the fix**.

It never sends a point with a sensitive topic, a point you sent back with `--undo`, a fix that fails the content check, a point with no fix, or a spot check. It also skips points autoreview can clear for free, so run autoreview first. A point is rechecked once only.

In the key window, after autoreview:

```powershell
py content/pipeline.py recheck --dry-run
```

The dry run lists the fixes it would send, why the others stay with you, the estimate, and what the course has spent so far. It sends nothing. Then:

```powershell
py content/pipeline.py recheck --max-dollars 5
```

- `--max-dollars` works as in `run`: the most the course may cost in total, counting earlier runs. With several courses, they share it as in `run-many`. It refuses to send a batch that could pass it.
- The fixes go in one batch, which usually takes under an hour. `--no-wait` sends or collects once, then stops. Ctrl+C is safe, and running the same command again carries on.
- At the end it prints, for each course, how many fixes it rechecked, how many it cleared, the spot checks, how many it kept for you, and why.
- **Spot checks**: 1 in 10 of the points recheck would clear (the 1st, 11th and so on in each course) stays in the review list as a **Spot check**, as with autoreview. These are counted apart from autoreview's. Rejecting one puts the same warning in every summary.
- Each point it clears has `cleared_by: "recheck"`, an `auto` entry and a `recheck` entry with the fresh check's answer in its file. `autoreview --undo` sends these back to you too, and they are never cleared automatically again.
- With no outline it looks at every course in `content/work/`, apart from trials. Name outlines, or a folder of them, to recheck some courses only.

### Reject what the fresh check found (optional)

When the fresh check finds a problem in a fix, you would usually reject the point anyway. `autoreject` does that for you, the same as pressing **Reject and rewrite**, and the next `run` writes the point again. It makes no API calls and needs no key, so it can run in any window. The rewrite is paid for by that `run`, like any other: the writing, the check, and a fix if it is flagged.

It rejects a point only when recheck kept it for one reason: the fresh check found a problem. If the fresh check was also not highly sure, picked another answer, said another option could be right or named a sensitive topic, the point stays for you.

These always stay for you:

- A sensitive topic: one named by the checker, the Haiku screen or the fresh check, or a word from `SENSITIVE` at the top of `content/pipeline.py` in the title, brief, draft or fix. A word used in another sense, such as an economic depression, stays too.
- A possible match.
- A spot check.
- A point you sent back with `--undo`.
- A fix that fails the content check.
- A point rewritten twice already (`AUTOREJECT_MOST` at the top of `content/pipeline.py`). Your rejections on the review page count, including ones from before autoreject existed. Writing a point again because it failed the content check does not count. Changing the point's title or brief starts the count again.

The writer gets the fix, because that is the version the fresh check read, and the fresh check's problems as the note. The first draft is kept in the point's file.

After recheck:

```powershell
py content/pipeline.py autoreject --dry-run
```

The dry run changes nothing. For each course it prints which points it would reject, and how many stay for you, with the reasons. When the numbers look right, run it again without `--dry-run`:

```powershell
py content/pipeline.py autoreject
```

Then run each course it rejected points in again (step 7), in the key window, or have Claude Code write them instead (step 11). After that, use autoreview, recheck and autoreject again, as for a new point.

- **The record**: each point it rejects gets `cleared_by: "autoreject"`, a `rewrites` count, a line in its log and an `autoreject` entry in its file, with when, the problems and a copy of the point as it was. `cleared_by` changes once the rewrite is decided. The `autoreject` entry stays.
- **The summary**: `autoreject`, `status` and the end of a run print how many points it has rejected, how many are waiting to be rewritten, and how many are left for you after two rewrites.
- **Undo**: `py content/pipeline.py autoreject content/outlines/nsw-bus-11.yaml --undo` sends every point it rejected in that course back to the review list, as it was, with the fresh check. Add `--point bus-business` for one point. Add `--dry-run` to see what would go back first. A point sent back is never rejected or cleared automatically again, unless you reject it yourself. If the rewrite was already written, it is kept in the point's file (`replaced`). A rewrite that has been cleared, or that you rejected, stands and does not go back. Undo waits while a run's batch is open, so run the course first.
- Autoreject has no spot checks of its own. It clears nothing, and every rewrite goes through the checker again.
- Running it again never decides a point twice.
- Commit the work folders afterwards, as in step 9, so the decisions are kept.
- With no outline it looks at every course in `content/work/`, apart from trials. Name outlines, or a folder of them, to look at some courses only.

### Rebalance the options (optional)

In a good question, a student can't pick the right option by its look. Many courses written so far have the right option as the longest of the four far more often than chance: `node check_content.mjs` prints a warning for each one (see below). The writer and the checker are told about this now, so new courses should not need it. `rebalance` fixes a course that is already written.

For each cleared point, it finds the questions whose right option is clearly the longest: longer than every wrong option, and at least 5 characters longer than their average. For each one, Claude Sonnet 5.5 rewrites only the three wrong options, so they match the right one in length and detail. It is asked to keep each wrong option's mistake, so the explanation still fits, and to keep it clearly wrong. The question, the right option, the card, the explanation and the clue never change: the pipeline copies them from the old version.

Then each rewritten point goes to the course's checker, Claude Opus 5.5 at high effort, as if it were a new point. The checker is never told the old options or that anything was rewritten. Opus is the only checker measured on this content: Haiku sent every point on in the one trial, and Sonnet has never been tried as a checker. With batches, a rewrite costs well under 1 cent and its check about 1 cent.

The new options are used only when:

- there are three of them, all different from each other and from the right option,
- the right option is no longer clearly the longest,
- the point passes the content check with them,
- and the check picks the right option in both questions, says no other option could also be right, finds no problems, names no sensitive topic and is highly sure.

Otherwise the point keeps its old options, and its file says why. A rewrite the check turned down is kept in the file too (`tried`), with the check. A point is rebalanced once only. A point still waiting for you is left out: decide it on the review page first. So is a point about a sensitive topic, which you approved as written.

In the key window:

```powershell
py content/pipeline.py rebalance --dry-run
```

The dry run lists the questions it would rewrite, the estimate for the rewrites and for their checks, and what each course has spent so far. It sends nothing. Its last line gives the numbers to pass for the highest estimate. Then:

```powershell
py content/pipeline.py rebalance --max-new-dollars 3
```

- `--max-new-dollars` is the most this rebalance may spend, not counting earlier runs. With several courses, they share it by how much each could cost.
- `--max-dollars` also works, as in `recheck`: the most the courses may cost in total, counting what earlier runs spent. On the 11 courses written so far, US$14.87 is spent already, so `--max-new-dollars 3` is the same as `--max-dollars 17.87`. Pass one or the other, not both.
- Before sending anything, it refuses if the rewrites and all their checks could cost more than the limit, so no rewrite is paid for without its check. It also refuses any batch that could pass the limit.
- The rewrites go in one batch, then the checks in another. Each usually takes under an hour. `--no-wait` sends or collects once, then stops. Ctrl+C is safe, and running the same command again carries on, with any check still to send.
- At the end it prints, for each course, how many questions it rebalanced, how many points kept their old options, and why.
- Each point it changes has a `rebalance` entry in its file, with the old options. Only the version students get (`final`) changes.
- With no outline it looks at every course in `content/work/`, apart from trials. Name outlines, or a folder of them, to rebalance some courses only.
- Then publish each course it changed again (step 9), and look over a few of the new options in the app.

The check is strict, so some good rewrites will be kept out. A point the check turns down keeps the options it has now.

#### The warning in the content check

For each course, `node check_content.mjs` prints how often the right option is the longest, against chance (a quarter of the questions), and how often it is clearly the longest. When the count is well above chance (2 standard deviations, which luck alone gives about 1 course in 40, in a course of 20 or more questions), it prints a warning under WARNINGS with the `rebalance` command to run. A warning does not fail the check.

### The review page

```powershell
py content/pipeline.py review
```

This opens http://localhost:8765 in your browser. Only this computer can open it. It lists only the points waiting for you:

- **Flagged**: the checker found a problem. On the left is the point as students would see it, with the right option marked. On the right are the checker's reasons and how sure it was. If it suggested a fix, **The fix** shows it with the changed words in blue.
- **Possible match**: the bank already has a point that may teach the same idea, and neither Haiku nor Opus was highly sure, or it is a reuse about a sensitive topic or for an English course. It shows the bank point, which courses use it, what the model said and the changes it suggested. **Reuse** shares that point, and each student's progress on it, with the courses that already use it. **Adapt it** has a new point adapted from it on the next run, with those changes. **Write a new point** has one written for this course from scratch.
- **Not written**: Claude declined to write it, or it failed three times.
- **Student feedback**: students flagged it in the app with Could we improve this? (step 15). On the right are each student's reason, the part, their note, the course and the day (the note and the rest come from `content/local/feedback.json`, on your computer only).

The buttons:
- **Approve as written** and **Use the fix** clear the point.
- **Edit** lets you change any part. Saving runs the content check first, and says what to fix if it fails.
- **Reject and rewrite** sends it back to be written again on the next run, with your note.

Keys: J and K move between points, A approves, F uses the fix, E edits, R goes to the note. Points that weren't flagged are cleared already and don't show here, and nor do the points autoreview or recheck cleared, apart from their spot checks, or the points autoreject sent for a rewrite. Points about mental health, drugs, sexual health, Aboriginal and Torres Strait Islander histories and cultures, or facts about a set text always come here.

After rejecting points, run step 7 again to rewrite them. Press Ctrl+C in the window to stop the review page.

## 9. Publish, check and send it as a pull request

```powershell
py content/pipeline.py publish content/outlines/nsw-bus-11.yaml
py build.py
node check_content.mjs
py content/test_pipeline.py
cd tests
node week-db.mjs
node challenges-db.mjs
cd ..
```

`py build.py` writes `v2.html` on your computer, for trying the course in a browser and for the tests. It is not kept in git: GitHub builds it again for the live site when the pull request is merged.

`node check_content.mjs` fails if two questions anywhere in the banks (or in NSW Economics) share the same text, ignoring capitals, spaces and the mark at the end. The pipeline runs the same check on each point as it is written or adapted, so a copy is written again before it reaches you.

`publish` never publishes a trial (step 10). It writes the cleared points into `src/bank/bus.js`, the course into `src/courses/nsw-bus-11.js`, and the course's lines into `supabase/week.sql` and `supabase/challenges.sql`. A chapter goes in only when every point in it is cleared. Until then it shows on Home as Coming soon. Then commit everything on a new branch:

```powershell
git checkout -b content/nsw-bus-11
git add content/outlines/nsw-bus-11.yaml content/work/nsw-bus-11 src/bank src/courses supabase/week.sql supabase/challenges.sql
git commit -m "Add Business Studies, Year 11: Nature of business"
git push -u origin content/nsw-bus-11
```

Open the pull request on GitHub, but do not merge it yet. Every test must pass first, every time. GitHub runs them on the pull request by itself: the **Tests** check at the bottom of the pull request builds `v2.html`, runs the content check, the pipeline's tests and the whole browser suite, and turns green when everything passes (about 20 minutes). If it fails, **Details** shows which test and why. To run the suite yourself, open a Claude Code session on the web on the branch (it has Chromium) and ask it to run:

```
cd tests && npm install && npm test
```

Merge only when the Tests check is green. A new course changes the subject sheet, so tests that list a place's courses (such as `places.mjs` and `first-open.mjs`) may need the new course added. Ask a Claude Code session to add it to them, never to loosen or remove a check, and to push the change to the same branch. The Tests check runs again on each push.

Merging puts the course on the live site: GitHub builds `v2.html` from `main` and publishes it a few minutes later (the **Site** workflow under the **Actions** tab).

After it is merged, paste `supabase/week.sql` and then `supabase/challenges.sql` into the Supabase SQL Editor and run each, so the weekly table counts the new points.

## 10. Compare the settings with a trial

To see whether other settings keep the quality, run the same outline again under another name. In the key window:

```powershell
py content/pipeline.py run content/outlines/nsw-bus-11.yaml --as nsw-bus-11-cheaper --settings cheaper --now --max-dollars 4
```

- The trial has its own folder, `content/work/nsw-bus-11-cheaper/`, with the same point ids. It never publishes, and its points never show in the review list, so nothing in it reaches students.
- A trial on `screened` has Opus check every point, including the ones Haiku passed. That is the only way to see what Haiku would have let through. At the end it says how many points Haiku passed and how many of those Opus flagged, and what the trial would have cost without the extra Opus checks.
- For the Business chapter, a trial on `cheaper` costs about US$0.80 to US$1.10 with `--now`, or half that with batches.

Then open the review page (step 8) and choose **Compare**. It shows the numbers for both runs, then each point twice, side by side, as students would see it. With **Hide which side is which until I pick** on, the sides are mixed up, and each point's run, checkers and cost show only after you pick **Left is better**, **About the same** or **Right is better**. Tap your pick again to clear it. Your picks are saved in the trial's folder, and the totals are at the top.

Twenty points is a small sample, and two runs on the same settings also differ. Look for anything clearly worse. On a `screened` trial, if Opus flags more than one or two of the points Haiku passed, keep Opus checking every point.

You can commit the trial's folder with the course, so the comparison is kept, or delete it.

## 11. Claude Code instead of the API

With a Claude plan such as Max, a Claude Code session can do some steps instead of the API. They use your plan, not the API key, and send nothing to the API. Start Claude Code in a window without the key (step 5): with the key set, Claude Code bills its own work to it.

Each step has two commands. `export` writes a task file for each point into `content/work/_claude-code/<step>/`. The session answers each task with a JSON file next to it. `import` reads the answers, checks them and puts each point back into the usual flow, then empties the folder. Nothing in `_claude-code` needs committing.

### Which steps use what

| Step | Runs on |
| --- | --- |
| Shortlist, autoreview, autoreject, publish | Your computer: no API, no Claude Code |
| Match, match check, adapt, first writing, the Haiku screen, fix | The API (`run`, in the key window) |
| Rewrite: a point you, autoreject or the Claude Code reviewer rejected, or one that failed the content check | Claude Code (`cc-write`). `run` writes any rewrite still waiting with the API, so run `cc-write` first |
| Check of a point the API wrote | The API (`run`) |
| Check of a point Claude Code wrote | Claude Code (`cc-check`), a separate subagent for each point. `run` never sends these to the API |
| Recheck, rebalance | The API |
| Review | You on the review page, and Claude Code (`cc-review`) for spot checks, possible matches and flagged points with a clear fix |

A round with rewrites: autoreject (or your own rejections), then the rewrite prompt, then the check prompt, then `run` in the key window for the fixes of any points the check flagged, then `autoreview`, then the review prompt, then the review page for what is left, then publish (step 9).

### Rewrites: `cc-write`

- `py content/pipeline.py cc-write export` writes a task for each point waiting for a rewrite. The task holds the request the API writer would get, word for word: the course, the chapter's points, the brief, the version that was rejected, your note, and, after a content check failure, the problems. Each course folder also has `_writer.md`, the writer's rules and examples (`prompts/writer.md` with its graphs section, `prompts/figures.md`, and the course's kind). A graph is answered as JSON text in `fig` or `optFigs` (step 13).
- `py content/pipeline.py cc-write import` checks each answer is in the point's shape, then runs the content check. A version that fails is written once more (export again), as the API writer's is. Each version goes in the point's file under `claude_code`, the point is marked `written_by: "claude-code"`, and it waits for the Claude Code check (`status` says "waiting for the Claude Code check").
- An answer not in the right shape stays in the folder, with what is wrong. An answer for a point that changed since the export (you rejected it again, or `run` wrote it) is dropped.
- A course with a run's batch still open is left until the run collects it.

### Checks: `cc-check`

- `py content/pipeline.py cc-check export` writes a task for each point Claude Code wrote. Each task holds only what the API checker gets: `prompts/checker.md`, then the course, the chapter and the point, with the options in a random order (each with its graph, when the options are graphs), every graph as data, and the writer's explanations last. Never the rejected version, your note, the content check's problems, or that the point was rewritten or who wrote it.
- The session gives each task to a new subagent that sees only that file. It never checks a point itself, so the check never sees the writer's reasoning.
- `py content/pipeline.py cc-check import` records each answer as the Opus checker's is recorded: `check` in the point's file, with `checked_by: "claude-code"`. A point that passes is cleared. A flagged point waits for a fix, which the API writes on your next `run`. A sensitive topic, or a point the check is not sure of, comes to you. Autoreview, recheck and autoreject treat these points like any other.
- A check whose picks are not the point's options, copied exactly, stays in the folder, and the session asks a fresh subagent again.
- The summaries (`status`, the end of a run, `autoreview`) say how many versions Claude Code wrote and how many points it checked. "Sent to the Opus checker" counts only the API's checks.

### The review list: `cc-review`

The Claude Code reviewer decides some of the points waiting for you, by the rules in `content/prompts/reviewer.md`, which follow this README.

- It may decide: spot checks, possible matches, and flagged points with a fix that passes the content check.
- It never sees, so they stay yours: a sensitive topic (named by any checker, or a word from `SENSITIVE` in the title, brief, draft, fix or bank point), every point of an English course, a point that could not be written, a flagged point with no fix or with a fix that fails the content check, a point you sent back with `--undo` (autoreview's, recheck's, autoreject's or this one's), and a point it already left for you, until that point changes.
- Its answers: fix, approve or reject (with a note for the writer) for a flagged point or spot check; reuse, adapt (with the changes) or new for a possible match; or leave.
- Import applies only answers it is highly sure of, through the same code as the review page's buttons, so each one does what your button would. Anything else stays in the review list, and the review page says what it would have done and why.
- **The record**: each decision has `cleared_by: "claude-code"` and a `claude_code` entry in the point's file, with the decision, how sure it was, its reason and a copy of the point as it was, and a line in the point's log. A rejection counts as a rewrite, as yours does. A spot check it decides is saved in `autoreview.json` as Claude Code's answer, and if it rejects one, every summary shows a warning, as it does for yours.
- `py content/pipeline.py cc-review import --dry-run` shows what it would decide, and changes nothing.
- **Undo**: `py content/pipeline.py cc-review --undo` sends every point it decided back to the review list, as it was. Add `--dry-run` to see what would go back first. For one point, name its outline and add `--point bus-business`. A point it rejected, or sent to be adapted or written new, goes back only until it is written again: after that the new version stands, and comes to the review list in the usual way. A point sent back is never decided automatically again. If the course was published, run `publish` again.

### The prompts to paste

Open Claude Code in the Stratos folder, in a window without the API key, and paste one prompt. Start a new session for each prompt, so the check and the review never share a session with the writing. Then commit the work folders, as in step 9.

**Rewrite** the points waiting for a rewrite:

```text
Do the Claude Code rewrite step of the Stratos content pipeline (content/README.md, step 11).

1. Run: py content/pipeline.py cc-write export
2. It lists task files under content/work/_claude-code/write/. In each course folder, read _writer.md first: it is the writer's rules and examples. Then, for each task file in that folder, write the point it asks for, following _writer.md exactly, and save it as JSON only to the answer file the task names. Don't open the points' own files in content/work.
3. Run: py content/pipeline.py cc-write import
4. If import lists answers with a problem, fix each one and import again. If it says points failed the content check, run export again, write those once more, and import again.
5. Stop when export says "Nothing to rewrite with Claude Code." Don't check the points yourself, don't change any other file, and don't commit. Tell me how many points you wrote.
```

**Check** what Claude Code wrote, in a new session:

```text
Do the Claude Code check step of the Stratos content pipeline (content/README.md, step 11).

1. Run: py content/pipeline.py cc-check export
2. For each task file it lists, start a new general-purpose subagent with the Agent tool, on the Opus model. Never use a fork, and never check a point yourself. Give each subagent this prompt and nothing else, with the two paths from the list filled in:
   Read <task file> and do exactly what it says. Read no other file and run no command. Write your answer, JSON only, to <answer file>.
   Don't tell a subagent anything about the point, who wrote it, or that it was rewritten. Run up to 5 at a time.
3. Don't read or change the answer files yourself. Run: py content/pipeline.py cc-check import
4. If import lists an answer with a problem, delete that answer file, give the task to a fresh subagent as in step 2, and import again.
5. Tell me what import said: how many were cleared, how many wait for a fix, and how many came to me. Don't commit.
```

**Review** the review list, in a new session:

```text
Do the Claude Code review step of the Stratos content pipeline (content/README.md, step 11).

1. Run: py content/pipeline.py autoreview
2. Run: py content/pipeline.py cc-review export
3. Read content/work/_claude-code/review/_reviewer.md: these are your rules. Then read each task file it lists, decide it as the rules say, and save your answer as JSON only to the answer file the task names. Leave anything you are not highly sure of.
4. Run: py content/pipeline.py cc-review import --dry-run, and check it says what you meant. Then run: py content/pipeline.py cc-review import
5. If import lists answers with a problem, fix each one and import again.
6. Tell me, in a short list, what you decided for each point and why, and what you left for me. Don't commit.
```

If you disagree with what the reviewer did, undo it:

```powershell
py content/pipeline.py cc-review --undo --dry-run
py content/pipeline.py cc-review --undo
```

## 12. Maths written as real maths

A maths point writes its maths in LaTeX between `\(` and `\)`, inside the sentence: `The axis of symmetry is \(x = -\frac{b}{2a}\).` The app draws it with MathLive, the way the Maths Lab does, and reads it aloud to screen readers. Dollar signs are never used to mark maths, because `$20` is money. `content/prompts/kinds/maths.md` tells the writer which commands to use, and the checker, the adapter, rebalance and the Claude Code reviewer are told to look for maths written as plain text.

The content check (`check_content.mjs`, with `content/latex.mjs`) fails a point when a piece of LaTeX does not parse, and fails a maths point that writes maths as plain text: a slash as a fraction, a caret or ² for a power, `log_`, `sqrt`, `<=` or `>=`, ≤ ≥ × ÷ − π and the like, an equals sign, or a hyphen used as a minus sign, outside `\( \)`. Numbers, money, percentages, coordinates such as (3, 4), degrees, `km/h`, `and/or` and words such as `x-axis` are fine as text. Every point is checked this way, in the full check and in the pipeline alike. In any course, a line may not write ordered pairs both in maths and as plain text, such as `(1, 2)` beside `\((1, 5)\)`, and a set in braces is never plain text: write the whole set as one piece, `\(\{(1, 2), (1, 5), (3, 4)\}\)`. A coordinate on its own in plain text, such as (3, 4), is still allowed. A matrix is `\begin{bmatrix} 1 & 2 \\ 3 & 4 \end{bmatrix}`, in square brackets as VCAA and NSW write them, with `&` between the entries of a row and `\\` and a space between rows; it is never written in a line of text such as [1 2; 3 4].

`content/convert_maths.py` converts them. It changes only the point files in `content/work/`, never `src/`:

```powershell
py content/convert_maths.py
```

reports how many maths points need converting, how many it can convert safely on its own, and how many a person needs to read, with the reasons. It changes nothing. Then, when you decide to:

```powershell
py content/convert_maths.py --write --dry-run
py content/convert_maths.py --write
```

makes the safe swaps (each run of maths is read back as plain text and must match the original). `--write ID ID` does only those points, and `--show ID` shows one point before and after. Points converted by hand go in a JSON file, `{id: point}`, and in with `--apply FILE`, after passing the content check. `--undo ID` puts a point back. Each converted point keeps its version before under `latex` in its file. Afterwards the script lists the courses that use the points it changed: publish each one (step 9), then build and test.

The first chapter converted by hand is Mathematics Advanced, Year 11, Families of graphs (`nsw-mat-adv-11-1-2`). Every maths point written before this rule is converted now, so `py content/convert_maths.py` reports 0 to convert. The script stays for any maths point found in plain text later.

## Summaries

Every point has a summary: one or two sentences, 30 words at most, shown above its card as a lead line. It names what the card covers in plain words ("How to find the domain and range of a function from its graph, and how the vertical line test shows whether a relation is a function") and adds nothing the card does not teach. It starts with the content, never "In this page", "This page will" or "Learn about".

- The writer answers it as `summary`, and `cc-write` answers must have it too: import refuses an answer without the field. The adapter writes one by the part name `summary` when the bank point has none, and changes it when the card changes.
- The content check (`check_content.mjs`) holds it to its rules: length, sentences, the full stop, the opening, the banned words and the maths rules. A point just written or adapted fails without one. An older point without one is only counted, in a warning, until every course has its summaries.
- The checker reads it under the title and can name it as a problem's part. The review page shows it and its edit form has a box for it.
- Older points get theirs by hand in Claude Code sessions, one course at a time, as the pilot (Mathematics Advanced, Year 11) did: write each from the point's card into `final` in its file, with `summary_added` and a log line, check them with `node check_content.mjs --json`, have a fresh subagent read a sample against their cards, then publish the course.

## 13. Graphs and charts

A point can show graphs, stored as data with the point and drawn by the app as SVG, in its own colours, light and dark. There are no pictures of graphs. The format is at the top of `src/06-figure.js`, and `content/prompts/figures.md` tells the writer and the adapter when a graph helps and how to write one.

- Where: under a card line (`cardFigs`, by the line's number from 1), under a question (`fig`), or as a question's four options (`optFigs`, for "Which graph shows ...?"). With graphs as options, each option's text is its description for screen readers, and students see only the graphs.
- What: a graph has axes (with numbers at a step, or none, as economics draws them; an axis can run from high to low, as an IR spectrum does; the x-axis can have its name under its numbers, and words such as month initials in place of its numbers), an optional grid, and items: functions from an expression (read by the Maths Lab's reader, never run as code), curves through points, circles, points (open or closed), dashed guides to the axes (P* and Q*), shaded regions, arrows, asymptotes and short labels, which may hold maths. Every graph has a description (`alt`) for screen readers. Curves are told apart by labels and line style, never by colour.
- The writer answers each graph as JSON text in the field `fig` (on each card line and question) and `optFigs`, or `""` for none. The API allows only 16 fields with a choice of types in a request, which a typed graph would pass, so the shape is text and the content check holds it to the format. A graph that is not JSON is sent back to the writer like any other content check problem.
- The content check (`check_content.mjs`, so the pipeline's too) fails a graph that does not match the format, a point said to be on a function or curve that is not on it (within rounding), an intercept or turning point that is not where it is said to be, coordinates in a label that do not match the dot, a graph with no description, anything outside the axes, numbers that would run into each other and labels that would not fit at the size the app draws. Two questions with the same words and different graphs are different questions.
- The checker gets each graph as data, with each option's graph under it in the shuffled order, and checks it against the card, the question and the right answer. The reviewer and the Claude Code steps see the same. Adapt can change a graph by naming it (`card1 fig`, `a.fig`, `a.optFigs`). Rebalance never changes a question whose options are graphs: their text is not shown, so their lengths give nothing away.
- The review page draws each graph as the app does, and its edit form has the graphs as JSON, checked before saving.
- `content/graphs-to-add.md` lists the points that would clearly be better with a graph, by bank and by course, with the graph each needs, for planning the sessions that add them.
- No word sits on a curve: the content check also fails a label or an axis number that a curve passes through, worked out at the size the app draws. When the curve crosses an axis at a tick, use a larger step, `nums: false` with the numbers as labels at the dots, or move the axis. Every graph in the banks passes.
- Charts and slope fields: a figure can also be a chart (`"kind": "chart"`: a bar chart, histogram, box plot, dot plot or stem-and-leaf plot), drawn from its data like a graph, and a graph can have a slope field (`"type": "slope"`). The content check works out again what the data gives: a box plot's five-number summary (quartiles as the medians of each half, leaving out the median for an odd count), a histogram's class widths and total, a mean, median, mode or range. It holds the chart's `stats`, and any "the median is 16" or "\(Q_{1} = 12\)" in the card line or question beside it, to the data. A fn that `solves` a slope field must follow it. The writer writes charts as it writes graphs (`prompts/figures.md`).
- The pilot: Mathematics Advanced, Year 11, Families of graphs (`nsw-mat-adv-11-1-2`), with a graph on every point and a "Which graph shows ...?" practice question on quadratics; and the Edexcel course's Price determination chapter (Unit 1, chapter 4, in `src/econ-points.js`), with supply and demand, a demand shift, consumer and producer surplus, and a tax, and a "Which diagram shades the consumer surplus?" check question. The maths graphs were added by hand to the point files in `work/nsw-mat-adv-11/points/` (each keeps its version before under `figures`), then published.

## 14. Pictures: diagrams and images

The API writer can write graphs and charts as data, but it cannot draw a diagram or find a photo. So pictures come from a Claude Code session on your plan, with no API calls, and a separate check of each one.

- **Diagrams** (a cell, a circuit, the water cycle, a labelled triangle, a food web) are drawn for Stratos as SVG files in `pictures/diagrams/`. The app puts each one into the page, so it takes the app's colours in light, dark and Sky: it may use only `currentColor` and the app's colour names (`var(--ink-2)`, `var(--accent-soft)` and the others), never a colour of its own. Its labels are real text, at least 11 px on a 360 px phone.
- **Images** (a photo, an artwork, a historical source, a map) come from Wikimedia Commons with an open licence: public domain, CC0, CC BY or CC BY-SA only. Never a textbook, exam or other copyrighted figure. Each is resized and compressed (at most 1200 px on its longer side, under 200 KB) and saved in `pictures/images/`. The page loads it only when it comes near the screen, and shows its credit under it: the creator, the licence (a link to it), what was changed, and a link to its Commons page.
- **`pictures/licences.json`** is the one record of every picture: its title, size, creator and licence, and for an image its source page, changes and why the licence applies. A diagram drawn for Stratos is CC BY 4.0, credited to Stratos, and shows "Stratos, CC BY 4.0" under it. `build.py` puts it into the page, and `build.py --site` copies the whole `pictures/` folder next to `v2.html`.
- **The content check** fails a missing file, a missing record or credit, a licence not on the list, an SVG with anything a diagram may not hold (a script, a link, an event handler, anything from outside the file, a colour of its own, text too small to read or off its edge), a file over its limit (30 KB for a diagram, 200 KB for an image), a missing description, a picture file with no record and a record no point shows.
- A picture goes wherever a graph can: under a card line, under a question, or as the four options. Images used as options have their credits under the options.

### How a point gets a picture

1. **The ask.** The writer answers `pictures`: a list of the pictures it would add, each with where it goes (`card 1` to `card 4`, `a`, `b`, `a options` or `b options`), the kind (`diagram`, `image` or `chart`), what it shows with every label, and why it helps. These become the point's wants. To ask for one on a point already written, run (with the course's outline, and `--kind graph` for a graph written as data, as for the points in `content/graphs-to-add.md`):

       py content/pipeline.py want-picture content/outlines/ac-geo-10.yaml --point geo-water-use-murray-darling --at "card 1" --kind image --brief "A map of the Murray-Darling Basin ..."

   Only a cleared point gets a picture, so the picture is checked against text that will not change. A point's wants wait until it is cleared. Run it again for a place whose want was turned down twice to put your new ask in its place, with another kind if you like. Add `--replace` to ask for a new picture where one is already: the old one stays until the new one passes the check, comes back if the new one is turned down, and `publish` takes its file out once no point shows it.
2. **`cc-picture`.** `export` writes a task for each cleared point with wants, and `_pictures.md` (the rules in `prompts/pictures.md` and the graph and chart rules). The session draws each diagram, finds each image or writes each graph or chart as data (every curve with a formula as a fn with its real expression, which the reader reads with \sin, \cos, \tan, their inverses, e, \ln and \log, in radians), saves the files and answers with each figure and its record. `import` puts the pictures into a copy of the point, adds the records, and runs the content check. A failing answer stays in the folder with what is wrong. A passing one waits for the check, and the published point does not change yet.
3. **`cc-picture-check`.** `export` writes a task per point with `prompts/picture-checker.md`, the point with its right answers, and each new picture: its data, its file, a drawing of it as the app shows it in light and dark (`content/render.mjs`, which needs the test packages, draws graphs and charts too, with their maths drawn by MathLive and an option's graph at an option's size), and its record. Each task goes to a fresh Opus subagent, which also opens the image's Commons page to check the licence. It answers whether the picture matches the text, agrees with the right answers, gives an answer away, has correct and readable labels, and has an allowed licence, with its problems and how sure it is. `import` keeps a picture only when the check says keep, is highly sure and finds nothing wrong. Any other picture comes out, with its files and record, and its want comes back with the check's problems, for one more try. After two turned down (`PICTURE_TRIES`), the want waits for you: `cc-picture export` lists it, and the point's log says why.
4. **Publish** each course whose points changed, as step 9 says. The wants never go into the bank.

### The prompts to paste

To draw and find pictures:

```
Follow content/README.md step 14.
1. Run: py content/pipeline.py cc-picture export
2. Read content/work/_claude-code/picture/_pictures.md: these are your rules. For each task file it lists, make each picture it asks for, save the files, and write the answer as JSON only to the answer file the task names. Skip a want you cannot do well, and say why.
3. Run: py content/pipeline.py cc-picture import. If it lists an answer with a problem, fix it and import again.
4. Run: py content/pipeline.py cc-picture-check export. For each task file it lists, start a new general-purpose subagent with the Agent tool, on the Opus model, never a fork, and never check a picture yourself. Tell it to read that task file, open every file it names, and write its answer to the answer file it names.
5. Run: py content/pipeline.py cc-picture-check import. If a picture was turned down, run step 1 again for its want, with the check's problems in mind.
6. Publish each course whose points changed (step 9). Tell me in a short list what was kept, what was turned down and why, and what waits for me. Don't commit.
```

### The pilot

Five pictures went through these steps, each checked by a fresh Opus subagent. Four were kept and published: a box plot with an outlier under the five-number summary example (`mat-five-number-summary-boxplots`, Victorian General Mathematics Units 1 and 2); a plant cell and an animal cell (`bio-plant-animal-cells-compared-2`, Biology Units 1 and 2); a series circuit (`phys-series-circuits`, Physics Units 1 and 2); and The Blood Vote, a 1916 anti-conscription leaflet (`his-conscription-referendums`, History Year 9). The map of the Murray-Darling Basin (`geo-water-use-murray-darling`, Geography Year 10) was turned down twice as a photo: the Murray-Darling Basin Authority's map for its small print and its credit, then Martyman's 2004 catchment map because its labels are 6 to 8 px on a phone. At your ask it became a diagram drawn for Stratos (the coast, the state borders, the ACT, the basin and the two rivers), turned down once (the ACT showed as a hole, the Darling ran past Bourke) and then kept. The cell diagram was redrawn with `--replace` so each part has a believable size; the old one stayed on the point through three turned-down tries, and publish took its file out once the new one was kept.

## 15. Student feedback: Could we improve this?

In the app, every Learn card and every answered question has a small "Could we improve this?" link. A student picks a reason (The answer is wrong, The question is unclear, There's a typo, or Something else), can add a note, and sends it. It goes to Supabase (`supabase/feedback.sql`) with only the point's id, which part, the reason, the note, the course and the app's version. Students can never read it back. No key or secret is needed for any of the steps below.

1. **Download it.** In the Supabase dashboard, open **SQL Editor** and run `select * from moderation.feedback_by_point;`. It has one row per point, newest first, with how many students picked each reason, and `items`, every piece of feedback on the point. Press **Export** above the results, then **Download CSV**, and save the file, say as `feedback.csv` in your Downloads folder. (**Table Editor** shows the same view under the `moderation` schema, with its own CSV export.)
2. **See what it would do.** In PowerShell, in the repository folder:

       py content/pipeline.py feedback import $HOME\Downloads\feedback.csv --dry-run

3. **Import it.** The same without `--dry-run`:

       py content/pipeline.py feedback import $HOME\Downloads\feedback.csv

   - A point the content pipeline made and you cleared goes back to your review list, as it is now, with the feedback beside it. Students keep seeing that version, and its chapter stays in the app, until you decide and publish again.
   - Feedback on a point already waiting for you is added to it.
   - A point being written or checked now keeps the feedback, which shows if the point comes to the review list.
   - A point written by hand (NSW Economics, the Economics bank in `src/econ-points.js`, and Maths) is listed with its feedback, to change in `src/` yourself.
   - Each piece of feedback has its own number, so importing the same file again, or a newer file with the old rows still in it, adds only what is new. Feedback you have already decided is never brought back.
   - Students' notes never go into `content/work`, which is committed to this public repository. A point's file keeps only each piece's number and reason. The note, the part, the day, the course and the app's version go into `content/local/feedback.json`, on your computer only: `.gitignore` keeps the whole `content/local` folder out of git, and a test fails if a note reaches any other file. Delete the CSV from Downloads once it is imported. On another computer, the review page shows the reasons only.
4. **Review.** Run `py content/pipeline.py review` (step 8). The point shows as **Student feedback**. **Approve as written** keeps it as it is. **Edit** changes it. **Reject and rewrite** has it written again on the next run, with your note (say what the problem is in your own words, never a student's note word for word, because your note is committed). Each decision moves the feedback into the point's history.
5. **Publish** each course you changed, as in step 9. A point you approved as written changes nothing in the app.

Feedback is kept in Supabase for 12 months, then deleted.

## Writing an outline

Copy `content/outlines/nsw-bus-11.yaml` and change it. Each line:

| Line | What it is |
| --- | --- |
| `id` | The course's id: lower-case words joined by dashes, such as `nsw-bus-11`. Progress is saved by it. |
| `subject` | The subject's name, such as `Business Studies`. |
| `bank` | The shared bank its new points go in: 2 to 4 letters, such as `bus`. Courses in the same subject share a bank. |
| `name`, `about` | The course's row on the subject sheet, and the line under it. |
| `short` | A short name for Search ("Search Business Studies"). |
| `years` | The years it is for, from 7 to 12, such as `[11]` or `[7, 8]`. Matching uses them, so keep them for a course named by units too. |
| `level` | Optional. The heading the course is listed under, for a state that names its years another way, such as `Units 1 and 2`. Short, in sentence case. Without it, the course is listed under its year. |
| `place` | `nsw`, `vic`, `qld`, `sa`, `wa`, `tas`, `act` or `nt`, or `international`. Or a list of two or more states that teach the same curriculum, such as `[qld, sa, wa, tas, act, nt]` for the Australian Curriculum: the course shows under each of them. |
| `kind` | `standard`; `english` (techniques, text types, modules, context and themes of set texts, essay structure, and never more than 10 words quoted); `maths` (cards and multiple choice until the keypad comes to the course, with every piece of maths in LaTeX, step 12); or `theory` (for practical subjects such as Visual Arts, Music, Drama and practical PDHPE: theory and history only). |
| `syllabus` | Which syllabus and part, in a few words, so Claude pitches it right. |
| `note` | The line under the course name on Home and the subject sheet. |
| `chips` | Optional. Words to try on the Search page. |
| `also_match` | Optional. Matching looks in every bank now. A bank named here counts as the same subject, so its points score higher, such as `[e]` for the Economics bank. |
| `units` | Each unit has a `title` and `chapters`. Each chapter has a `title` and `points`. |
| points | Each point has a `title` and a `brief`: what it teaches, in a sentence or two of your own words. `codes` can list syllabus outcome codes. `reuse: e-ped` uses a bank point exactly as it is, with no brief. |

Rules:
- Write the briefs in your own words. Never paste syllabus text, a textbook or a past paper. The structure and the outcome codes are fine.
- A title or brief with a colon and a space in it needs quote marks around it: `brief: "Two kinds: goods and services."`
- The pipeline adds an `id:` line under each chapter and point the first time it runs. Never change an id once the course is published: progress is saved by it.
- Changing a point's title or brief later starts that point again from the beginning on the next run.
- Keep a chapter to about 3 to 7 points, so a Learn session stays short.
- Write each brief so it says what the point teaches in plain words. The shortlist matches on the words in the title and brief, so a brief that names the idea finds a point already written.

## Files

| File | What it holds |
| --- | --- |
| `pipeline.py` | The pipeline: the commands, the requests, saving, the review page's server, and publishing. The settings at the top set the model and how hard it thinks at each step, the prices, and the limits for `--now` and batches. |
| `prompts/` | What Claude is told: `writer.md` (with three points from the Economics bank as examples, and the rules from your review of the first course), `figures.md` (when a graph or chart helps and how to write one, step 13, and when to ask for a picture, step 14, which the writer and the adapter get), `pictures.md` and `picture-checker.md` (drawing, finding and checking pictures, step 14), `checker.md` (which looks for the same things), `matcher.md` (reuse, adapt or new), `adapter.md` (only the changes an adapted point needs), `rebalance.md` (rewriting wrong options to match the right one), `reviewer.md` (the Claude Code reviewer's rules, step 11), and the extra rules for each kind in `kinds/`. |
| `review/index.html` | The review page, and its Compare tab. |
| `outlines/` | One outline per course. `outlines/later/` holds outlines that are not ready to run: `run-many content/outlines` reads only the files directly in `outlines/`, so it skips them, and the README there says why each one waits. |
| `work/` | What each run saved: `state.json` (the batches and the money spent), `autoreview.json` (how many decisions autoreview and recheck have made, and your spot check answers) and a file per point (each version, the checker's answer, the fresh check of the fix, autoreview's, recheck's or autoreject's decision and yours, the old options rebalance replaced, and what Claude Code wrote, checked and decided). Commit it with the content. `work/_claude-code/` holds the Claude Code steps' tasks and answers until they are imported: never commit it. |
| `load.mjs`, `dump.mjs` | Read the content in `src/` the way the build does, for the pipeline, the content check and the tests. |
| `pictures.mjs` | Reads the picture files for the content check: each image's size from its file, each diagram's text, and the folder as a whole against `pictures/licences.json` (step 14). |
| `render.mjs` | Draws diagrams, charts and images as the app shows them, light and dark, at 360 px, for the picture checker (step 14). |
| `latex.mjs` | The rules for maths in LaTeX between `\(` and `\)` (step 12): parsing it, with MathLive's Node build in `lab/mathlive/mathlive-ssr.min.mjs`, finding maths written as plain text, and measuring an option as it looks. |
| `convert_maths.py` | Converts the maths points written before step 12 to LaTeX: a report, the safe swaps, points converted by hand, and undo. |
| `test_pipeline.py` | The pipeline's tests, with a stand-in for the API. No key needed. `tests/pipeline-old-run/` is a run saved by the pipeline from before settings, which the tests finish with this one. `tests/made/` and `tests/units/` are courses it publishes, which the browser tests open. |
