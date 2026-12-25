---
name: argus-diagnostics
description: "Find out why this Windows PC was slow, from the history the Argus task manager records: when CPU was heavy, which programs were running, and what the coding agents were doing then. Use when the user says the PC is or was slow, laggy, hot or loud, when a program such as Microsoft Defender is eating CPU, when asked what happened at a given time, or to check whether a fix lowered CPU use."
---

# argus-diagnostics

Answer three questions with evidence: when it happened, what was running, and
what the agents were doing. `<skill>` is this file's folder. All times are the
computer's local time, and CPU is percent of the whole machine.

Only read. Do not end processes, change settings, add exclusions or turn on AI
access: suggest those to the user.

## Steps

1. **Pick the range.** Use the time the user gave. With none, use the last 24
   hours.
2. **Ask Argus.** Use the `mcp__argus__*` tools if the session has them. If not,
   the script calls the same server and needs no setup:

   ```bash
   python "<skill>/scripts/argus_mcp.py" get_overview
   python "<skill>/scripts/argus_mcp.py" find_history_events '{"from":"2027-01-15T09:00","to":"2027-01-15T12:00","limit":50}'
   ```

   | Question | Tool |
   |---|---|
   | What is heavy right now | `get_overview`, then `list_processes` with `byName` |
   | When was the machine heavy | `find_history_events` |
   | Which programs were heavy in a range | `get_history_processes`, sorted by `cpu`, then `cpuPeak` |
   | What was running at one moment | `get_history_moment` |

   With no arguments the script lists every tool. If it says AI access is
   turned off, tell the user the switch is in Argus under **Settings > AI
   access**, and go on with step 3.
3. **Fall back to the history files** for what the tools cannot answer: when one
   program was heavy, how process counts changed, or anything while AI access is
   off.

   ```bash
   python "<skill>/scripts/argus_history.py" 2027-01-15T06:00 2027-01-15T18:00 --program MsMpEng.exe
   ```

   Run it once without `--program` to see how much of the machine was busy, then
   once with the suspect. `--above` sets the 5-minute average that counts as
   heavy. The script reads a temporary copy, never
   Argus's own files. The first run for each Argus version builds a reader with
   cargo, which takes 2 to 3 minutes, so give it a 10-minute timeout.
4. **See what the agents were doing** in each heavy stretch, next to a calm
   range of similar length. Pick a calm range in which the agents made some
   calls, or there is no rate to compare:

   ```bash
   python "<skill>/scripts/agent_activity.py" 2027-01-15T09:30 2027-01-15T10:30 --compare 2027-01-15T07:00 2027-01-15T08:00
   ```

   The script redacts secrets. Never quote a command straight from a transcript
   file.
5. **Report**, using the rules below.

## Report

Lead with the answer. Then give two lists:

- **Measured:** the stretch, its average, its peak with the exact time, the
  programs, the process counts, and the agents' calls per minute.
- **Likely, not proven:** the cause, and what would prove it.

Say what share of the whole machine the suspect used, and how much CPU was in no
saved process. A top program can still be a small part of the load.

A program and the agents being busy at the same time is a correlation. Argus
does not record why a program used CPU, or process command lines.

## Limits

- Argus saves about 20 processes for each 5-second reading, so a small program
  can be missing. That does not mean it was not running.
- After 7 days Argus keeps one reading a minute, so older peaks look lower. It
  deletes history after 30 days. Both can be changed in Argus.
- To see what Defender itself was scanning, ask the user to run this in an admin
  PowerShell during a heavy stretch, because Argus cannot tell:

  ```powershell
  New-MpPerformanceRecording -RecordTo C:\Windows\Temp\defender.etl -Seconds 60
  Get-MpPerformanceReport -Path C:\Windows\Temp\defender.etl -TopProcesses 10 -TopPaths 10 -TopFiles 10
  ```

  Little scan time in that report with high CPU in Argus points away from file
  scanning.
