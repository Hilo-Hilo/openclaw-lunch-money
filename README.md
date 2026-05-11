# openclaw-lunch-money

Read-only Lunch Money API helpers for OpenClaw: a tiny Python CLI plus an AgentSkill that tells OpenClaw how to query Lunch Money safely.

## Safety model

- Never commit or paste your Lunch Money token.
- Set `LUNCH_MONEY_ACCESS_TOKEN` in the environment or pass `--token-file` pointing at a local secret file.
- The included commands are read-only (`GET`) by default.

## Install

```bash
pipx install git+https://github.com/Hilo-Hilo/openclaw-lunch-money.git
# or from a local checkout:
pip install -e .
```

## Usage

```bash
export LUNCH_MONEY_ACCESS_TOKEN="..."
openclaw-lunch-money me
openclaw-lunch-money accounts
openclaw-lunch-money transactions --start-date 2026-01-01 --end-date 2026-05-10 --csv > transactions.csv
openclaw-lunch-money analyze-cards --months 6
```

## OpenClaw skill

The skill lives at `skills/lunch-money/SKILL.md`. Copy or symlink `skills/lunch-money/` into an OpenClaw skill directory, then ask OpenClaw to use the Lunch Money skill.
