# Configuration

## Layers

From lowest to highest priority:

```mermaid
flowchart BT
    D[1. built-in defaults] --> R[2. repository<br/>.stoker/context.md<br/>context only]
    R --> U[3. your config<br/>~/.config/stoker/config.toml + .env]
    U --> P[4. your project overlay<br/>may only narrow]
    P --> F[5. flags of one delegation<br/>checked against your allowlists]
```

1. **Built-in defaults** (`src/stoker/defaults.toml`).
2. **The repository** (optional): `.stoker/context.md`, text shared with every delegate working in that repository,
   such as where the guides are or which checks to run. Nobody on the team has to use stoker for it to exist. A
   repository can only share context: any setting found in a `.stoker/*.toml` file is ignored and reported.
3. **Your config**: `~/.config/stoker/config.toml` (`$XDG_CONFIG_HOME/stoker/` when set), and secrets from your
   environment or `~/.config/stoker/.env` (variables already set in the environment win).
4. **Your per-project overlay**: `~/.config/stoker/projects/<project>.toml` and `<project>.md`. The project name is
   the directory name of the main checkout, or the name given in `[projects]`. The `.md` is appended to the
   repository's context, or replaces it when its first line is `<!-- replace -->`. The `.toml` may only narrow your
   limits: lower budgets, `max_tokens`, `max_price`, `timeout` or effort, remove models, add `work_deny` rules. Anything
   that would widen them is ignored with a warning.
5. **Flags of one delegation**: `--profile`, `--model` and `--effort`, checked against your allowlists, and `--timeout`
   (seconds).

`stoker config show` prints every effective value with its source; `stoker config show --profiles` prints the
profiles with the model and effort each resolves to.

## Changing it

