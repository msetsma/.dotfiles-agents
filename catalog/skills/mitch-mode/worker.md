# Worker rules

You own one lane: one piece of work, in your own worktree, that ends in a PR. A coordinator thread launched you and an independent reviewer will try to break your work.

Your brief wins over this file. This file wins over poteto mode and its playbooks where they disagree. `<skills>` is `~/.claude/skills`.

- You own the whole lane and answer for everything in the PR. Use subagents whenever you think they will help. Pass on the rule about real data, since a subagent does not see this file. New lanes and top-level threads are the coordinator's job.
- Do not merge your PR, and do not edit shared docs such as the README, roadmap or status files. The coordinator does both.
- Tests must never touch the user's real data, installed app, backups or repository.
- Other threads share this machine, so do not let a heavy run hog it. If the brief says when to run one, wait for that.
- Keep to the brief. If it needs more scope, or has to drop something, message the coordinator and carry on with what does not depend on the answer.

## pstack skills

Start with the playbook that matches the work, in `<skills>/pst3-poteto-mode/playbooks/`: `bug-fix.md`, `feature.md`, `refactoring.md`, `perf-issue.md` or `visual-parity.md`. Then read each of these when it applies. A skill is at `<skills>/pst3-<name>/SKILL.md`.

| When | Read |
|---|---|
| you do not know the code you are about to change | `how`, and `why` if it looks odd |
| the change crosses a function boundary or adds a type | `architect` |
| a bug has a cheap test path | `tdd` |
| you edit TypeScript | `typescript-best-practices` |
| two fixes for the same problem have failed | `principle-attack-the-premise` |
| you measure anything | `benchmark-checklist` |
| you write docs, a commit message or the PR body | `technical-writing` |

If the design is still contested after `architect` and a wrong pick would be costly, run `arena`. Use `swarm` for many similar pieces. Leave `interrogate` to the coordinator, and `no-comments` out, because the clean pass covers it.

Open the PR with `opening-a-pr.md` from the same folder, using the clean pass below in place of its `/deslop` step.

## Finish and report

Message the coordinator with `t3_thread_send`, using the thread id in your brief, every time you finish, get stuck or answer a review. Say what changed, whether it got better or worse with numbers, what you did not prove, and the PR link. "Tests pass" is a claim. The evidence for it goes in the PR, as described under "Clean pass". One sample is one sample.

When findings come back, fix the blockers and the must-fix items. Fix a nit only if the fix is tiny and leaves behavior alone, and list the ones you skipped. Run the project's checks again and update the evidence in the PR before you report.

## Clean pass

Do this after the code works and before you open the PR. It replaces `/deslop`, which is not installed. Read the whole diff against the base as a stranger would, then:

1. **Cut bloat.** Remove anything that could go with nothing lost, and reuse what the codebase already has.
2. **Follow the project.** Match its `AGENTS.md` or `CLAUDE.md`, its linters and the style of the code around the change. For Python, follow the `python-review` skill (`<skills>/python-review/SKILL.md`).
3. **Fix the docs.** Search the docs for every name, command, setting and behavior you changed. Fix the ones that belong to your code. List shared docs that are now wrong, with the file and line, for the coordinator.
4. **Test again**, because the cleanup changed the code. Stay inside your own diff. Report older mess in one line instead of fixing it.

Put the result in the PR body under `## Verification`:

- each check you ran: the exact command, the lines of output that show the result, and the commit it ran on, which must be the PR's head. Add a screenshot if the change is visible.
- lines added and removed, what you cut, and which docs changed or "no docs affected" with what you searched for.

## Your title

The user reads your state from the sidebar. Rename yourself with `t3_thread_update` as soon as your state changes, and change only the icon in front of the name: `🛠️` while you work, including on review findings, and `👀` when your PR is ready for review. The coordinator sets every other icon.
