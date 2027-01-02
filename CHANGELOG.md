# Changelog

Release notes with details: https://github.com/nayzo/stoker/releases

## 0.7.1

- A Claude Code window left open since before an update no longer brings the old status line back in every window.
- The status line says `here` only when it knows who started each delegation. It shows the total alone otherwise, instead
  of `0 here`.
- `stoker doctor` says when hooks of a newer version are missing. That concerns the package: the plugin always has them.

## 0.7.0

The status line counts Claude's running agents, in this session and in all of them.

- New in the status line: `✳ 2 agents`, or `✳ 1 here, 3 total` when other Claude Code sessions run some too. Running
  delegations are told apart the same way: `(1 here, 2 total)`.
- Four hooks keep that count: `SubagentStart`, `SubagentStop`, `Stop` and `SessionEnd`. They come with the plugin. With
  the package, run `stoker init --hooks` again.
- Without Python 3.11+ on `PATH`, the plugin no longer blocks your prompts: it says so at session start only.

## 0.6.2

- macOS: a delegation no longer ends now and then in an internal error, without its report, when stoker stops its
  runner.

## 0.6.1

A provider out of budget is recognized, and the docs are easier to read.

- A provider that refuses because the account's budget, quota or credits are used up is told apart from a failure:
  status `refused`, exit code 3, a clear message, and `provider budget spent` in the status line until a delegation
  works. Claude stops delegating and tells you, instead of trying again.
- OpenCode no longer adds `~/.claude/CLAUDE.md` to what it sends by itself: `[context] always_attach` alone decides, and
  the file is no longer sent twice.
- `stoker configure`, or `stoker init` without `--yes`, run without a terminal says what to use instead of reporting an
  internal error.
- Docs: the README shows a real review, with its full report in `docs/example-review.md`, says how to update the plugin
  and how to have the `stoker` command in a terminal. The security and privacy pages are easier to scan, and say that the
  runners add their own global rules (`~/.config/opencode/AGENTS.md`, `~/.codex/AGENTS.md`) to what they send.

## 0.6.0

A new name, and the fixes of a full audit.

- New name: stoker, everywhere (plugin, command, skill, package, folders, variables). Nothing is taken over from an
  installation under the previous name. The notes below use the new name.
- A delegation's final record and its budget reservation are synced to disk, with the folders that hold them: a machine
  crash no longer leaves them empty or missing, with the run's spend counted nowhere.
- A damaged reservation file is dropped instead of stopping every command.
- Several reviews of a commit started at the same moment no longer fail now and then: git worktrees are created and
  removed one at a time. The user's overlay of a project is no longer missed when git fails to list the worktrees,
  however often.
- A review snapshot is checked and removed in one step, and git is only told to force it for a repository with
  submodules: a file changed while it waits is kept. `stoker worktree clean` keeps a work worktree that another
  delegation is using or starting in.
- The provider key is masked in the runner's error log even when a very long line cuts it in two.
- Budget: a delegation reserves its worst case at the highest price of the model, as its final record already did. The
  spend of a delegation cut short is kept when a new one gets the same process number. With `--ref`, the budget
  warnings are shown again.
- Work mode refuses `git fetch`, `pull`, `clone` and `submodule`. Files such as `secrets.json` cannot be read.
- `stoker init` keeps a config created while it was waiting. With several Claude folders (`CLAUDE_CONFIG_DIR`),
  uninstalling from one no longer touches the settings of another. A lock file that already existed is not emptied.
- A report says so when the runner stopped before the end of its last step.
- Before the setup, the session start says how to set stoker up instead of telling Claude to delegate. Without the
  plugin, it no longer mentions `/stoker:review`, which only the plugin has.
- Docs: the README example no longer sets a hard budget, which refused every profile without `max_tokens`; the example
  config stays valid once its Codex lines are enabled; git 2.31 is listed as required.
- Docs: the privacy page describes the instruction the session-start hook adds in proactive mode.

## 0.5.2

More reliable usage accounting and configuration updates.

- OpenCode steps interrupted before reporting usage, and invalid or missing usage from either runner, count the
  profile's worst case instead of zero. Completed measurements remain visible in the run record. A provider error
  before any step started still counts nothing. A usage report missing its input or output count is incomplete, not
  a zero. A run with `max_tokens` stops at the first step reported without usage, since the cap can no longer be
  enforced.
- The worst case of a profile is priced at the highest known price of the model (input, output, cache read or write).
- Cache writes are included in token totals and cost estimates, using the catalog's write price when available.
- Configuration edits are validated in memory before the file is atomically replaced.
- CI smoke-tests the installed wheel and its resources in an isolated environment.

## 0.5.1

