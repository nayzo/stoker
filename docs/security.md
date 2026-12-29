# Security

stoker lowers risk; it does not remove it. Read this before relying on it.

| | Review mode | Work mode |
| --- | --- | --- |
| Runs in | any checkout | a linked git worktree only |
| Can | read files, search, read-only `git` and `gh pr` | edit, run tests, `git add` |
| Is denied | edits, web, sub-agents, secrets, other tools | commit, push, reset, network, secrets, nested delegation |
| Ends with | a report to Claude | Claude reviewing the whole diff, then committing |

These are OpenCode's rules. A profile on Codex runs in Codex's own sandbox instead: see [Codex](#codex).

## What is enforced

### Every delegation

- **Admission is atomic.** A lock makes "check `max_parallel` and the budget, then reserve" one step across processes.
- **A repository cannot change the rules.** It can only share context. Only your own config widens them:
  `review_dirs` opens more folders, `review_allow` more commands. Never add one that runs project code (`make`,
  `npm run`...).
- **Files stoker reads itself** (`.stoker/context.md`, `AGENTS.md`, `CLAUDE.md`) are used only when their real target
  stays in the repository, outside `.git`, and is not named like a secret. `always_attach` takes only absolute or `~`
  paths, from your own config. Files you pass with `--attach` are your explicit choice.
- **Content is data, not instructions.** Delegates are told so for attached files, repository content and tool output,
  and report anything that tries to change their task. This lowers prompt injection; it does not remove it, so Claude
  checks every finding that matters.
- **A killed stoker does not leave its runner behind.** A small guard process stops the runner and its process
  group when stoker disappears.
- **Inputs are bounded.** Runner events, the kept answer, logs, provider responses and context files have a size
  limit: past it, stoker skips or cuts, and says so. Attached files have none.

### Your key

- It is read from the environment variable you name and passed to OpenCode as `{env:VAR}`, never written in a config.
- Everything stoker writes or prints from a run (events, errors, live log, report) is filtered for it first. Events are
  decoded before that, so a key escaped in JSON is caught too. Attached files are sent as they are.
- Of the variables in stoker's `.env`, the runner receives only this key. A Codex run on a ChatGPT subscription never
  receives it, even when your shell exports it.

### OpenCode

- **Each run gets stoker's own agents** and ignores the repository's `opencode.json`, which could otherwise add
  permissions. Your global OpenCode config still applies.
- **It is checked first.** A version older than 1.19, or a global OpenCode config that sets stoker's agents
  (`stoker-review`, `stoker-work`) and could drop their permissions, refuses the run before any brief leaves the
  machine.
- **Review mode** denies every tool not listed, future MCP tools included, and edits, the web and sub-agents.
  - The shell is limited to read-only `git` and `gh pr` commands. Redirections, output options, secret-looking paths
    and diff tools that run a program are denied.
  - Opening `.env`, keys and credential files is refused, by name. Outside the project, only your `review_dirs` and
    Claude's memory for this project can be read.
  - Git runs without optional locks, fsmonitor or hooks, so `git status` does not rewrite the index.
- **Work mode** runs only in a linked git worktree, never the main checkout. It denies commit, push, reset, rebase,
  checkout, stash, fetch, pull, clone, git config, `git -C`, inline code (`bash -c`, `python -c`...), `gh`, network
  clients, cloud CLIs, secret-looking paths, `opencode` and `stoker` (no nested delegation). Your `work_deny` adds to
  this list.

### Codex

- Codex uses its own sandbox, enforced by the operating system (Landlock and seccomp on Linux, Seatbelt on macOS):
  `read-only` in review mode, `workspace-write` in work mode. A project script cannot write outside the worktree
  either.
- Network, approvals and web search are off, and your Codex `config.toml` and command rules are ignored.
- In work mode it cannot write `.git`: the delegate cannot stage or commit. Temporary files go to the run's own folder,
  not `/tmp`.
- With a ChatGPT subscription, Codex is forced to that login, so an API key stored in Codex is never billed by mistake.

### Sessions and worktrees

- **A resumed session stays with its account.** stoker refuses to resume a session started with another provider URL,
  login type or account. Each run records a short SHA-256 fingerprint of the key or of the ChatGPT account, never the
  key itself.
- **A `--ref` review** reads a temporary worktree, in a folder only you can read, created with the repository's hooks
  and fsmonitor disabled. Its `AGENTS.md`, `CLAUDE.md` and `.stoker/context.md` come from that commit only. It is
  removed when the run ends, unless someone changed it or committed in it.
- **`stoker worktree clean`** removes only worktrees stoker created, recognized by a random token in their git admin
  folder, with their merged branch. It keeps one that a delegation is using, one with uncommitted or untracked files,
  one not on its branch, and one whose branch is not merged into the default branch (a squash merge does not count).

## What is not enforced

- **What a delegate reads goes to your provider.** Do not delegate on code or data your provider must not see.
- **Work mode is not a sandbox** under OpenCode. A project script (`make`, a test runner, a package script) can do
  anything your user can. The safeguard is Claude, and you, reviewing the whole diff before any commit; it does not
  show what a script did outside the worktree.
- **Secrets committed or not ignored by git can be read.** OpenCode refuses to open a secret-looking file, but a search
  or a diff can still show its lines.
- **Shell rules are patterns.** They catch the usual and the known tricks, not every possible spelling.
- **Codex does not limit reads.** A Codex delegate can read any file your user can, keys in your home directory
  included, and send it to the model. Prefer OpenCode on a machine holding secrets you would not share with your
  provider.
- **`work_deny` applies to OpenCode only.** Codex runs rely on its sandbox; stoker notes it in the live log.
- **The repository's git configuration still applies** in review mode: a `diff.external` driver or a `textconv` filter
  runs when the delegate diffs. Review mode on a repository you do not trust is not safe.
- **Creating a worktree can run code.** Checkout filters of the repository (Git LFS, for example) still run. A
  `worktree.create` command is your own tool: it runs with your rights, and git runs the repository's hooks as usual.
- **Budgets are estimates**: catalog prices times the tokens the runner reports. Your provider's invoice is the truth.
  - The token cap is checked between steps, so one step can overshoot. Codex reports its tokens only at the end: the
    timeout is what stops it midway.
  - A run stopped before it reported its usage counts as the profile's `max_tokens`, or as nothing without one. A
    delegation counts on the day it started.

## Codex sandbox on Linux

Codex isolates commands with bubblewrap and Linux namespaces. Ubuntu 23.10 and later restrict unprivileged user
namespaces through AppArmor (`/proc/sys/kernel/apparmor_restrict_unprivileged_userns` is `1`): the sandbox then cannot
start, and every command of a Codex delegate is "denied by sandbox". `stoker doctor` detects it. stoker never changes
system settings; the usual fix, with administrator rights, is an AppArmor profile that lets bubblewrap create
namespaces:

```text
# /etc/apparmor.d/bwrap
abi <abi/4.0>,
include <tunables/global>
profile bwrap /usr/bin/bwrap flags=(unconfined) {
  userns,
  include if exists <local/bwrap>
}
```

then `sudo apparmor_parser -r /etc/apparmor.d/bwrap`. Until then, keep those profiles on OpenCode.

## Reporting

Report a vulnerability privately, as [SECURITY.md](../SECURITY.md) says.
