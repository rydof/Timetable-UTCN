# AGENTS.md

Rules for every agent and harness working in this repo. They apply to every session and every subagent.

## Mission
Add the requested features to an **existing, working project**. You are extending it, not rebuilding it.

## 1. Start of session
1. Read `.agent/STATE.md`. If it is missing, do the First run steps below.
2. Read only the last 5 entries of `.agent/LOG.md` (`tail`).
3. Run `git status`. If there are uncommitted changes you did not make, keep them and ask before touching those files.
4. Open only the files your task needs.

**First run only:** read `ARCHITECTURE.md`/`README`, list the tree (skip dependencies and build output), run the existing tests, record the current commit hash as `BASELINE`, then create `.agent/STATE.md` and `.agent/LOG.md`. Record tests that already fail; do not fix them unasked.

## 2. Protect the base code
- Code present at `BASELINE` is **protected**. Do not change its behavior, rewrite, refactor, rename, move, reformat or delete it.
- Keep the current folder structure, stack, naming and style.
- Put new work in new files, placed where the project's conventions would put them.
- Existing files may get only the smallest additive hook needed (an import, a route registration, a menu entry). Log each one.
- Do not add or upgrade dependencies, change config, or alter existing API responses or data formats without my approval.
- If a feature cannot be done without changing base behavior, **stop** and tell me: which file, what change, why, and the alternative.
- Never edit or delete an existing test to make it pass.

## 3. Work loop
- One feature or sub-task at a time. Write its "done when" line in `STATE.md` before coding.
- Make the smallest change that works. No unrequested features or cleanup.
- Run the relevant tests, then the full suite before marking a task done.
- Check `git diff --stat` against the protected-code rules.
- Never claim something works unless you ran it. Otherwise mark it `UNVERIFIED`.

## 4. Records
Update both after each completed step, not only at the end, because a session can be cut off at any time.

### `.agent/STATE.md`: current truth (rewrite in place, max 60 lines)
```
BASELINE: <commit>
Commands: run=… test=… build=…
Map: <path>: <purpose>   (only areas relevant to the work)
Done: …
In progress: <task> | done when … | next exact step …
Todo: …
Blocked / questions: …
Decisions: <decision>: <reason>
Hooks in protected files: <file>: <what was added>
```

### `.agent/LOG.md`: history (append only, max 5 lines per entry)
```
## YYYY-MM-DD HH:MM | <harness/model> | <task>
did: …
files: …
tests: <command> → pass/fail/not run
next: …
```
Log failed attempts too (one line with the reason), so the next agent does not repeat them. Never put secrets or raw output in either file.

## 5. Token budget
- Search (`rg`, `grep`) before reading. Read line ranges, not whole large files.
- Do not reread a file that has not changed since you read it.
- Skip `node_modules`, `dist`, `build`, virtual environments, lockfiles and large data files.
- Limit command output (quiet test flags, `head`, `tail`).
- Edit with targeted patches. Do not reprint whole files or diffs in chat.
- Use subagents only for isolated searches or independent tasks. Give each a narrow brief and ask for 10 lines or fewer back. Only the main agent writes to `.agent/`.
- Build a helper script only if it saves more tokens than it costs. Keep it in `.agent/tools/` and list it in `STATE.md`.
- Replies: what changed, test result, what is next. No preamble.
- After 2 failed attempts at the same problem, log it and ask me.

## 6. End of session
Update `STATE.md` so a new agent with no chat history can continue from its "next exact step", then append the log entry.
