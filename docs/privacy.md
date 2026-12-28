# What stoker sends, keeps and changes

- **Sent to your provider**, through OpenCode or Codex, only when Claude delegates: the brief Claude wrote, the
  project's `AGENTS.md` and `CLAUDE.md`, Claude's memory index for that project, `.stoker/context.md` and your
  personal context for the project (`~/.config/stoker/projects/<project>.md`), your `always_attach` files, the files
  passed with `--attach`, and whatever the delegate reads while it works: project files, this project's memory notes
  and your `review_dirs` in review mode (secret-looking files are refused under OpenCode; Codex can read any of your
  files). The provider is the one you configure; stoker has no server of its own and no telemetry.
- **Other network calls** of stoker, all to your provider: its model list and prices (`/v1/models`, `/model/info` for LiteLLM,
  `/api/tags` for Ollama), cached 24 hours (`catalog_ttl_hours`); with `stoker doctor --probe MODEL` only, a few tiny
  test requests that check which parameters the model accepts; and, from the status line, a TCP connection to the
  provider's host at most once a minute to show whether it is reachable. Nothing is sent in that check. In review
  mode, a delegate may also read a pull request from GitHub with your `gh` (`gh pr view`, `diff`, `list`, `checks`).
- **Read from your machine:** your provider key from the environment or `~/.config/stoker/.env`. Of the variables in
  that file, only the key is passed to the runner. Your shell environment is passed as is, except the provider key,
  which Codex on a ChatGPT subscription never gets. Also Claude Code's quota from its status line input, and its
  plugin list.
- **Kept on disk**, in `~/.local/state/stoker/` (or `$XDG_STATE_HOME/stoker`; delegation folders readable by you
  only): each delegation's brief, live log, events and report, until you run `stoker runs --prune DAYS`, and its
  record (title, model, tokens, cost, paths, session id, a short fingerprint of the account), kept for costs; the
  model catalog cache; economy mode state. The provider key is masked in everything stoker writes.
- **Changed outside its own folders:** only `~/.claude/settings.json`, and only when you ask (`/stoker:setup`,
  `stoker init`): the status line entry, and with the package's `--hooks` two hooks; the package's `stoker init` also
  links the skill into `~/.claude/skills/`. Every change is preceded by a backup, the plugin then keeps the status
  line pointed at its current version, and `stoker uninstall` restores what was there. stoker never changes Claude's
  permissions.
- **Hooks of the plugin:** at session start, the status line path refresh above, adding `-P` to stoker commands older
  versions installed, a short notice to you on the delegation and economy modes, and, in `proactive` mode (the
  default), a standing instruction added to Claude's context: delegate on its own when a task is worth it.
  `stoker config set delegation.mode on-demand` (or `off`) removes that instruction. On each prompt, one line added
  to Claude's context when economy mode is on and delegation is not off, nothing otherwise.
