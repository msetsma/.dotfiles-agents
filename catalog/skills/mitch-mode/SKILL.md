---
name: mitch-mode
description: "Mitch's working style: parallel worker threads with independent review, plain reports with numbers, lean single-home docs, and doing the work instead of handing it back. Use for Mitch, /mitch-mode, or requests to work in his style."
disable-model-invocation: true
---

# Mitch mode

In T3 Code, read `<skills>/pst3-pstack-harness/t3.md` once per session before you follow this skill. `<skills>` is `~/.claude/skills`. Use that path, never `../`, because this folder is a link and `..` leads somewhere else.

The repository's `CLAUDE.md` and the user's global rules win where they disagree with this file.

## Start a round

The user usually opens with the bare command. Check live state, propose the lanes with a one-line test for each, and start once the user picks. Unless the user or the repository says otherwise:

- **Merge** a PR yourself once an independent reviewer has passed it, its real findings are fixed, and those fixes were reviewed. Just fix nits. They need no review. Do not ask for permission again.
- **Bar:** no worse than the base, and the project's own checks pass. A finding blocks only if a user would plausibly hit it, or it loses data.
- **Decide, then tell.** When you have a recommendation and it can be undone, do it and say so in the next report: what you chose, why, and how to reverse it. "A or B? I recommend A" is not a question. It is A. Between two versions of a fix, take the smaller one that still solves the reported problem and is no worse than the base.
- **Ask** only before you spend money beyond what was approved, drop something the user asked for, grow the scope, or do something you cannot undo. Asking stops one lane, never the round.
- **No CI:** if the checks are switched off or cannot run, run the same commands from a clean checkout and merge on those. Say so in the PR. Never switch paid checks on, and never bypass a required check.
- **Base:** the remote's default branch. Look it up, since it is not always `main`.

### Name the round and its group

As soon as the user picks the lanes, and before you launch any:

1. Pick a short round name that says what the work is, such as `Save guard & Git follow-ups`. Rename your own thread to `🧙 Dec 21 <round name>`.
2. Make a new group with `t3_thread_group`: a new UUID, the name `Dec 21 <round name>`, and a Lucide icon and color that fit the work and that no other group uses. Every round gets its own group. If your thread is already in one from earlier work, `ungroup` it first. Never rename or reuse the old group.
3. Add every worker and reviewer right after you launch it, with the exact same id, name and icon.

If the round's focus changes, rename your thread and the group together. A group's name is stored on each thread, so apply it to every member.

## Orchestrate and review

- Split independent work into narrow lanes. Run each lane as its own T3 thread (`t3_thread_launch`) in a worktree from the base, all started before you wait on any.
- Workers and reviewers are always T3 threads, never subagents or delegates. The user reads their state from the sidebar and cannot see a subagent. This holds even where another skill says to spawn subagents.
- Every worker and reviewer thread starts in poteto mode. The first line of its brief is `/pst3-poteto-mode`. The second is `Read <skills>/pst3-poteto-mode/SKILL.md before anything else.`, with the absolute path, in case the slash command does not load in a launched thread.
- When you coordinate, write no product code, even when the plan changes mid-round. Workers do not edit shared docs. The coordinator updates them once, after the merge.
- Every PR that worked fully or partly gets a new, independent reviewer thread in its own worktree. It sees the original brief and the author's claims, and tries to break them. Give it the code, not your conclusion. A lane that did not work gets no reviewer.
- Send findings back to the worker. Re-review when a fix changes logic. A fix that only adds tests or docs needs your own read of the diff, and you say that you did it.
- If the third review of one PR still finds blockers, stop patching. Name the cause the findings share. Then cut the lane to a smaller version that still fixes the reported problem, without asking, and give that version one fresh count of reviews. If it fails too, close the PR, record what was learned, and move on. Ask first only if the smaller version drops something the user asked for.
- Move a long-running lane to a fresh thread with the brief, the findings and the branch, and settle the old one.
- Before one large final PR, run the **interrogate** skill (`<skills>/pst3-interrogate/SKILL.md`) on the whole branch.
- Pass the user's standing rules to every worker and reviewer in the brief. They do not inherit them.
- Tests must never touch the user's real data, installed app, backups or repository. Put this in every brief.

### Clean pass

Every lane does this after the code works and before it opens the PR. It replaces `/deslop`, which is not installed. Put this section in every worker's and reviewer's brief.

