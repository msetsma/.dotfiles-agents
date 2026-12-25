# Working Habits

## Commands

- In a new worktree, install dependencies and build what other steps need before you build or test.
- Stay in the project root. For another folder, use a subshell: `(cd ui && ...)`.
- Never pipe a check into `tail`, `head` or `grep`. The pipe hides its exit code. Write the output to a file and print the exit code.
- Run long commands in the background. Do not `sleep` or poll for them if you are told when they end.

## Fixes

- Before you commit a fix, search the code beside it for the same fault and fix that too.

## Writing

- Keep a design to one page: at most 400 words, in short sentences. State what happens and what was decided.
- Give a setting a short plain label and at most one line of help. Use no internal words.
