from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter, defaultdict
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any, Iterable

API_BASE = "https://api.lunchmoney.dev/v2"
TOKEN_ENV = "LUNCH_MONEY_ACCESS_TOKEN"

CATEGORY_ALIASES = {
    "dining": ["restaurant", "restaurants", "dining", "food delivery", "coffee", "cafe", "eating out", "fast food", "bars"],
    "groceries": ["grocery", "groceries", "supermarket", "market"],
    "travel": ["travel", "hotel", "hotels", "flight", "flights", "airfare", "airline", "transportation", "transit", "rideshare", "uber", "lyft", "taxi", "parking"],
    "gas": ["gas", "fuel"],
    "online": ["shopping", "online shopping", "amazon", "electronics"],
    "drugstores": ["drugstore", "pharmacy", "pharmacies"],
    "entertainment": ["entertainment", "movies", "concert", "concerts", "games"],
    "streaming": ["streaming", "subscriptions", "subscription", "spotify", "netflix", "youtube", "apple"],
    "tuition": ["tuition", "school", "education", "university", "college"],
    "rent": ["rent", "housing", "apartment"],
}

MERCHANT_ALIASES = {
    "dining": ["doordash", "ubereats", "uber eats", "restaurant", "cafe", "coffee", "starbucks", "mcdonald", "chipotle", "shake shack", "subway"],
    "groceries": ["trader joe", "whole foods", "safeway", "costco", "h mart", "ranch 99", "market", "grocery"],
    "travel": ["uber", "lyft", "airbnb", "united", "delta", "american airlines", "southwest", "hotel", "marriott", "hilton", "hyatt", "expedia"],
    "online": ["amazon", "ebay", "aliexpress", "shopify"],
    "drugstores": ["walgreens", "cvs", "rite aid"],
    "streaming": ["spotify", "netflix", "youtube", "openai", "anthropic", "apple.com/bill", "google", "cursor", "perplexity"],
}

EXCLUDE_FLOW_ALIASES = [
    "income", "payment, transfer", "transfer", "credit card payment", "mobile banking payment",
    "online realtime transfer", "online transfer", "recurring from sav", "fedwire", "wire transfer",
    "deposit", "interest payment", "refund", "reimbursement", "venmo cashout", "zelle",
]

CARD_PROFILES = [
    {
        "name": "Capital One Savor / Savor Student",
        "annual_fee": 0,
        "notes": "Simple no-fee workhorse for food-heavy student spend.",
        "rates": {"dining": 0.03, "groceries": 0.03, "entertainment": 0.03, "streaming": 0.03, "general": 0.01},
    },
    {
        "name": "Wells Fargo Autograph",
        "annual_fee": 0,
        "notes": "Strong no-fee coverage for dining, travel, transit, gas, streaming, and phone plans.",
        "rates": {"dining": 0.03, "travel": 0.03, "gas": 0.03, "streaming": 0.03, "general": 0.01},
    },
    {
        "name": "Bilt Mastercard",
        "annual_fee": 0,
        "notes": "Best if rent can be paid by card without a fee; also decent dining/travel.",
        "rates": {"rent": 0.01, "dining": 0.03, "travel": 0.02, "general": 0.01},
    },
    {
        "name": "Chase Freedom Unlimited",
        "annual_fee": 0,
        "notes": "Good catch-all, dining, and drugstore card; easier starter for Chase ecosystem. Travel portal bonuses are intentionally not assumed.",
        "rates": {"dining": 0.03, "drugstores": 0.03, "travel": 0.015, "general": 0.015},
    },
    {
        "name": "Amex Blue Cash Everyday",
        "annual_fee": 0,
        "notes": "No-fee groceries + online retail + gas, useful if those categories dominate.",
        "rates": {"groceries": 0.03, "online": 0.03, "gas": 0.03, "general": 0.01},
    },
    {
        "name": "Amex Gold",
        "annual_fee": 325,
        "notes": "Only attractive if you reliably use the credits and have heavy dining/grocery spend.",
        "rates": {"dining": 0.04, "groceries": 0.04, "travel": 0.03, "general": 0.01},
    },
    {
        "name": "Chase Sapphire Preferred",
        "annual_fee": 95,
        "notes": "Consider once travel redemptions matter; less compelling as a first pure cash-back card.",
        "rates": {"dining": 0.03, "travel": 0.02, "streaming": 0.03, "online": 0.03, "general": 0.01},
    },
]