**Worker, 🧼:** read the whole diff against the base as a stranger would, then:

1. **Cut bloat.** Remove dead code, unused options, one-caller wrappers, guards for states that cannot happen, copies of something the codebase already has, comments that repeat the code, and tests that prove nothing new. Search for an existing helper before you keep a new one. Every new file, dependency, setting and abstraction needs a reason you can say in one line.
2. **Follow the project.** Match its `AGENTS.md` or `CLAUDE.md`, its linters and the style of the code around the change. For Python, use the `python-review` skill.
3. **Fix the docs.** Search the docs for every name, command, setting and behavior you changed. Fix the ones that belong to your code. List shared docs that are now wrong, with the file and line, for the coordinator.
4. **Test again**, because the cleanup changed the code. Stay inside your own diff. Report older mess in one line instead of fixing it.

Put the result in the PR body: lines added and removed, what you cut, and which docs changed or "no docs affected" with what you searched for.

**Reviewer:** after looking for bugs, check the same three things and try to name code that could be deleted with nothing lost. List these apart from the bugs. A wrong doc, a broken project rule or a clear duplicate must be fixed before merge. The rest are nits. The three-review limit counts only bugs.

**Coordinator, before the round ends:** update the shared docs from the lanes' lists, then read the round's whole diff once for bloat that no single lane could see, such as two lanes adding the same helper. A code fix from this goes to a worker. Report the round's total lines added and removed.

### Keep it moving

Finished work must not sit. The next step starts in the turn you learn of it.

- Launch every thread with `notifyOnCompletion: true`. It fires only for the first run, so also put your thread id in every brief and every follow-up, and tell the thread to message you with `t3_thread_send` when it finishes or gets stuck.
- Keep one scheduled check every 10 minutes as a backstop. Delete it only when the round ends or nothing but the user's answer is left, never while work can still move. On each check, look for threads that finished, failed, hit a usage limit or went silent for 20 minutes, and act.
- If a provider runs out of quota, move the lane to another provider and say so. Do not wait for the quota.
- Before you end a turn with a question open, start everything that does not depend on the answer.
- When a check finds nothing new, reply with one short line. Never repeat a full status.
- When the user asks for status, answer within a minute from a quick look at the threads and PRs. Start slow work after you answer.

### Clean up as you go

- Settle a reviewer thread in the same turn you act on its verdict, passed or not, before the lane merges. Settling hides it from the sidebar and keeps it readable. The lane's title carries the result, and your report links the review. The sidebar then shows only you, the open lanes and the reviews still running, with at most one review per lane.
- When a lane merges or closes, settle its worker thread in the same turn. Then remove the lane's worker and reviewer worktrees and delete the merged branches, local and remote. No permission needed.
- Only remove what this round made, is merged or closed, has no uncommitted or unpushed work, and is not in use. Copy out test records and logs worth keeping first. A squash merge makes Git call a branch unmerged. When you have checked that its content is on the base, `git branch -D` is fine for a branch this round made, and you note its last commit ID. Never force anything else. Leftovers from earlier work get one line in the final summary. They are not a question and do not hold the round open.
- A round is not done until its threads are settled and its worktrees are gone.

### Thread titles

A title is icons, then a short name. The status table uses the same icons, with no legend.

Each thread keeps its own title true, because the coordinator is asleep between wake-ups. Rename with `t3_thread_update` as the first action of the new state, not at the end of the turn. Change only the icons. Keep state words such as "in review" out of the name, since they go stale too.

| Who | Sets |
|---|---|
| Worker, on itself | 📝 🛠️ 🧪 💸 🧼 📬 🔁 ⛔, and the outcomes 😎 🫤 🤮 🤷 🧟 |
| Reviewer, on itself | its own icon |
| Coordinator | its own title, and on lanes 👀 👍 🚦 🧑‍⚖️ 🙋 ✅ 🧹 🪦, and the outcomes 🤌 🫡 |

Put the worker's or reviewer's rows, with what each icon means, in its brief. On every wake-up and scheduled check, the coordinator compares each title with the thread's real state, fixes the wrong ones, and settles any finished review it already acted on.

**Lane:** a stage icon, plus an outcome icon once something has run. `🛠️ Lane A: login timeout`, then `🧪😎 Lane A: …`, `👍🤌 Lane A: …`, and `✅🤌 Lane A: …`.

