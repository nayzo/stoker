<p align="center"><img src="docs/assets/banner.svg" alt="stoker: Claude Code orchestrates. Other models do the bounded work." width="820"></p>

<p align="center">
  <a href="https://github.com/nayzo/stoker/actions/workflows/ci.yml"><img src="https://github.com/nayzo/stoker/actions/workflows/ci.yml/badge.svg?branch=main" alt="CI"></a>
  <a href="https://github.com/nayzo/stoker/releases/latest"><img src="https://img.shields.io/github/v/release/nayzo/stoker?sort=semver" alt="Latest release"></a>
  <a href="LICENSE"><img src="https://img.shields.io/github/license/nayzo/stoker" alt="License: MIT"></a>
  <img src="https://img.shields.io/badge/python-3.11%2B-blue" alt="Python 3.11 or newer">
  <img src="https://img.shields.io/badge/dependencies-none-brightgreen" alt="No runtime dependencies">
  <img src="https://img.shields.io/badge/platform-macOS%20%7C%20Linux%20%7C%20WSL-lightgrey" alt="macOS, Linux, WSL">
  <a href="#install"><img src="https://img.shields.io/badge/Claude%20Code-plugin-d97757" alt="Claude Code plugin"></a>
</p>

Claude is good at deciding and expensive at reading. stoker lets Claude Code hand the reading-heavy part of a task
(reviewing a big diff, mapping unfamiliar code, writing tests, a second opinion) to another model, the delegate, through
[OpenCode](https://opencode.ai) or [Codex CLI](https://github.com/openai/codex). Claude checks its report and keeps the
last word.

![/stoker:review on a branch: the delegate reviews the code, Claude tries the edge cases itself, then gives a verdict](docs/assets/demo.gif)

<sub>A real review, replayed with the waiting time shortened: [the code, the verdict and the full report](docs/example-review.md).</sub>

- **Two independent reviews.** With `/stoker:review`, the delegate reviews the whole diff while Claude checks the risky
  parts on its own, then Claude compares.
- **Any model.** GPT, Gemini, GLM, DeepSeek, Qwen, Kimi, or a local one through Ollama. Mix them: a cheap model to
  explore, a strong one to review.
- **You set the limits.** A daily budget, a token cap per task, the models allowed. You follow each run live and see
  its estimated cost.
- **Careful by design.** Reviews are read-only, edits stay in a separate git worktree, and the delegate is not allowed
  to commit.

On a tandem, the stoker is the rider at the back: the one who pedals and does not steer.

## Install

You need Claude Code, Python 3.11+ and git 2.31+, on macOS, Linux or WSL, and one of:

- **OpenCode** 1.19+ with an OpenAI-compatible provider: LiteLLM, OpenRouter, OpenAI, Ollama...
- **Codex CLI** with your ChatGPT subscription, or a provider that offers `/v1/responses`.

**1. Put your provider key in a private file**, not in the chat (skip it for Ollama or ChatGPT):

```bash
(umask 077 && mkdir -p ~/.config/stoker && touch ~/.config/stoker/.env)
${EDITOR:-nano} ~/.config/stoker/.env      # MY_PROVIDER_KEY=sk-...
```

**2. Install the plugin and set it up**, in Claude Code:

```text
/plugin marketplace add nayzo/stoker
/plugin install stoker@stoker
/stoker:setup
```

Setup asks for your provider and the name of the key variable, writes `~/.config/stoker/config.toml` and installs
the status line. [Providers](docs/providers.md) has the details for each one.

**Update** from a terminal, then restart Claude Code:

```bash
claude plugin marketplace update stoker && claude plugin update stoker@stoker
```

<details>
<summary>Without the plugin</summary>

```bash
uv tool install git+https://github.com/nayzo/stoker     # or pipx
stoker init --hooks
stoker doctor
```

Update with `uv tool upgrade stoker`, then `stoker init --hooks` to add the hooks of the new version. Remove with `stoker uninstall`, then `uv tool uninstall stoker`.


Don't use both for Claude: with the plugin, skip `stoker init --hooks`.
</details>

## Use it

Claude delegates on its own when a task is worth it. It says so, prints a `tail -f` line to follow the run, then gives
its verdict. You can also ask:

> review this branch with stoker
>
> write the missing tests for src/billing in a worktree, with stoker

Say "without stoker" to keep a request in Claude.

| Command | What it does |
| --- | --- |
| `/stoker:review [base]` | cross-review your branch before a pull request |
| `/stoker:doctor` | check the setup, with a fix for each problem |
| `/stoker:cost` | what delegations cost today or this month |
| `/stoker:eco` | economy mode: delegate more when Claude's quota runs low |
| `/stoker:memory` | audit Claude's memory for the project |

You keep working meanwhile: a review reads a temporary worktree of your commit, and work runs in a new worktree, which
`stoker worktree clean` removes once merged.

The status line shows Claude's quota, economy mode, Claude's running agents, running delegations and today's spend:

```text
5h 42% (reset 12:24) | 7d 18% | eco auto | ✳ 2 agents | ⇄ gpt-6.2-sol·high (1), 4 today, $0.42/10.00 today
```

When other Claude Code sessions run some too, it tells them apart: `✳ 1 here, 3 total`, `(1 here, 2 total)`.

**The `stoker` command.** In Claude Code, type `! stoker --help`, or ask Claude to run it. To have it in your terminal
too, link it into a folder of your `PATH`, once setup is done:

```bash
ln -s ~/.local/state/stoker/bin/stoker ~/.local/bin/stoker
```

## Configure

Setup writes a working config, without a budget: set one with `stoker config set budget.daily 10`. Change the rest the
same way, with `stoker configure` in a terminal, or by hand:

```toml
[provider]
preset = "litellm"
base_url = "https://llm-gateway.example.com"
key_env = "MY_PROVIDER_KEY"         # the variable's name, never the key

[budget]
daily = 10.0                        # estimated cost: past it, delegations are refused

[profiles.review]
family = "pro"                      # follow the newest "pro" model, unless it costs more
max_tokens = 600000                 # stops a run; also lets the budget refuse it in advance

[delegation]
mode = "proactive"                  # or "on-demand": when you ask or in economy mode
```

Profiles are tasks, not models: `explore`, `code`, `review`, `critical`. Set `runner = "codex"` on a profile to use
Codex instead of OpenCode.

More: [every setting](docs/configuration.md), [an example config](examples/config.toml), [what delegates know of your
project](docs/memory.md).

## How it works

```mermaid
sequenceDiagram
    actor You
    participant C as Claude Code
    participant S as stoker
    participant D as Other model, in<br/>OpenCode or Codex
    You->>C: "review this branch"
    C->>S: a brief and a profile
    S->>S: checks the budget, picks the model
    S->>D: runs it, read-only or in a worktree
    Note over You,S: you follow live.log
    D-->>S: report
    S-->>C: report, tokens, estimated cost
    C->>C: checks what matters
    C-->>You: verdict
```

## Safety

- What a delegate reads goes to your provider. stoker itself talks to nobody else and has no telemetry.
- With OpenCode, work mode is not a sandbox: a test or a script it runs can do what you can. With Codex, a delegate can
  read any of your files, keys included. Review the diff before you commit.
- Your provider key is masked in everything stoker writes or prints from a run.
- Costs are estimates: your provider's invoice is the truth.

Read [security](docs/security.md) before relying on it, and [privacy](docs/privacy.md) for what is sent and kept.

## Troubleshooting

- **`/stoker:setup` not found**: run `/reload-plugins`, or restart Claude Code.
- **Python too old** (macOS): `brew install python`, or set `STOKER_PYTHON=/path/to/python3`.
- **Provider unreachable**: VPN, proxy or `base_url`.
- **Provider budget spent**: raise it, or wait for its reset. The warning goes with the next delegation that works.
- **Delegation refused**: the message says why. `stoker delegate --dry-run ...` shows what would run.
- **Internal error**: `STOKER_DEBUG=1` shows the details.
- **Anything else**: start with `/stoker:doctor`.

## Uninstall

Run `! stoker uninstall` in Claude Code, then `/plugin uninstall stoker@stoker`, and delete the link in `~/.local/bin`
if you made one. Your config and history stay in `~/.config/stoker/` and `~/.local/state/stoker/`.

## Contributing

Issues and pull requests are welcome: a bug, a provider that misbehaves, a doc that is wrong, an idea.
[CONTRIBUTING.md](CONTRIBUTING.md) explains the setup and the rules. Report security issues privately, as
[SECURITY.md](SECURITY.md) says.

## License

[MIT](LICENSE).