class LunchMoneyError(RuntimeError):
    pass

@dataclass
class Client:
    token: str
    base_url: str = API_BASE

    def get(self, path: str, params: dict[str, Any] | None = None) -> Any:
        url = self.base_url.rstrip("/") + path
        if params:
            clean = {}
            for k, v in params.items():
                if v is None:
                    continue
                if isinstance(v, bool):
                    clean[k] = "true" if v else "false"
                else:
                    clean[k] = v
            if clean:
                url += "?" + urllib.parse.urlencode(clean)
        req = urllib.request.Request(url, headers={"Authorization": f"Bearer {self.token}", "Accept": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
                data = resp.read().decode("utf-8")
                return json.loads(data) if data else None
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8", errors="replace")
            raise LunchMoneyError(f"Lunch Money API HTTP {e.code}: {body[:500]}") from e
        except urllib.error.URLError as e:
            raise LunchMoneyError(f"Lunch Money API request failed: {e}") from e


def token_from_env_or_file(path: str | None) -> str:
    if path:
        token = open(os.path.expanduser(path), "r", encoding="utf-8").read().strip()
    else:
        token = os.environ.get(TOKEN_ENV, "").strip()
    if not token:
        raise SystemExit(f"Missing token. Set {TOKEN_ENV} or pass --token-file.")
    return token


def unwrap_list(payload: Any, preferred: str) -> list[dict[str, Any]]:
    if isinstance(payload, list):
        return payload
    if isinstance(payload, dict):
        value = payload.get(preferred)
        if isinstance(value, list):
            return value
        for key in ("data", "items", "results"):
            if isinstance(payload.get(key), list):
                return payload[key]
    raise LunchMoneyError(f"Unexpected API response shape for {preferred}: {type(payload).__name__}")


def paginate(client: Client, path: str, params: dict[str, Any], preferred: str, limit: int = 1000, max_pages: int = 50) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    offset = int(params.pop("offset", 0) or 0)
    for _ in range(max_pages):
        page_params = dict(params, limit=limit, offset=offset)
        payload = client.get(path, page_params)
        items = unwrap_list(payload, preferred)
        out.extend(items)
        has_more = bool(payload.get("has_more")) if isinstance(payload, dict) else len(items) == limit
        if not has_more or not items:
            break
        offset += len(items)
        time.sleep(0.15)
    return out


def parse_amount(value: Any) -> Decimal:
    if value is None:
        return Decimal("0")
    try:
        return Decimal(str(value).replace(",", ""))
    except InvalidOperation:
        return Decimal("0")


def is_expense(txn: dict[str, Any]) -> bool:
    # Lunch Money convention is usually expenses as negative amounts in imports.
    amount = parse_amount(txn.get("amount"))
    if txn.get("is_income") is True or txn.get("type") == "income":
        return False
    return amount < 0 or txn.get("expense") is True or (amount > 0 and txn.get("payee"))


def expense_amount(txn: dict[str, Any]) -> Decimal:
    return abs(parse_amount(txn.get("amount")))


def flatten_categories(categories: Iterable[dict[str, Any]]) -> dict[int, str]:
    out: dict[int, str] = {}
    def walk(cats: Iterable[dict[str, Any]], prefix: str = "") -> None:
        for cat in cats:
            cid = cat.get("id")
            name = str(cat.get("name") or cat.get("category_name") or "Uncategorized")
            full = f"{prefix} / {name}" if prefix else name
            if isinstance(cid, int):
                out[cid] = full
            children = cat.get("children") or cat.get("categories") or []
            if isinstance(children, list):
                walk(children, full)
    walk(categories)
    return out


def transaction_text(txn: dict[str, Any], category_name: str | None) -> str:
    return " ".join(str(x or "") for x in [category_name, txn.get("payee"), txn.get("merchant_name"), txn.get("notes"), txn.get("description")]).lower()


def should_exclude_flow(txn: dict[str, Any], category_name: str | None) -> bool:
    text = transaction_text(txn, category_name)
    if txn.get("is_income") is True or txn.get("type") in {"income", "transfer"}:
        return True
    return any(alias in text for alias in EXCLUDE_FLOW_ALIASES)


def classify(txn: dict[str, Any], category_name: str | None) -> str:
    text = transaction_text(txn, category_name)
    for bucket, aliases in CATEGORY_ALIASES.items():
        if any(alias in text for alias in aliases):
            return bucket
    for bucket, aliases in MERCHANT_ALIASES.items():
        if any(alias in text for alias in aliases):
            return bucket
    return "general"


def money(d: Decimal | float | int) -> str:
    return f"${Decimal(str(d)).quantize(Decimal('0.01'))}"


def summarize_for_cards(transactions: list[dict[str, Any]], category_map: dict[int, str]) -> dict[str, Any]:
    spend = defaultdict(Decimal)
    merchants = defaultdict(Decimal)
    categories = defaultdict(Decimal)
    cards = defaultdict(Decimal)
    counted = 0
    for txn in transactions:
        if txn.get("is_pending") or txn.get("status") == "delete_pending":
            continue
        amt = expense_amount(txn)
        if amt <= 0:
            continue
        cid = txn.get("category_id")
        category_name = category_map.get(cid) if isinstance(cid, int) else None
        if should_exclude_flow(txn, category_name):
            continue
        counted += 1
        bucket = classify(txn, category_name)
        spend[bucket] += amt
        categories[category_name or "Uncategorized"] += amt
        merchant = str(txn.get("payee") or txn.get("merchant_name") or txn.get("description") or "Unknown")[:80]
        merchants[merchant] += amt
        account = str(txn.get("account_display_name") or txn.get("account_name") or txn.get("plaid_account_name") or txn.get("manual_account_name") or txn.get("plaid_account_id") or txn.get("manual_account_id") or "Unknown")
        cards[account] += amt
    total = sum(spend.values(), Decimal("0"))
    scored = []
    for profile in CARD_PROFILES:
        gross = Decimal("0")
        for bucket, amt in spend.items():
            rate = Decimal(str(profile["rates"].get(bucket, profile["rates"].get("general", 0.01))))
            gross += amt * rate
        net = gross - Decimal(str(profile["annual_fee"]))
        scored.append({"name": profile["name"], "annual_fee": profile["annual_fee"], "estimated_rewards": gross, "net_after_fee": net, "notes": profile["notes"]})
    scored.sort(key=lambda x: x["net_after_fee"], reverse=True)
    return {
        "transaction_count": counted,
        "total_spend": total,
        "spend_by_bucket": dict(sorted(spend.items(), key=lambda kv: kv[1], reverse=True)),
        "top_categories": dict(sorted(categories.items(), key=lambda kv: kv[1], reverse=True)[:15]),
        "top_merchants": dict(sorted(merchants.items(), key=lambda kv: kv[1], reverse=True)[:20]),
        "spend_by_account": dict(sorted(cards.items(), key=lambda kv: kv[1], reverse=True)),
        "card_scores": scored,
    }


def print_json(data: Any) -> None:
    def default(o: Any) -> Any:
        if isinstance(o, Decimal):
            return float(o)
        return str(o)
    print(json.dumps(data, indent=2, sort_keys=True, default=default))


def print_summary(summary: dict[str, Any]) -> None:
    print(f"Transactions analyzed: {summary['transaction_count']}")
    print(f"Total expense spend: {money(summary['total_spend'])}\n")
    print("Spend by reward bucket:")
    for bucket, amt in summary["spend_by_bucket"].items():
        print(f"  {bucket:14s} {money(amt)}")
    print("\nTop card fits by estimated net rewards over this period:")
    for i, card in enumerate(summary["card_scores"][:7], 1):
        print(f"  {i}. {card['name']}: {money(card['net_after_fee'])} net ({money(card['estimated_rewards'])} gross, ${card['annual_fee']} AF)")
        print(f"     {card['notes']}")
    print("\nTop merchants:")
    for merchant, amt in list(summary["top_merchants"].items())[:10]:
        print(f"  {merchant:40.40s} {money(amt)}")


def cmd_me(args: argparse.Namespace) -> None:
    print_json(Client(token_from_env_or_file(args.token_file), args.base_url).get("/me"))


def cmd_categories(args: argparse.Namespace) -> None:
    payload = Client(token_from_env_or_file(args.token_file), args.base_url).get("/categories", {"format": args.format})
    print_json(payload)


def cmd_accounts(args: argparse.Namespace) -> None:
    client = Client(token_from_env_or_file(args.token_file), args.base_url)
    print_json({"plaid_accounts": client.get("/plaid_accounts"), "manual_accounts": client.get("/manual_accounts")})


def cmd_transactions(args: argparse.Namespace) -> None:
    client = Client(token_from_env_or_file(args.token_file), args.base_url)
    txns = paginate(client, "/transactions", {
        "start_date": args.start_date,
        "end_date": args.end_date,
        "include_pending": args.include_pending,
        "include_metadata": args.include_metadata,
    }, "transactions", limit=args.limit)
    if args.csv:
        fields = sorted({k for txn in txns for k in txn.keys()})
        writer = csv.DictWriter(sys.stdout, fieldnames=fields, extrasaction="ignore")
        writer.writeheader(); writer.writerows(txns)
    else:
        print_json(txns)


def cmd_analyze_cards(args: argparse.Namespace) -> None:
    end = dt.date.fromisoformat(args.end_date) if args.end_date else dt.date.today()
    start = dt.date.fromisoformat(args.start_date) if args.start_date else end - dt.timedelta(days=round(args.months * 30.4375))
    client = Client(token_from_env_or_file(args.token_file), args.base_url)
    categories = unwrap_list(client.get("/categories", {"format": "nested"}), "categories")
    category_map = flatten_categories(categories)
    txns = paginate(client, "/transactions", {
        "start_date": start.isoformat(),
        "end_date": end.isoformat(),
        "include_pending": False,
        "include_metadata": True,
    }, "transactions", limit=args.limit)
    summary = summarize_for_cards(txns, category_map)
    if args.json:
        print_json(summary)
    else:
        print_summary(summary)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Read-only Lunch Money CLI for OpenClaw workflows.")
    parser.add_argument("--token-file", help="Path containing a Lunch Money access token. Defaults to LUNCH_MONEY_ACCESS_TOKEN env var.")
    parser.add_argument("--base-url", default=API_BASE, help="API base URL; defaults to Lunch Money v2.")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("me", help="Show current Lunch Money user/budget."); p.set_defaults(func=cmd_me)
    p = sub.add_parser("categories", help="List categories."); p.add_argument("--format", default="nested", choices=["nested", "flattened"]); p.set_defaults(func=cmd_categories)
    p = sub.add_parser("accounts", help="List Plaid and manual accounts."); p.set_defaults(func=cmd_accounts)
    p = sub.add_parser("transactions", help="Export transactions.")
    p.add_argument("--start-date"); p.add_argument("--end-date"); p.add_argument("--include-pending", action="store_true"); p.add_argument("--include-metadata", action="store_true"); p.add_argument("--limit", type=int, default=1000); p.add_argument("--csv", action="store_true"); p.set_defaults(func=cmd_transactions)
    p = sub.add_parser("analyze-cards", help="Analyze spend and rank simple credit card fits.")
    p.add_argument("--months", type=float, default=6); p.add_argument("--start-date"); p.add_argument("--end-date"); p.add_argument("--limit", type=int, default=1000); p.add_argument("--json", action="store_true"); p.set_defaults(func=cmd_analyze_cards)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        args.func(args)
        return 0
    except LunchMoneyError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1

if __name__ == "__main__":
    raise SystemExit(main())