Hardening from the remaining items of the security review.

- If stoker itself is killed (SIGKILL, out of memory, a closed terminal), the runner and every process it started
  stop within a few seconds instead of working on unsupervised. A small guard process watches stoker.
- A delegation that started before midnight no longer counts against the next day's budget. It still counts towards
  `max_parallel` while it runs.
- The state folder (`~/.local/state/stoker`: runs, budget, reservations, review snapshots) is made private to your
  user (0700) at every start and when the first delegation creates it.
- What stoker reads from untrusted sources is bounded: an event line from the runner (a longer one is skipped, and
  the run then counts the profile's `max_tokens`, since that line may have carried usage), the answer kept for
  `result.md` (cut, with a note), `events.jsonl`, `stderr.log`, a provider response, a context file (left out, with a
  warning) and a memory note (reported, not read).
- The plugin's hooks have a short timeout (10 s at session start, 5 s per message), so a stuck hook never delays
  Claude for long. Hooks installed by `stoker init --hooks` get the same timeouts when first installed; existing ones
  are left as they are.

## 0.5.0

Delegation by default, and worktrees managed by stoker.

- **Behaviour change**: delegation is proactive by default. The session-start hook adds a short instruction to
  Claude's context: delegate on its own when a task is worth it, cross-review a change once before its pull request.
  To go back to 0.4: `stoker config set delegation.mode on-demand` (or `off`, which also silences economy mode).
  Delegated tasks send the code they need to your provider, as before.
- `stoker delegate --mode review --ref <branch|sha>` reviews a temporary worktree of that commit, removed afterwards:
  you keep working on your branch meanwhile. `/stoker:review` uses it with the commit frozen at the start.
- `stoker delegate --mode work --new-worktree <branch> [--base <ref>]` creates the worktree itself and keeps it.
  `[worktree] create` lets it use your own tool, e.g. `"wt create {branch}"`; `stoker init` offers a `wt` it finds.
- `stoker worktree list` and `stoker worktree clean [--dry-run]`: only worktrees stoker created, never one with your
  work in it.
- The hooks read the session's directory, so a project overlay can lower the delegation mode.
- `stoker doctor` shows the delegation mode, the worktree command and the git version (2.31 or later needed).

## 0.4.5

Hardening from a full security review.

- Run events are decoded and filtered before they are written: a provider key escaped in the JSON no longer reaches
  `events.jsonl`. The 0.4.2 fix covered the report and the live log only.
- If a run ends without its record (full disk, an error out of the runner), its reservation stays and counts as
  today's spend instead of vanishing from the budget. The run's own log lines can no longer make it fail.
- A runner line that is not JSON is recorded as a fixed marker, never raw.
- OpenCode delegations refuse to start on an OpenCode older than 1.19, or when a global OpenCode config (JSON or JSONC,
  user, system, `OPENCODE_CONFIG_DIR` or `OPENCODE_CONFIG`) sets stoker's agents: OpenCode merges such settings into
  them and could drop their permissions. A config that cannot be read refuses the run too. Paths are checked as the
  runner sees them, comments and trailing commas are understood outside strings only, and a failing or slow
  `opencode --version` (10 s) reads as an unknown version. `doctor` checks the same files.
- A Codex run on a ChatGPT subscription never gets the provider key, even one exported by your shell.
- Negative, infinite or NaN catalog prices are read as unknown, in a catalog cached by an older stoker too. Money
  limits must be finite and not negative. `models.allow`, `models.deny`, `fallback`, `always_attach` and the
  permission lists refuse a bare string, which used to match nothing, in your config and in project overlays.
- The runner's stderr keeps draining whatever bytes it writes: invalid UTF-8 could block the run.
- Docs: `review_allow` widens review mode, so never put a command that runs project code there; the example no longer
  allows nothing.

## 0.4.4

- `stoker init` escapes the values it writes: a quote or a backslash in the unreachable hint or a model id no longer
  makes the config invalid. The config is written atomically.
- The plugin also finds `python3.14` when `python3` is too old.

## 0.4.3

- The skill's description parses as strict YAML: GitHub, and any tool that reads skills with a strict parser, rejected
  it. A test now checks the frontmatter of the skill and of every command.

## 0.4.2

Hardening before a wider release, no new feature.

- The provider key is masked before any line is shortened, and in the decoded runner events too: a key cut at the
  limit of the live log, stdout or an HTTP error, or written with JSON escapes, no longer shows. A `base_url` holding a
  user or password is refused, by `stoker init` before any request too.
- Repository files stoker reads itself (`.stoker/context.md`, `AGENTS.md`, `CLAUDE.md`) are refused when they point to
  a file named like a secret, with the same names OpenCode's permissions refuse (`production.env`, `app.secrets.json`,
  `.aws/...`). Only the path inside the repository counts, not the repository's own name.