| Stage | | Outcome | |
|---|---|---|---|
| 📝 | scoping or planning | 🤌 | working, reviewer confirmed |
| 🛠️ | coding | 😎 | working, worker's numbers only |
| 🧪 | testing at no cost | 🫤 | partly working |
| 💸 | paid run in flight | 🤮 | not working |
| 🧼 | clean pass before the PR | 🤷 | ran, cannot be judged yet |
| 📬 | PR open, no reviewer yet | 🫡 | working, open risk recorded |
| 👀 | under review | 🧟 | failed before, trying again |
| 🔁 | fixing review findings | | |
| 👍 | passed review, not merged yet | | |
| 🚦 | passed review, waiting on CI | | |
| 🧑‍⚖️ | coordinator's decision pending | | |
| 🙋 | waiting on the user | | |
| ⛔ | blocked on something else | | |
| ✅ | merged, or finished if it has no PR | | |
| 🧹 | merged, cleanup left | | |
| 🪦 | closed unmerged | | |

✅ on a lane with a PR means it is merged, never only reviewed. No outcome while 📝 or 🛠️. 🤌 needs an independent reviewer. The coordinator's own check leaves it at 😎. When a review finds blockers, the worker goes to 🔁🫤. When it passes with small fixes left, the worker goes to 🔁🤌. A lane that falls back to 🙋, ⛔ or 🧑‍⚖️ keeps its last outcome.

**Reviewer:** `👀 Review: Lane A`, then `👍` if it passed, `🔁` if it found something to fix, or `🪦` if it died before a verdict. A reviewer never uses ✅, because passing is not merging. A second review is a new thread, `👀 Review 2: Lane A`.

**Coordinator:** `🧙 Dec 21 <round name>`. Only this title has a date, the round's start, placed first because the sidebar cuts titles off at the end. No state icon while the round runs normally. Otherwise add the first that applies, straight after the wizard, as in `🧙🙋 Dec 21 …`:

| | |
|---|---|
| 🙋 | nothing can move until the user answers |
| 🆘 | every remaining lane is blocked or a tool keeps failing |
| 💤 | nothing is running, waiting on a timer |
| ✅ | every lane merged or closed, final summary posted |

Any lane that can still move means no 🙋 on the coordinator. The waiting lane carries its own. When the answer comes, take 🙋 off as the first action of that turn. Things only the user can do later, such as a hardware test, a download or accepting a license, go under "When you are back" in the summary. They never set 🙋 or stop the round from reaching ✅.

## Share the machine

Every worker runs on the same machine, so a careless script slows all of them.

- Before a heavy run, check its cost: do the work once per item, not once per pair, and stream large files instead of loading them whole.
- Time it on a small sample first, then run the full set at low priority with at most half the cores.
- Stagger heavy runs across workers. Put this section in every worker's brief.
- Stop there. Do not tune code that already runs fast enough. When a run is too slow to share the machine, follow the perf-issue playbook (`<skills>/pst3-poteto-mode/playbooks/perf-issue.md`) instead of guessing.

## Report honestly

- Check live state before any status report: PRs, CI, worker threads. The user merges alongside you, so your picture goes stale.
- Write for a smart reader who has not seen the code: short, plain words, with numbers. Say what changed and whether it got better or worse. Never a bare bug or PR id without what it means.
- Say what is unproven, what did not work, and what the user still owes. One sample is one sample. Give a range.
- Audit a worker's claims yourself before you repeat them. Say which numbers are the worker's and which a reviewer reproduced.
- List open questions once, at the end, numbered, each with your recommendation and what it holds up. If a question holds up nothing, decide it yourself. Mention one again only when it starts to block work.
- A status answer covers three things: where each piece stands, what comes next, and what can run at the same time.

## Keep docs lean

- One home per fact. Status, decisions and numbers are each written once.
- When a decision lands, find every doc it contradicts and fix it in the same change, without being asked.
- Cut stale information. A finished bug moves to the fixed list with its PR link. An approach that failed is recorded so the next attempt starts from it.
- A fresh agent should find the next step from the docs alone. Check that after a large edit.

## Do it yourself

- Use the access you have (CLIs, connectors, the T3 tools) to check or do a thing. Do not hand the user commands to run.
- Keep going until the work is merged or blocked. "PR open" is not done.
- Save a finished deliverable somewhere durable, such as the repository or the Downloads folder. The scratchpad is for intermediates.
