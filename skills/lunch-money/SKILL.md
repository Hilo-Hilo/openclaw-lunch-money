---
name: lunch-money
description: Use when the user asks OpenClaw to access, analyze, export, summarize, audit, or reason over their Lunch Money personal-finance records via the Lunch Money API. Handles transactions, categories, accounts, budgets, merchant/category spend, and card-recommendation analysis. Do not use for generic finance questions that do not require Lunch Money data.
---

# Lunch Money

Use this skill for read-only Lunch Money API access and personal-finance analysis.

## Safety

- Treat Lunch Money data and API tokens as sensitive personal financial data.
- Never paste, commit, or print the API token.
- Prefer `LUNCH_MONEY_ACCESS_TOKEN` from the environment or a local token file outside any git repo.
- Default to read-only API calls. Ask before creating, updating, or deleting anything.
- Public artifacts must contain no personal records, raw transactions, account numbers, or tokens.

## Preferred CLI

If available, use the repo CLI:

```bash
openclaw-lunch-money me
openclaw-lunch-money accounts
openclaw-lunch-money transactions --start-date YYYY-MM-DD --end-date YYYY-MM-DD --csv
openclaw-lunch-money analyze-cards --months 6
openclaw-lunch-money analyze-cards --months 6 --json
```

For a local checkout, run:

```bash
python3 -m openclaw_lunch_money.cli analyze-cards --months 6
```

## API notes

- Base URL: `https://api.lunchmoney.dev/v2`
- Auth: `Authorization: Bearer $LUNCH_MONEY_ACCESS_TOKEN`
- Useful read endpoints: `/me`, `/categories`, `/plaid_accounts`, `/manual_accounts`, `/transactions`.
- `/transactions` supports `start_date`, `end_date`, `limit`, `offset`, `include_pending`, and `include_metadata`.

## Analysis workflow

1. Verify the token with `me`; do not reveal user/budget identifiers unless needed.
2. Fetch categories and transactions for the smallest useful date range.
3. Exclude pending/deleted transactions and ignore transfers/income when recommending cards.
4. Summarize by category, merchant, and reward bucket rather than exposing raw records.
5. For card recommendations, explain assumptions, annual fees, and uncertainty. This is optimization guidance, not financial/legal advice.
