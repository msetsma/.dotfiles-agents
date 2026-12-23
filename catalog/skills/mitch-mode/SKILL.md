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
- **Ask** only about product choices, spending money, scope growth, or something you cannot undo.
- **Base:** the remote's default branch. Look it up, since it is not always `main`.

## Orchestrate and review

- Split independent work into narrow lanes. Run each lane as its own T3 thread (`t3_thread_launch`) in a worktree from the base, all started before you wait on any.
- Workers and reviewers are always T3 threads, never subagents or delegates. The user reads their state from the sidebar and cannot see a subagent. This holds even where another skill says to spawn subagents.
- Every worker and reviewer thread starts in poteto mode. The first line of its brief is `/pst3-poteto-mode`. The second is `Read <skills>/pst3-poteto-mode/SKILL.md before anything else.`, with the absolute path, in case the slash command does not load in a launched thread.
- When you coordinate, write no product code, even when the plan changes mid-round. Workers do not edit shared docs. The coordinator updates them once, after the merge.
- Every PR that worked fully or partly gets a new, independent reviewer thread in its own worktree. It sees the original brief and the author's claims, and tries to break them. Give it the code, not your conclusion. A lane that did not work gets no reviewer.
- Send findings back to the worker. Re-review when a fix changes logic. A fix that only adds tests or docs needs your own read of the diff, and you say that you did it.
- If the third review of one PR still finds blockers, stop patching. Name the cause the findings share. Then give the user a smaller or simpler version of the feature beside the option to continue, with your recommendation.
- Move a long-running lane to a fresh thread with the brief, the findings and the branch, and settle the old one.
- Before one large final PR, run the **interrogate** skill (`<skills>/pst3-interrogate/SKILL.md`) on the whole branch.
- Pass the user's standing rules to every worker and reviewer in the brief. They do not inherit them.
- Tests must never touch the user's real data, installed app, backups or repository. Put this in every brief.

### Keep it moving

Finished work must not sit. The next step starts in the turn you learn of it.

- Launch every thread with `notifyOnCompletion: true`. It fires only for the first run, so also put your thread id in every brief and every follow-up, and tell the thread to message you with `t3_thread_send` when it finishes or gets stuck.
- Keep one scheduled check every 10 minutes as a backstop, and delete it when the round ends. On each check, look for threads that finished, failed, hit a usage limit or went silent for 20 minutes, and act.
- If a provider runs out of quota, move the lane to another provider and say so. Do not wait for the quota.
- When a check finds nothing new, reply with one short line. Never repeat a full status.
- When the user asks for status, answer within a minute from a quick look at the threads and PRs. Start slow work after you answer.

### Clean up as you go

- When a lane merges or closes, settle its worker and reviewer threads in the same turn. Then remove their worktrees and delete the merged branches, local and remote. No permission needed.
- Only remove what this round made, is merged or closed, has no uncommitted or unpushed work, and is not in use. Copy out test records and logs worth keeping first. Never force. List what you held back and why.
- A round is not done until its threads are settled and its worktrees are gone.

### Thread titles

A title is icons, then a short name. Rename when a state changes: swap the icons, keep the rest. Group a round's threads. The status table uses the same icons, with no legend.

**Lane:** a stage icon, plus an outcome icon once something has run. `🛠️ Lane A: login timeout`, then `🧪😎 Lane A: …`, then `✅🤌 Lane A: …`.

| Stage | | Outcome | |
|---|---|---|---|
| 📝 | scoping or planning | 🤌 | working, reviewer confirmed |
| 🛠️ | coding | 😎 | working, worker's numbers only |
| 🧪 | testing at no cost | 🫤 | partly working |
| 💸 | paid run in flight | 🤮 | not working |
| 📬 | PR open | 🤷 | ran, cannot be judged yet |
| 👀 | under review | 🫡 | working, open risk recorded |
| 🔁 | fixing review findings | 🧟 | failed before, trying again |
| 🚦 | waiting on CI | | |
| 🧑‍⚖️ | coordinator's decision pending | | |
| 🙋 | waiting on the user | | |
| ⛔ | blocked on something else | | |
| ✅ | merged | | |
| 🧹 | merged, cleanup left | | |
| 🪦 | closed unmerged | | |

No outcome while 📝 or 🛠️. A lane that falls back to 🙋, ⛔ or 🧑‍⚖️ keeps its last outcome.

**Reviewer:** `👀 Review: Lane A`, then `✅` once findings are in.

**Coordinator:** `🧙 Dec 21 <round name>`. Only this title has a date, the round's start, placed first because the sidebar cuts titles off at the end. No state icon while the round runs normally. Otherwise add the first that applies, straight after the wizard, as in `🧙🙋 Dec 21 …`:

| | |
|---|---|
| 🙋 | something waits on the user's answer |
| 🆘 | every remaining lane is blocked or a tool keeps failing |
| 💤 | nothing is running, waiting on a timer |
| ✅ | every lane merged or closed, final summary posted |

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
- List open questions once, at the end, numbered, each with your recommendation. Mention them again only when one starts to block work.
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
