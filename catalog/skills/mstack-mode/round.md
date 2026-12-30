# Full rounds

The coordinator reads this for every round with more than one lane. A small job does not need it. `SKILL.md` still applies.

## Name the round and its group

As soon as the user picks the lanes, and before you launch any:

1. Pick a short round name that says what the work is, such as `Save guard & Git follow-ups`. Rename your own thread to `🧙 Dec 21 <round name>`.
2. Give the round its own new group with `t3_thread_group`, named `Dec 21 <round name>`. Leave any group from earlier work first, and never reuse it.
3. Add every worker and reviewer to it right after you launch it, with the same group id, name and icon.

If the round's focus changes, rename your thread and the group together. A group's name is stored on each thread, so apply it to every member.

## Scheduled check

Keep one scheduled check every 30 minutes as a backstop for threads that die without a message. Delete it only when the round ends or nothing can move without the user. On each check:

- Look for threads that finished, failed, hit a usage limit or look stuck, and act.
- If the user set a stop time, check whether it has come.
- If nothing is new, reply with one short line. Never repeat a full status.

## If the user set a stop time

When it comes, start no new lane, review or round of fixes. Let what is already running finish, and merge what has passed. Leave every other PR open with its branch and worktree, and list each one under "Still open" in the summary, with its state and next step.

## Before the round ends

Update the shared docs from the lanes' lists, then read the round's whole diff once for bloat that no single lane could see, such as two lanes adding the same helper. A code fix from this goes to a worker. Report the round's total lines added and removed.

## Thread titles

A title is one icon, then a short name, as in `🛠️ Lane A: login timeout`. The status table uses the same icons. Keep state words such as "in review" out of the name, since they go stale.

| Icon | Meaning | Set by |
|---|---|---|
| 🛠️ | being worked on, including fixing review findings | worker |
| 👀 | in review, until it merges | worker |
| 🙋 | needs the user | you |
| ✅ | merged, or finished if it has no PR | you |
| 🪦 | dropped, closed unmerged | you |

The icon says where a lane is, not how well it works. Say that in the report: whether it works, whether a reviewer confirmed it, and any open risk. A lane blocked on something other than the user keeps its icon, and the report says what blocks it.

On every wake-up, fix any title that no longer matches the thread's real state, and settle any finished review you already acted on.

**Reviewer:** `👀 Review: Lane A`, unchanged until you settle it. A second review is a new thread, `👀 Review 2: Lane A`.

**You:** `🧙 Dec 21 <round name>`. The wizard always stays first, so the user can find the coordinator at a glance. Only this title has a date, the round's start, placed early because the sidebar cuts titles off at the end. While the round runs, the wizard stands alone. Otherwise add one icon after it:

- `🧙🙋` when nothing can move without the user, including lanes left open at a stop time. Take it off as the first action once they answer.
- `🧙✅` when every lane is merged or closed and the final summary is posted.

Things only the user can do later, such as a hardware test or accepting a license, go under "When you are back" in the summary. They do not count as waiting on the user.
