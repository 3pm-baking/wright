---
title: Food Cost Calculator in Python
description: A free, open-source food cost calculator — cost a meal per serving, compute food cost percentage, set menu prices, and break down a whole shopping list or meal plan by cost.
---

# Food Cost Calculator in Python

Wright is a free, open-source food cost calculator. Give it recipes and
grocery prices, and it computes what every meal, shopping list, and meal
plan costs: per-serving costs, food cost percentage for menu pricing, and
a line-by-line cost breakdown of a whole shopping list. Everything runs
locally in Python with exact decimal arithmetic — no account, no
spreadsheet template, no subscription.

## Cost a meal, per serving

Cost a single recipe against grocery prices. Volume units (tbsp, tsp,
cups) convert to grams with a small density table; the library ships an
editable one (`examples/densities.yaml`).

```python
from decimal import Decimal
from wright import Recipe, Ingredient, RecipeComponent, Purchase, calculate_recipe_cost

overnight_oats = Recipe(
    name="Overnight Oats",
    components=[
        RecipeComponent(
            name="Base",
            ingredients=[
                Ingredient(name="Rolled Oats", quantity=50, unit="g"),
                Ingredient(name="Greek Yogurt", quantity=100, unit="g"),
                Ingredient(name="Honey", quantity=1, unit="tbsp"),
                Ingredient(name="Chia Seeds", quantity=1, unit="tbsp"),
                Ingredient(name="Almond Milk", quantity=120, unit="ml"),
            ],
        )
    ],
    servings=1,
)

purchases = [
    Purchase(
        name="Rolled Oats",
        quantity=1000,
        unit="g",
        price=Decimal("3.49"),
        store="Costco",
    ),
    Purchase(
        name="Greek Yogurt",
        quantity=907,
        unit="g",
        price=Decimal("5.99"),
        store="Costco",
    ),
    Purchase(
        name="Honey", quantity=500, unit="g", price=Decimal("6.49"), store="Costco"
    ),
    Purchase(
        name="Chia Seeds", quantity=400, unit="g", price=Decimal("7.99"), store="Costco"
    ),
    Purchase(
        name="Almond Milk",
        quantity=1900,
        unit="ml",
        price=Decimal("3.29"),
        store="Kroger",
    ),
]

DENSITY = {
    "liquids": {"Almond Milk": 1.03},
    "volume_weights": {
        "Honey": {"tbsp": 21.0},
        "Chia Seeds": {"tbsp": 10.0},
    },
}

cost = calculate_recipe_cost(overnight_oats, purchases, density_data=DENSITY)
print(f"Overnight Oats: ${cost.total_cost_range.midpoint:.2f} per serving")
```

```
Overnight Oats: $1.52 per serving
```

The result is a range (cheapest to most expensive matching price), so
uncertainty in your price data shows up as a range, not a fake exact
number.

## Food cost percentage and menu pricing

Food cost percentage is what a dish costs divided by what the menu
charges. Most kitchens target 28-32%:

```python
from decimal import Decimal
from wright import margin_price

dish_cost = Decimal("2.92")
menu_price = Decimal("16.00")
print(f"Food cost at ${menu_price}: {dish_cost / menu_price:.0%}")

# The reverse: what should you charge for a 30% food cost?
print(f"Menu price at 70% margin: ${margin_price(dish_cost, Decimal('0.70')):.2f}")
```

```
Food cost at $16.00: 18%
Menu price at 70% margin: $9.73
```

`margin_price(cost, margin)` returns `cost / (1 - margin)`, so a 30% food
cost target is a 70% margin. This is the standard food-service math, kept
in exact decimals.

## Break down a whole shopping list by cost

One shopping list, every line priced, sorted by what drives the total.
This is where grocery decisions actually get made: the top three lines
are half the bill.

Add two more meals and the rest of the week's prices, then generate one
consolidated shopping list for all nine servings:

