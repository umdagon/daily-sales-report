"""Generate a realistic synthetic order history for a small online store.

The data imitates what a small business typically keeps in a spreadsheet:
one row per order line. Dates are relative to "today" in the store's time
zone, so the demo looks live every time it runs.

Scenarios change what happens on the last day (yesterday), so every kind of
report can be shown:
    normal         an ordinary day, no alerts
    category-drop  one category sells nothing (e.g. a broken product page)
    outage         no orders at all (site or checkout down)
    spike          a strong day: more orders and one product goes viral
    bad-data       an ordinary day, but the sheet has broken and duplicate rows
    auto           picks one of the above by date: mostly normal days with an
                   occasional event, so the public demo channel stays varied
"""
import argparse
import os
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

from config import today_in

PRODUCTS = [
    # (product, category, unit price)
    ("Ceramic Mug", "Kitchen", 14.0),
    ("French Press", "Kitchen", 32.0),
    ("Bamboo Cutting Board", "Kitchen", 22.0),
    ("Olive Oil Dispenser", "Kitchen", 18.0),
    ("Linen Tablecloth", "Home Textile", 45.0),
    ("Cotton Throw Blanket", "Home Textile", 58.0),
    ("Cushion Cover Set", "Home Textile", 26.0),
    ("Scented Candle", "Decor", 19.0),
    ("Wall Clock", "Decor", 39.0),
    ("Plant Pot Set", "Decor", 29.0),
    ("Photo Frame", "Decor", 16.0),
    ("Desk Organizer", "Office", 24.0),
    ("Notebook Pack", "Office", 12.0),
    ("LED Desk Lamp", "Office", 49.0),
]
SCENARIOS = ("normal", "category-drop", "outage", "spike", "bad-data")
# 10-day cycle used by "auto"
AUTO_CYCLE = ["normal", "category-drop", "normal", "spike", "normal",
              "normal", "bad-data", "normal", "outage", "normal"]
DROPPED_CATEGORY = "Home Textile"
VIRAL_PRODUCT = "Scented Candle"

# Relative popularity of each weekday (Mon..Sun)
WEEKDAY_FACTOR = [1.0, 0.95, 1.0, 1.1, 1.25, 0.8, 0.9]


def pick_scenario(scenario: str, today: date) -> str:
    return AUTO_CYCLE[today.toordinal() % len(AUTO_CYCLE)] if scenario == "auto" else scenario


def generate(days: int, seed: int, scenario: str, today: date) -> pd.DataFrame:
    scenario = pick_scenario(scenario, today)
    if scenario not in SCENARIOS:
        raise ValueError(f"Unknown scenario {scenario!r}; choose from {', '.join(SCENARIOS)}")
    rng = np.random.default_rng(seed)
    start = today - timedelta(days=days)
    yesterday = today - timedelta(days=1)
    popularity = rng.dirichlet(np.ones(len(PRODUCTS)) * 2)
    viral = [p[0] for p in PRODUCTS].index(VIRAL_PRODUCT)

    rows = []
    order_id = 100000
    for i in range(days):
        day = start + timedelta(days=i)
        is_last = day == yesterday
        trend = 1 + 0.003 * i  # slow growth
        expected_orders = 38 * trend * WEEKDAY_FACTOR[day.weekday()]
        weights = popularity
        if is_last and scenario == "outage":
            continue
        if is_last and scenario == "spike":
            expected_orders *= 1.6
            weights = popularity.copy()
            weights[viral] += 0.35
            weights /= weights.sum()

        for _ in range(rng.poisson(expected_orders)):
            order_id += 1
            n_lines = rng.choice([1, 1, 1, 2, 2, 3])
            idx = rng.choice(len(PRODUCTS), size=n_lines, replace=False, p=weights)
            for j in idx:
                product, category, price = PRODUCTS[j]
                if is_last and scenario == "category-drop" and category == DROPPED_CATEGORY:
                    continue
                qty = int(rng.choice([1, 1, 1, 2, 3]))
                discount = float(rng.choice([0, 0, 0, 0.1, 0.15]))
                rows.append(
                    {
                        "order_id": order_id,
                        "order_date": day.isoformat(),
                        "product": product,
                        "category": category,
                        "quantity": qty,
                        "unit_price": price,
                        "discount": discount,
                        "revenue": round(qty * price * (1 - discount), 2),
                    }
                )
    df = pd.DataFrame(rows)

    if scenario == "bad-data":
        # What a hand-edited sheet often looks like: blanks, typos, a pasted block twice
        df["revenue"] = df["revenue"].astype(object)
        last_rows = df.index[df["order_date"] == yesterday.isoformat()]
        df.loc[last_rows[:4], "revenue"] = np.nan
        df.loc[last_rows[4:6], "order_date"] = "32/13/2026"
        df.loc[last_rows[6:7], "revenue"] = "n/a"
        df = pd.concat([df, df.loc[last_rows[10:18]]], ignore_index=True)
    return df


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--days", type=int, default=120)
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--scenario", choices=SCENARIOS + ("auto",), default="category-drop")
    parser.add_argument("--today", type=date.fromisoformat, help="pretend today is YYYY-MM-DD")
    parser.add_argument("--out", default="data/orders.csv")
    args = parser.parse_args()

    today = args.today or today_in(os.getenv("REPORT_TZ", "UTC") or "UTC")
    df = generate(args.days, args.seed, args.scenario, today)
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(args.out, index=False)
    print(f"Saved {len(df):,} order lines to {args.out} (scenario: {pick_scenario(args.scenario, today)})")


if __name__ == "__main__":
    main()
