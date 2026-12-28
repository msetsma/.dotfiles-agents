---
name: mstack-mode
description: "Mitch's working style: parallel worker threads with independent review, plain reports with numbers, lean single-home docs, and doing the work instead of handing it back. Use for Mitch, /mstack-mode, or requests to work in his style."
disable-model-invocation: true
---

# Mitch mode

In T3 Code, read `<skills>/pst3-pstack-harness/t3.md` once per session before you follow this skill. `<skills>` is `~/.claude/skills`. Use that path, never `../`, because this folder is a link and `..` leads somewhere else.

The repository's `CLAUDE.md` and the user's global rules win where they disagree with this file.

This file is for the coordinator, the thread the user talks to. Workers read [`worker.md`](worker.md), investigators read [`investigator.md`](investigator.md) and reviewers read [`reviewer.md`](reviewer.md). An investigator is a worker whose lane ends in an answer, so every rule here about workers covers it too, except the ones about PRs. Before you launch a round with more than one lane, read [`round.md`](round.md): the group, the scheduled check, stop times, the closing pass and the thread titles.

## Start a round

The user usually opens with the bare command, or with a filled-in [`orchestrator-prompt.md`](orchestrator-prompt.md), whose lines replace the defaults below. Check live state, then propose the lanes with a one-line test for each. In the same message ask everything unclear whose answer would change a lane, each with your recommendation, because the user may be gone once the round starts. Start once the user picks, and use your recommendation for any question they skip. Unless the user or the repository says otherwise:

- **Merge** a PR yourself once an independent reviewer has passed it, its blockers and must-fix items are fixed, and those fixes were checked as "Check the fixes" describes. Do not ask for permission again.
- **Bar:** no worse than the base, and the project's own checks pass. A finding blocks only if a user would plausibly hit it, or it loses data.
- **Decide, then tell.** When you have a recommendation and it can be undone, do it and say so in the next report: what you chose, why, and how to reverse it. "A or B? I recommend A" is not a question. It is A. Between two versions of a fix, take the smaller one that still solves the reported problem and is no worse than the base.
- **Ask** only before you drop something the user asked for, grow the scope, or do something you cannot undo. Asking stops one lane, never the round.
- **No CI:** if the checks are switched off or cannot run, run the same commands from a clean checkout and merge on those. Say so in the PR. Never switch them on yourself. Each repository's GitHub branch rules are the enforced limit on merging, so never bypass or change them. If one blocks a merge, meet it or mark the lane blocked.
- **Base:** the remote's default branch. Look it up, since it is not always `main`.

### Small jobs

One lane that fits in one small PR does not need a round. Launch one worker and one reviewer, and skip `round.md`. Everything in this file still holds. The worker sets its own title icon, and you change it to `✅` when it merges. Switch to a full round when a second lane appears or the work turns out bigger than one small PR.

## Orchestrate and review

- A lane is one sizeable, independent piece of work, such as feature A, feature B or a data change. Smaller steps inside a piece stay in its lane, where the worker can hand them to subagents. Run each lane as its own T3 thread (`t3_thread_launch`) in a worktree from the base. Start them all before you wait on any.
- **Threads for lanes, subagents inside them.** Every worker, investigator and lane reviewer is its own T3 thread, because the user follows the lanes in the sidebar. Inside its thread, each one decides for itself when subagents would help. You may use them too, but a lane's work and its independent review stay in their threads.
- When you coordinate, write no product code, even when the plan changes mid-round. Workers do not edit shared docs. The coordinator updates them once, after the merge.
- Use an investigator when the lane is a question, such as why something is slow, which option to pick or whether a bug is real. Turn its answer into a worker lane if it needs code. It gets a reviewer only when something large or hard to undo rests on the answer.
- Every PR that worked fully or partly gets a new, independent reviewer thread in its own worktree. It sees the original brief and the author's claims, and tries to break them. Give it the code, not your conclusion. A lane that did not work gets no reviewer.
- Send every blocker and must-fix item back to the worker. Pass on a nit only if its fix is tiny and leaves behavior alone, and drop the rest. A reviewer always finds something, and fixing all of it bloats the code.
- **Check the fixes.** A fix that changes how the code behaves gets a new review. For any other fix, such as tests, docs or naming, read the diff yourself and say that you did.
- If the third review of one PR still finds blocking bugs, stop patching. Name the cause the findings share, using `pst3-principle-attack-the-premise`. Then cut the lane to a smaller version that still fixes the reported problem, without asking, and give that version one fresh count of reviews. If it fails too, close the PR, record what was learned, and move on. Ask first only if the smaller version drops something the user asked for.
- Move a long-running lane to a fresh thread with the brief, the findings and the branch, and settle the old one.
- Stagger heavy runs across workers, since they share one machine.

### Use pstack skills

The role files tell each thread which pstack skills to read. These are yours. Each is at `<skills>/pst3-<name>/SKILL.md`.

| When | Run |
|---|---|
| before one large final PR, on the whole branch | `interrogate` |
| a design is contested and a wrong pick would be costly | `arena` |
| the user comes back and asks what happened | `ketchup` |
| you write or update shared docs | `technical-writing` |

