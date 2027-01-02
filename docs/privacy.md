# What stoker sends, keeps and changes

stoker has no server of its own and no telemetry. What Claude delegates goes to the provider you configure.

## Sent to your provider

Only when Claude delegates, through OpenCode or Codex:

- the brief Claude wrote, and the files passed with `--attach`;
- the project's `AGENTS.md` and `CLAUDE.md`, and Claude's memory index for that project;
- your global rules for the runner, which it adds by itself: `~/.config/opencode/AGENTS.md` with OpenCode,
  `~/.codex/AGENTS.md` with Codex;
- the shared context, `.stoker/context.md`, your own for the project (`~/.config/stoker/projects/<project>.md`), and
  your `always_attach` files;
- whatever the delegate reads while it works: project files and, in review mode, this project's memory notes and your
  `review_dirs`. OpenCode refuses to open secret-looking files, but a search or a diff can show lines of one that git
  does not ignore. Codex can read any of your files.

## Other network calls

- To your provider: its model list and prices, cached 24 hours (`catalog_ttl_hours`), and a few tiny test requests with
  `stoker doctor --probe MODEL` only.
- From the status line: a TCP connection to the provider's host, at most once a minute, to show whether it is
  reachable. Nothing is sent.
- To GitHub: in review mode, a delegate may read a pull request with your `gh` (`gh pr view`, `diff`, `list`,
  `checks`).

## Read from your machine

- Your provider key, from the environment or `~/.config/stoker/.env`. Of the variables in that file, only the key is
  passed to the runner. Your shell environment is passed as is, except the provider key, which Codex on a ChatGPT
  subscription never gets.
- Claude Code's quota and session id, from its status line input, the ids of its agents, from its hooks, and its plugin
  list.
- With a ChatGPT subscription, the account id in Codex's `auth.json`.

## Kept on disk

In `~/.local/state/stoker/` (or `$XDG_STATE_HOME/stoker`), readable by you only:

- each delegation's brief, live log, events and report, until you run `stoker runs --prune DAYS`;
- its record, kept for costs: title, model, tokens, cost, paths, session id, a short fingerprint of the account;
- for each running Claude agent: its id, its session id, Claude Code's process number and the start time. Nothing about
  what it does. It is removed once the agent has ended;
- for each running delegation: the same numbers of the Claude Code window that started it;
- the model catalog, the economy mode state, and when a provider last refused an account for lack of budget.

The provider key is masked in everything stoker writes from a run. OpenCode and Codex also keep their own sessions
(`~/.local/share/opencode`, `~/.codex/sessions`), which stoker does not prune.

## Changed on your machine

Outside its own folders, stoker changes only this:

- **`~/.claude/settings.json`**, when you ask (`/stoker:setup`, `stoker init`) and after a backup: the status line
  entry, plus the hooks with the package's `--hooks`.
- **`~/.claude/skills/`**, with the package only: a link to the skill.
- **Your repository**, when Claude delegates work: a new branch, in a worktree next to it (`<repo>-<branch>`).

`stoker uninstall` puts your Claude settings back. stoker never changes Claude's permissions.

## Added to Claude's context

- At session start, in `proactive` mode (the default): a standing instruction to delegate when a task is worth it.
  `stoker config set delegation.mode on-demand` (or `off`) removes it. You also see a short notice on the current
  modes.
- On each prompt: one line while economy mode is on and delegation is not off, nothing otherwise.
