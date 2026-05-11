from decimal import Decimal
from openclaw_lunch_money.cli import summarize_for_cards


def test_summarize_for_cards_food_heavy():
    txns = [
        {"amount": "-20", "payee": "Chipotle", "category_id": 1},
        {"amount": "-100", "payee": "Trader Joe's", "category_id": 2},
        {"amount": "50", "payee": "Interest Payment", "category_id": 3, "is_income": True},
    ]
    summary = summarize_for_cards(txns, {1: "Restaurants", 2: "Groceries", 3: "Income"})
    assert summary["transaction_count"] == 2
    assert summary["total_spend"] == Decimal("120")
    assert summary["spend_by_bucket"]["dining"] == Decimal("20")
    assert summary["spend_by_bucket"]["groceries"] == Decimal("100")
    assert summary["card_scores"][0]["net_after_fee"] > 0