```python
from datetime import date
from decimal import Decimal
from wright import (
    ProductionRun,
    ProductionItem,
    generate_shopping_list,
    calculate_shopping_list_cost,
)

chicken_dinner = Recipe(
    name="Grilled Lemon Chicken & Sweet Potato",
    components=[
        RecipeComponent(
            name="Protein",
            ingredients=[
                Ingredient(name="Chicken Breast", quantity=200, unit="g"),
                Ingredient(name="Lemon Juice", quantity=1, unit="tbsp"),
                Ingredient(name="Garlic", quantity=1, unit="clove"),
                Ingredient(name="Olive Oil", quantity=1, unit="tbsp"),
                Ingredient(name="Salt", quantity=0.5, unit="tsp"),
            ],
        ),
        RecipeComponent(
            name="Side",
            ingredients=[
                # 1 each = 300 g: see "Count-based units" below
                Ingredient(
                    name="Sweet Potato",
                    quantity=1,
                    unit="each",
                    equivalent_quantity=300,
                    equivalent_unit="g",
                ),
            ],
        ),
    ],
    servings=1,
)

quinoa_bowl = Recipe(
    name="Quinoa Power Bowl",
    components=[
        RecipeComponent(
            name="Base",
            ingredients=[
                Ingredient(name="Quinoa", quantity=100, unit="g"),
                Ingredient(name="Chickpeas", quantity=120, unit="g"),
                Ingredient(name="Spinach", quantity=50, unit="g"),
                Ingredient(name="Olive Oil", quantity=1, unit="tbsp"),
            ],
        )
    ],
    servings=1,
)

purchases += [
    Purchase(
        name="Chicken Breast",
        quantity=1400,
        unit="g",
        price=Decimal("11.98"),
        store="Kroger",
    ),
    Purchase(
        name="Lemon Juice",
        quantity=240,
        unit="ml",
        price=Decimal("2.49"),
        store="Kroger",
    ),
    Purchase(
        name="Garlic", quantity=12, unit="clove", price=Decimal("1.29"), store="Kroger"
    ),
    Purchase(
        name="Olive Oil",
        quantity=1000,
        unit="ml",
        price=Decimal("8.99"),
        store="Costco",
    ),
    Purchase(
        name="Salt", quantity=737, unit="g", price=Decimal("1.19"), store="Kroger"
    ),
    Purchase(
        name="Sweet Potato",
        quantity=1100,
        unit="g",
        price=Decimal("2.98"),
        store="Kroger",
    ),
    Purchase(
        name="Quinoa", quantity=900, unit="g", price=Decimal("6.99"), store="Kroger"
    ),
    Purchase(
        name="Chickpeas", quantity=850, unit="g", price=Decimal("1.79"), store="Kroger"
    ),
    Purchase(
        name="Spinach", quantity=280, unit="g", price=Decimal("3.49"), store="Kroger"
    ),
]
DENSITY["liquids"] |= {"Lemon Juice": 1.03}
DENSITY["volume_weights"]["Salt"] = {"tsp": 6.0}

recipes = [overnight_oats, chicken_dinner, quinoa_bowl]

week = ProductionRun(
    date=date(2026, 12, 28),
    production=[
        ProductionItem(assembly="Overnight Oats", quantity=3),
        ProductionItem(assembly="Grilled Lemon Chicken & Sweet Potato", quantity=3),
        ProductionItem(assembly="Quinoa Power Bowl", quantity=3),
    ],
    target_dates=[date(2026, 12, 28), date(2026, 12, 30), date(2027, 1, 1)],
)

shopping = generate_shopping_list(week, recipes)
items = calculate_shopping_list_cost(shopping, purchases, density_data=DENSITY)
total = sum(i.total_cost for i in items if i.total_cost is not None)
print(f"Week total: ${total:.2f}\n")
for i in sorted(items, key=lambda x: x.total_cost or Decimal(0), reverse=True):
    share = (i.total_cost / total) if i.total_cost is not None else 0
    print(
        f"  {i.name:22s} {i.quantity:>7g} {i.unit:5s} ${i.total_cost:.2f} ({share:.0%})"
    )
```

```
Week total: $18.67

  Chicken Breast             600 g     $5.13 (27%)
  Sweet Potato               900 g     $2.44 (13%)
  Quinoa                     300 g     $2.33 (12%)
  Greek Yogurt               300 g     $1.98 (11%)
  Spinach                    150 g     $1.87 (10%)
  Honey                        3 tbsp  $0.82 (4%)
  Olive Oil                    6 tbsp  $0.80 (4%)
  Chickpeas                  360 g     $0.76 (4%)
  Almond Milk               12.2 floz  $0.62 (3%)
  Chia Seeds                  3 tbsp   $0.60 (3%)
  Rolled Oats                150 g     $0.52 (3%)
  Lemon Juice                 3 tbsp   $0.46 (2%)
  Garlic                      3 clove  $0.32 (2%)
  Salt                       1.5 tsp    $0.01 (0%)
```

`generate_shopping_list` aggregates across every recipe first (600 g of
chicken here, not 200 g computed three times), then each `MaterialCost`
row carries the selected store's price, the unit price, and the purchase
date it was drawn from. An item with no price on file gets
`.missing_price = True` instead of a silent zero.

## Cost a meal plan per day and per week

For meal planners, the same shopping list gives cost per serving and per
day — the two numbers that decide whether a plan fits a budget:

```python
servings = 9  # 3 recipes x 3 batches
print(f"Per serving: ${total / servings:.2f}")
print(f"Per day (5-day plan): ${total / 5:.2f}")
```

```
Per serving: $2.07
Per day (5-day plan): $3.73
```

Because wright recomputes everything from the recipe tree, editing a meal
(swap Greek yogurt for skyr, double the quinoa) and re-running shows the
new per-day cost immediately. See
[Meal Prep](meal-prep.md) for the full weekly planner built on these
primitives.

## Count-based units

Recipes written in counts (1 sweet potato, 3 cloves) cost fine when the
purchase record uses the same unit. When they differ, put the conversion
on the ingredient:

```python
Ingredient(
    name="Sweet Potato",
    quantity=1,
    unit="each",
    equivalent_quantity=300,
    equivalent_unit="g",
)
```

This says 1 each = 300 g, so a $2.98 / 1100 g bag prices a single potato
at $0.81. The equivalence scales with the recipe, so doubling the batch
doubles the grams too.

## Where to go next

- [Planning & Shopping Lists](core/planning.md): the matcher and picker
  machinery behind the list, including cheapest-price and pinned-brand
  selection across stores.
- [Costing & Pricing](core/costing.md): price ranges, sub-recipe rollups,
  and the full costing API.
- [BOM Cost Calculation](bom-cost.md): the same engine outside the
  kitchen (deck lumber, brewing grain bills, manufacturing).
