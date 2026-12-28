# Release checks

Run `python scripts/smoke_wheel.py dist/*.whl` after building the wheel.

Before release, also check the Claude Code plugin using an isolated Claude configuration:

1. Install the currently released plugin with `/plugin marketplace add nayzo/stoker` and
   `/plugin install stoker@stoker`, then restart Claude Code. For the first release named stoker there is none: install
   the candidate, run step 2 and stop there.
2. Run `/stoker:setup`, check that the stoker skill is available and run a small delegation with a test provider.
3. Update the marketplace to the candidate release, run `/plugin update stoker`, restart Claude Code and repeat the
   skill and delegation checks. If a stoker status line was configured, check it still works after the update.