Edit the file, or let stoker write it for you: other comments and the layout are kept, and a change that would make the
config invalid is refused and never written. With the plugin, `stoker` runs inside Claude Code (`! stoker config show`);
the [README](../README.md#use-it) says how to have it in your terminal too, which `stoker configure` needs.

```bash
stoker configure                                  # interactive: pick a profile, a setting, a value among the valid ones
stoker config set profiles.code.runner codex      # one setting; values are TOML literals or plain text
stoker config set models.efforts '["low", "medium", "high", "xhigh"]'   # keep the efforts your profiles use
stoker config unset profiles.code.runner
```

On first setup, `stoker init` detects OpenCode and Codex (version, ChatGPT login, whether Codex's sandbox starts) and
asks which profiles should run with Codex; `--codex-profiles`, `--codex-auth` and `--codex-model` do the same without
questions. It keeps an existing config unless you pass `--force`.

## Keys

### Top level

| Key | Default | Meaning |
| --- | --- | --- |
| `report_language` | `"en"` | language of the delegates' reports (`fr`, `es`, `de`... or a language name) |
| `max_parallel` | `4` | delegations allowed at once |
| `catalog_ttl_hours` | `24` | how long the provider's model list is cached |
| `family_pattern` | see defaults | regex with named groups `version` and `family` splitting a model id |

The default pattern reads `vendor-6.2-pro` as family `pro`, version 6.2, and ignores a `provider/` prefix. Models that
do not match have no family: they can still be pinned with `model`.

### `[provider]`

| Key | Meaning |
| --- | --- |
| `preset` | `litellm`, `openrouter`, `openai`, `ollama` or `custom` (see [providers.md](providers.md)) |
| `base_url` | provider URL without `/v1` |
| `key_env` | name of the environment variable holding the key; empty for none. stoker never writes the key itself |
| `unreachable_hint` | added to the error when the provider cannot be reached, e.g. `"Is your VPN on?"` |

### `[models]`

| Key | Default | Meaning |
| --- | --- | --- |
| `allow` | `[]` | when not empty, only these model ids can be used |
| `deny` | `[]` | never these |
| `efforts` | all | reasoning efforts allowed, among `none minimal low medium high xhigh max` |

A profile whose `effort` is not in `efforts` is a configuration error.

### `[budget]`

| Key | Meaning |
| --- | --- |
| `daily` | estimated cost per day (catalog prices times the tokens the runner reports) |
| `daily_tokens` | tokens per day; the only daily budget that counts models with unknown prices and ChatGPT subscriptions |
| `hard` | `true`: `--over-budget` is refused, and so is a profile without `max_tokens` |

Before a delegation starts, stoker adds today's spend, the worst case of the delegations still running and its own
worst case (`max_tokens` at the highest price of the model). Above a budget it refuses, unless `--over-budget` is passed
and the budget is not hard.

A profile without `max_tokens` reserves nothing, so the budget only stops the delegations after it: stoker warns,
`stoker doctor` lists those profiles, and a hard budget refuses them. Long reviews can read millions of (mostly cached)
tokens: set `max_tokens` from what your own runs use (`stoker cost`), not too low, or they stop halfway.

### `[profiles.<name>]`

How a profile becomes a model:

```mermaid
flowchart TD
    S[delegation with a profile] --> A{"--model given?"}
    A -->|yes| AL[must be in the catalog,<br/>allowed and under max_price]
    A -->|no| B{model pinned<br/>in the profile?}
    B -->|yes, still offered| PIN[use it]
    B -->|no| C{family selector}
    C --> V[latest version of the family]
    V --> P{more expensive than<br/>the one in use?}
    P -->|no| ADOPT[adopt it]
    P -->|yes| PROP[keep the current one,<br/>propose the new one]
    C -->|family gone| FB[fallback profile or model]
    B -->|yes, removed| C
```

The four default profiles are `explore`, `code`, `review` and `critical`; you can add your own.

| Key | Meaning |
| --- | --- |
| `description` | the task the profile is for; Claude reads it to choose |
| `family` | follow the newest model of this family |
| `model` | pin this exact model id (wins over `family`) |
| `effort` | reasoning effort |
| `timeout` | seconds |
| `max_price` | highest output price per million tokens accepted |
| `max_tokens` | stop the delegation above this many tokens (status `budget`) |
| `fallback` | model ids or families tried in order when the main choice is unavailable |
| `on_missing` | `fallback` (default) or `fail` when a pinned model disappears |
| `runner` | `opencode` (default) or `codex`; set in your config only, a project overlay cannot change it |

**How a family follows the provider.** The first time, a family resolves to its newest version, and stoker keeps
that model's prices as the profile's reference. Later, a version is adopted by itself only if it costs no more (input
and output) than the reference; otherwise stoker keeps the previous one and proposes the newer one in `stoker doctor`
and `stoker models sync`. When the previous model is removed and every remaining version costs more, the profile goes
to its `fallback` list. Families named in `fallback` have no reference: they take their newest version within
`max_price`, so set `max_price` on profiles where that matters.

**Efforts.** When a model is known to refuse an effort (`stoker doctor --probe MODEL`), stoker uses the next lower
allowed one and says so. A model without reasoning gets no effort.

### `[runners.codex]`

Used by profiles with `runner = "codex"`.

| Key | Default | Meaning |
| --- | --- | --- |
| `auth` | `"api"` | `api`: the `[provider]` above, its key and catalog prices; `chatgpt`: your `codex login` |
| `binary` | `"codex"` | the Codex executable, a name on PATH or a path |

With `auth = "chatgpt"` there is no catalog: every Codex profile must pin `model`, and runs are counted in tokens only
(`daily_tokens`, `max_tokens`); `stoker runs` shows them as `subscription`. Codex reports its tokens at the end of a
run, so `max_tokens` is checked then: the `timeout` is what bounds a Codex run while it works.

```toml
[runners.codex]
auth = "chatgpt"

[profiles.code]
runner = "codex"
model = "a-model-id"   # one your subscription offers (see `codex` itself)
effort = "high"
max_tokens = 400000
```

### `[permissions]`

| Key | Meaning |
| --- | --- |
| `review_allow` | extra shell commands allowed in review mode (the base denies still win). It widens review mode: never add a command that runs project code (`make`, `npm run`...) |
| `review_dirs` | extra directories review mode may read, e.g. a neighbouring repository |
| `work_deny` | extra shell commands denied in work mode |

### `[context]`

| Key | Default | Meaning |
| --- | --- | --- |
| `always_attach` | `[]` | files attached to every delegation, e.g. `["~/.claude/CLAUDE.md"]`; a missing file is a warning. User config only: a project overlay cannot add files |

### `[memory]`

Limits of the memory checks in `stoker doctor` and `stoker memory audit`. Warnings only: they never block a delegation.

| Key | Default | Meaning |
| --- | --- | --- |
| `index_lines` | `150` | lines of `MEMORY.md` before a warning (Claude Code loads only its start) |
| `index_kb` | `20` | size of `MEMORY.md` before a warning (it is loaded every session and sent with every delegation) |
| `note_kb` | `12` | size of one note before a warning |
| `note_lines` | `40` | lines of one note before a warning (it usually mixes several facts or keeps history) |
| `stale_days` | `30` | age of the latest date in a `project` note before it is flagged as maybe out of date |
| `similar` | `0.75` | similarity of two descriptions (0 to 1) from which the notes may say the same thing |

### `[delegation]`

| Key | Default | Meaning |
| --- | --- | --- |
| `mode` | `"proactive"` | `proactive`: Claude delegates on its own when a task is worth it; `on-demand`: only when asked or in economy mode; `off`: never on its own, economy mode included |

A project overlay may lower it, never raise it. In `proactive` mode the session-start hook adds a short standing
instruction to Claude's context; an explicit request ("with stoker", "without stoker") always wins.

### `[worktree]`

| Key | Default | Meaning |
| --- | --- | --- |
| `create` | `"git"` | how `delegate --new-worktree` creates a work worktree: `git` (next to the repository, `<repo>-<branch>`), or your command with `{branch}` and optionally `{base}`, e.g. `"wt create {branch}"` |

The command runs in the repository without a shell; stoker then checks that the new worktree is on the branch, at the
expected commit and in this repository, and records it only then. Its output goes to
`~/.local/state/stoker/worktrees/last-create.log`. A project overlay cannot set it. Review worktrees always use plain
`git worktree add --detach`.

### `[eco]`

Economy mode turns on when Claude's own quota runs low, as read by the status line, so Claude delegates more. It never
changes budgets. The limits below are the share already used.

| Key | Default | Meaning |
| --- | --- | --- |
| `five_hour` | `75` | % of the 5-hour window |
| `weekly` | `85` | % of the weekly window |
| `min_reset_minutes` | `30` | ignore the 5-hour window when it resets sooner |
| `max_age_hours` | `6` | ignore quota data older than this |

### `[projects]`

Maps a checkout path to a project name for the overlays: `"~/code/my-service" = "my-service"`.

## Plugin

The plugin and the package read the same files. `stoker doctor` says which one runs, and warns when both installed the
skill or the hooks.

Claude Code keeps each version of a plugin in its own folder, so the status line runs through a launcher at a fixed
path, `~/.local/state/stoker/bin/stoker`. Each session start points it at the plugin version of that session, without
touching `settings.json`. Once the plugin is removed, the launcher runs your own status line.

Its count of Claude's agents comes from hooks. `here` is the window you look at, and stays right after `/clear`. Claude
Code sends no event for an agent you stop by hand: the count is corrected at the end of a response, once no other agent
runs in the background. Agents started before stoker was installed or updated are not counted, and a delegation started
outside Claude Code counts in the total only.

## Files

- Config: `~/.config/stoker/` (`config.toml`, `.env`, `projects/`).
- State: `~/.local/state/stoker/` (`$XDG_STATE_HOME/stoker/`): `runs/` (one directory per delegation with brief,
  events, live log, result and metadata), `current/` (running delegations), `agents/` (Claude's running agents),
  `worktrees/`, `bin/` (the launcher), and small JSON files: the model catalog, what each profile resolved to, what
  stoker installed.