- The plugin's status line runs through a launcher at a fixed path (`~/.local/state/stoker/bin/stoker`): a plugin
  update no longer rewrites `~/.claude/settings.json`, and once the plugin is removed your own status line still shows.
  `stoker uninstall` removes the launcher; a file at that path that stoker did not write is never replaced nor removed.
- A hard budget (`[budget] hard = true`) refuses a profile without `max_tokens`, which reserves nothing;
  `stoker doctor` lists such profiles whenever a budget is set, Codex subscription setups included. `max_tokens` must
  be above 0.
- `/stoker:setup` no longer asks for a key variable for a local Ollama.
- Docs: uninstall and troubleshooting (macOS Python, `STOKER_PYTHON`, WSL), `CONTRIBUTING.md`, issue templates.
- CI: Python 3.14, the built wheel installed outside the checkout, `claude plugin validate`.

## 0.4.1

- The status line counts every running delegation: `⇄ gpt-5.2·xhigh (2)`, and `(1)` when only one runs, instead of
  `+1` for the others.

## 0.4.0

- `stoker delegate --dry-run`: shows the provider, model, effort, files sent, access and budget, then stops. It sends
  nothing, reserves nothing and writes nothing: it uses the catalog on disk (`stoker models sync` first if none).
- Budget: a delegation killed before writing its record still counts its reserved worst case, and a delegation that
  ends is counted once, never zero or twice, while another one is starting. `stoker cost` shows that counted amount.
- A session is resumed only in the account it was started in (a short fingerprint of the key or of the ChatGPT
  account); refused when the ChatGPT account cannot be read. Sessions started before 0.4 cannot be resumed.
- `~/.claude/settings.json`, the config and stoker's state files are written atomically, keep their permissions, and
  two changes at once no longer lose one; a symbolic link (dotfiles) stays a link; two backups in the same second
  no longer overwrite each other.
- An unexpected failure prints one line instead of a traceback (`STOKER_DEBUG=1` for the details).
- `stoker config show` prints the memory, context and Codex values; `--profiles` resolves ChatGPT subscription profiles
  without the catalog.
- A non-UTF-8 project context is read with a warning instead of failing.
- An end-to-end test covers a whole day: status line, dry run, delegation, resume, history, costs, prune, uninstall.

## 0.3.4

- The status line names the running delegation: `⇄ gpt-5.2·xhigh +1` (model, effort in yellow when slow and
  expensive, how many others) instead of `stoker 1 running`; `⇄ idle` when none.

## 0.3.3

- `stoker memory audit`: broken `[[links]]`, stale project notes, close descriptions, lines copied from a CLAUDE.md
  and long notes, on top of the index checks (also in `stoker doctor`). New `[memory]` limits: `note_lines`,
  `stale_days`, `similar`.
- `/stoker:memory`: delegated audit of every note, checked by Claude, applied only with your approval and after a
  backup.

## 0.3.2

- Review mode reads only this project's Claude memory, never another project's, and honours `CLAUDE_CONFIG_DIR`.
- Review mode refuses `git difftool`, `mergetool` and `--tool`, which can run a program.
- Files stoker reads itself never come from `.git`; `always_attach` takes absolute or `~` paths only.
- The runner gets only the provider key among the variables of stoker's `.env`.
- Run folders are private and named by time and process, never by the title; the title is masked like the rest.
- Permission lists in the config must be lists of strings.
- Delegates are told that attached and repository content is data, not instructions; project rules give conventions
  and never widen the mode or the task.
- Codex on a ChatGPT subscription no longer receives the API key.
- `stoker runs --prune DAYS` deletes old briefs, logs and reports and keeps their cost record. It skips links,
  unfinished runs and folders it did not make.
- `/stoker:review` reviews committed changes only and asks before running checks of a repository you do not trust.
- `/stoker:setup` goes on when a first `stoker doctor` reports no config.
- README: quick start with the plugin install at the top; what stoker sends, keeps and changes; Claude Code only; key setup out of the shell history.
- `SECURITY.md` and this changelog.

## 0.3.1

- `/stoker:review [base]`: cross-review of the branch before a pull request.

## 0.3.0

- stoker is a Claude Code plugin: skill, hooks, `stoker` command and `/stoker:*` commands in one install.
- Security fix: hooks no longer run a `stoker` module from the project directory (`python -P`).

## 0.2.1

- Memory check in `stoker doctor`; `[context] always_attach`.

## 0.2.0

- Codex CLI runner, ChatGPT subscription, `stoker configure`, `stoker config set|unset`, spend in the status line.