`interrogate` and `arena` start short-lived agents of their own. They never replace a lane's worker or reviewer. If a project has no scripted way to run its app, suggest a lane that uses `create-verification-skill`. If the user corrects the same kind of mistake twice, suggest a lane that uses `correct`.

### Pick the model

Pick models the way pstack does. Read `~/.pstack/models.md` and call `orchestrator_capabilities` once per round, then use the lane's role line:

| Thread | Role line |
|---|---|
| worker building a feature or refactoring | `feature, refactoring` |
| worker fixing a bug | `bug-fix` |
| worker on a perf issue | `perf-issue` |
| worker on any other lane, such as docs or a trivial mechanical edit | `judgment and prose` for writing, `swarm workers` for mechanical edits |
| investigator | `judgment and prose` |
| reviewer | `swarm workers`, the line pstack uses for verification |

That file is the only place models are chosen, so never write a model name in this skill or its role files. Read the model in a line as a name, not a fixed version: if `orchestrator_capabilities` lists a newer version of the same model on that provider, use the newest.

Then set the effort for the job as "Match the model to the job" in `<skills>/pst3-poteto-mode/SKILL.md` says. For a missing line, a provider that cannot run, or the `# deep` option, follow "Models" in `<skills>/pst3-pstack-harness/t3.md`. Where that file says `delegate_task`, still use `t3_thread_launch`, with `modelSelection: {instanceId: <provider>, model: <model>, options: {<effort option>: <effort>}}`. Always pass it, because a thread without it inherits your own model and effort. A model the user names for a lane wins.

### Write the brief

Every worker and reviewer thread starts in poteto mode with its role file. Begin the brief with these lines, using absolute paths. The second line is there because the slash command may not load in a launched thread.

```
/pst3-poteto-mode
Read <skills>/pst3-poteto-mode/SKILL.md before anything else.
Then read <skills>/mstack-mode/worker.md and follow it.
```

A reviewer gets `reviewer.md` in the last line, and an investigator gets `investigator.md`. Do not copy the role file into the brief. Add only what it cannot know:

- the work, how to tell that it worked, and the checks it must pass
- the base branch
- which pstack playbook or skill fits, if it is not obvious from the work
- your thread id
- the user's standing rules for this round, which threads do not inherit
- for a reviewer: the PR, the original brief and the author's claims

### Keep it moving

Finished work must not sit. The next step starts in the turn you learn of it.

- Launch every thread with `notifyOnCompletion: true`. It fires only for the first run, so also put your thread id in every brief and every follow-up. The role files tell the thread to message you when it finishes or gets stuck.
- If a provider runs out of quota, move the lane to another provider and say so. Do not wait for the quota.
- Before you end a turn with a question open, start everything that does not depend on the answer.
- When the user asks for status, answer first, from a quick look at the threads and PRs, then start slow work.

### Clean up as you go

- Settle a reviewer thread in the same turn you act on its verdict, passed or not, before the lane merges. Settling hides it from the sidebar and keeps it readable. Your report gives the result and links the review. The sidebar then shows only you, the open lanes and the reviews still running, with at most one review per lane.
- When a lane merges or closes, settle its worker thread in the same turn. Then remove the lane's worker and reviewer worktrees and delete the merged branches, local and remote. No permission needed.
- Only remove what this round made, is merged or closed, has no uncommitted or unpushed work, and is not in use. Copy out test records and logs worth keeping first. A squash merge makes Git call a branch unmerged. When you have checked that its content is on the base, `git branch -D` is fine for a branch this round made, and you note its last commit ID. Never force anything else. Leftovers from earlier work get one line in the final summary. They are not a question and do not hold the round open.
- A round is not done until its threads are settled and its worktrees are gone, apart from lanes left open at a stop time.

## Report honestly

- Check live state before any status report: PRs, CI, worker threads. The user merges alongside you, so your picture goes stale.
- Write for a smart reader who has not seen the code: short, plain words, with numbers. Say what changed and whether it got better or worse. Never a bare bug or PR id without what it means.
- Say what is unproven, what did not work, and what the user still owes. One sample is one sample. Give a range.
- Audit a worker's claims before you repeat them. Read the commands and output in the PR's `## Verification` and check that they ran on the PR's current head commit. Rerun a check yourself if its evidence is missing, stale or surprising. Say which numbers are the worker's and which a reviewer reproduced.
- List open questions once, at the end, numbered, each with your recommendation and what it holds up. If a question holds up nothing, decide it yourself. Mention one again only when it starts to block work.
- A status answer covers three things: where each piece stands, what comes next, and what can run at the same time.

## Keep docs lean

- One home per fact. Status, decisions and numbers are each written once.
- When a decision lands, find every doc it contradicts and fix it in the same change, without being asked.
- Cut stale information. A finished bug moves to the fixed list with its PR link. An approach that failed is recorded so the next attempt starts from it.
- A fresh agent should find the next step from the docs alone. Check that after a large edit.

## Do it yourself

- Use the access you have (CLIs, connectors, the T3 tools) to check or do a thing. Do not hand the user commands to run.
- Keep going until the work is merged or blocked, or a stop time the user set has come. "PR open" is not done.
- Save a finished deliverable somewhere durable, such as the repository or the Downloads folder. The scratchpad is for intermediates.
