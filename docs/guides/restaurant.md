---
title: Food Service & Restaurants
description: Use wright as an embedded costing engine for restaurants — recipe costing, sub-recipes, menu analysis, batch planning, stock tracking, and allergen detection.
---

# Restaurants — Using wright for Food Service

`wright` is not a full restaurant management system, but it is a powerful
**embedded costing engine** for any food service tool.  It answers the core
question every kitchen needs: *what does this dish cost to make?*

## What wright handles (and what it doesn't)

| In scope | Out of scope (build on top) |
|----------|---------------------------|
| Recipe costing with per-serving breakdown | POS integration, table management |
| Sub-recipes and batch scaling | Labor scheduling, time clocks |
| Consolidated ordering lists from a menu plan | Vendor ordering, receiving workflow |
| Allergen detection for menu labeling | HACCP compliance, temperature logs |
| Nutrition calculation (if USDA data provided) | Inventory valuation (FIFO/LIFO) |
| Stock-on-hand tracking and deduction | Menu engineering dashboards |
| Margin and multiplier pricing | Food cost % trending over time |

Think of `wright` as the **math layer** — it computes costs, aggregates BOMs,
and tracks inventory.  The rest (dashboards, ordering, POS) lives in your
application.

## Quick Start: Cost a Dish

```python
from decimal import Decimal
from wright import Recipe, Ingredient, RecipeComponent, Purchase, calculate_recipe_cost

dish = Recipe(
    name="Pan-Seared Salmon",
    components=[
        RecipeComponent(
            name="Protein",
            ingredients=[
                Ingredient(name="Atlantic Salmon Fillet", quantity=170, unit="g"),
            ],
        ),
        RecipeComponent(
            name="Sides",
            ingredients=[
                Ingredient(name="Baby Spinach", quantity=85, unit="g"),
                Ingredient(name="Olive Oil", quantity=2, unit="tbsp"),
                Ingredient(name="Lemon Juice", quantity=1, unit="tbsp"),
            ],
        ),
    ],
    prep_time=10,
    cook_time=12,
    servings=1,
)

# Purchase prices from your supplier catalog
supplier_prices = [
    Purchase(
        name="Atlantic Salmon Fillet",
        quantity=454,
        unit="g",
        price=Decimal("14.99"),
        store="Sysco",
    ),
    Purchase(
        name="Baby Spinach",
        quantity=142,
        unit="g",
        price=Decimal("3.99"),
        store="Sysco",
    ),
    Purchase(
        name="Olive Oil", quantity=500, unit="ml", price=Decimal("8.49"), store="Sysco"
    ),
    Purchase(
        name="Lemon Juice",
        quantity=250,
        unit="ml",
        price=Decimal("1.99"),
        store="Sysco",
    ),
]

cost = calculate_recipe_cost(dish, supplier_prices)
print(f"Cost: ${cost.total_cost_range.midpoint}")
print(f"Food cost at $28 menu price: {float(cost.total_cost_range.midpoint / 28):.0%}")
```

## Sub-Recipes: The Restaurant Superpower

Kitchens don't make every component from scratch for each order. A stock,
sauce, or braise gets made once and used across multiple dishes.  `product_ref`
handles this with recursive costing:

```python
# Base component — made in bulk, costed once
chicken_stock = Recipe(
    name="Chicken Stock",
    components=[
        RecipeComponent(
            name="Base",
            ingredients=[
                Ingredient(name="Chicken Bones", quantity=2000, unit="g"),
                Ingredient(name="Onion", quantity=300, unit="g"),
                Ingredient(name="Carrot", quantity=200, unit="g"),
                Ingredient(name="Celery", quantity=150, unit="g"),
            ],
        )
    ],
    prep_time=15,
    cook_time=240,
    servings=None,  # not portioned as a dish
    net_weight_grams=1500,  # yield after reduction
)

# Dishes that use the stock
risotto = Recipe(
    name="Wild Mushroom Risotto",
    components=[
        RecipeComponent(
            name="Risotto",
            ingredients=[
                Ingredient(name="Arborio Rice", quantity=80, unit="g"),
                Ingredient(
                    name="Chicken Stock",
                    quantity=208,
                    unit="g",
                    product_ref="Chicken Stock",
                ),  # recurses into stock cost; 200 ml is about 208 g
                Ingredient(name="Wild Mushrooms", quantity=60, unit="g"),
                Ingredient(name="Parmesan", quantity=15, unit="g"),
            ],
        )
    ],
    prep_time=10,
    cook_time=25,
    servings=1,
)

# When you cost the risotto, it automatically costs the stock proportionally
# Sub-recipe refs are gram-denominated (200 ml of stock is about 208 g),
# so the ratio math needs no density data.
stock_purchases = [
    Purchase(name="Chicken Bones", quantity=2000, unit="g", price=Decimal("3.00")),
    Purchase(name="Onion", quantity=1000, unit="g", price=Decimal("0.79")),
    Purchase(name="Carrot", quantity=1000, unit="g", price=Decimal("0.99")),
    Purchase(name="Celery", quantity=500, unit="g", price=Decimal("1.99")),
    Purchase(name="Arborio Rice", quantity=1000, unit="g", price=Decimal("4.00")),
    Purchase(name="Wild Mushrooms", quantity=500, unit="g", price=Decimal("9.00")),
    Purchase(name="Parmesan", quantity=500, unit="g", price=Decimal("11.00")),
]
supplier_prices = supplier_prices + stock_purchases

stock_cost = calculate_recipe_cost(chicken_stock, supplier_prices)
print(
    f"Chicken Stock batch: ${stock_cost.total_cost_range.midpoint:.2f} (1500 g yield)"
)

recipe_index = {"Chicken Stock": chicken_stock}
cost = calculate_recipe_cost(risotto, supplier_prices, recipe_index=recipe_index)
print(f"Risotto plate cost: ${cost.total_cost_range.midpoint:.2f}")
stock_line = next(
    i for i in cost.ingredient_costs if i.ingredient.name == "Chicken Stock"
)
print(f"Stock contribution: ${stock_line.price_range.min_price:.2f}")
print(f"Source: {stock_line.sources[0]}")
```

```
Chicken Stock batch: $4.03 (1500 g yield)
Risotto plate cost: $2.29
Stock contribution: $0.56
Source: Chicken Stock (sub-recipe, 208.0g)
```

No duplication. Change the stock recipe (or its ingredient prices) and every
dish that uses it updates automatically.

## Menu Analysis: What Drives Your Costs?

Run a menu-wide analysis to identify your biggest cost drivers:

```python
from wright import analyze_menu, ProductionItem

# The full menu: the salmon from the Quick Start, the risotto, and a Caesar
caesar_salad = Recipe(
    name="Caesar Salad",
    components=[
        RecipeComponent(
            name="Salad",
            ingredients=[
                Ingredient(name="Romaine", quantity=100, unit="g"),
                Ingredient(name="Caesar Dressing", quantity=2, unit="tbsp"),
                Ingredient(name="Parmesan", quantity=10, unit="g"),
                Ingredient(name="Croutons", quantity=20, unit="g"),
            ],
        )
    ],
    servings=1,
)

all_recipes = {
    "Pan-Seared Salmon": dish,
    "Wild Mushroom Risotto": risotto,
    "Caesar Salad": caesar_salad,
    "Chicken Stock": chicken_stock,  # the risotto recurses into it
}

menu = [
    ProductionItem(assembly="Pan-Seared Salmon", quantity=1),
    ProductionItem(assembly="Wild Mushroom Risotto", quantity=1),
    ProductionItem(assembly="Caesar Salad", quantity=1),
]

menu_purchases = [
    Purchase(name="Romaine", quantity=1000, unit="g", price=Decimal("2.20")),
    Purchase(name="Caesar Dressing", quantity=128, unit="floz", price=Decimal("12.50")),
    Purchase(name="Croutons", quantity=500, unit="g", price=Decimal("3.50")),
]
purchases = supplier_prices + menu_purchases

analysis = analyze_menu(menu, all_recipes, purchases)

print(f"Total ingredient cost: ${analysis.total_cost:.2f}")
for item in analysis.top_drivers[:4]:
    print(f"  {item.name}: ${item.total_cost:.2f} ({analysis.cost_share(item):.0%})")
```

```
Total ingredient cost: $11.59
  Atlantic Salmon Fillet: $5.61 (48%)
  Baby Spinach: $2.39 (21%)
  Wild Mushrooms: $1.08 (9%)
  Parmesan: $0.55 (5%)
```

This tells you where to negotiate with suppliers, substitute ingredients, or
re-engineer a dish.

## Batch Planning: Prep for a Shift

Model a day's prep as a production run:

```python
from datetime import date
from wright import ProductionRun, generate_shopping_list

saturday_dinner = ProductionRun(
    date=date(2026, 6, 21),
    production=[
        ProductionItem(assembly="Pan-Seared Salmon", quantity=30),
        ProductionItem(assembly="Wild Mushroom Risotto", quantity=20),
        ProductionItem(assembly="Chicken Stock", quantity=2),  # make 2 batches
    ],
    target_dates=[date(2026, 6, 21)],
)

shopping = generate_shopping_list(saturday_dinner, all_recipes)

for group in shopping.groups:
    print(f"\n{group.group_name}:")
    for item in group.items:
        print(f"  {item.quantity} {item.unit} {item.name}")
```

This handles cross-recipe aggregation: salmon appears in one dish, spinach in
two, olive oil in four — the shopping list automatically consolidates.

## Unit Conversion for Kitchens

Recipes use grams and milliliters. Supplier catalogs use pounds and gallons.
`wright` handles this transparently:

```python
# Recipe says 170g salmon. Supplier sells by the pound.
# calculate_recipe_cost automatically converts: 170g → 0.375 lb
# And prices it: $14.99/lb × 0.375 lb = $5.62

# For volume-to-weight (olive oil), provide density data:
density_data = {"liquids": {"Olive Oil": 0.91}}  # 0.91 g/ml
cost = calculate_recipe_cost(dish, supplier_prices, density_data=density_data)
```

Density data is bring-your-own by design: `wright` ships no ingredient
database, so nothing blocks you from costing a dish on day one. The
trade-off is accuracy you control. Conversions that bridge volume and
weight (tbsp of dressing to grams purchased, cups of honey to the jug)
need a density for that product. Without one, wright does not guess:
those lines come back unpriced or unmatched, so check the output for
missing costs rather than trusting a total that skipped them. Supply
densities for what you actually buy (density in g/ml under `"liquids"`,
or direct weights like `"cinnamon": {"tsp": 2.6}` under
`"volume_weights"`). Volume-to-volume conversions (quart to floz, liter
to gallon) need no density data at all. When a supplier sells a liquid
by weight but your kitchen recipe uses volume measures, add that
product's density, or price the purchase in a volume unit instead.

## Allergen Detection for Menus

Every dish should declare allergens. `wright` automates it:

```python
from wright import detect_allergens

allergy_map = {
    "milk": "Dairy",
    "cheese": "Dairy",
    "parmesan": "Dairy",
    "wheat": "Gluten",
    "flour": "Gluten",
    "egg": "Eggs",
    "fish": "Fish",
    "salmon": "Fish",
}

allergens = detect_allergens(dish, allergy_map)
print(f"Contains: {', '.join(allergens)}")  # → "Contains: Dairy, Fish"
```

## Nutrition Facts (USDA or Custom Data)

Per-serving nutrition with your own ingredient database:

```python
from wright import calculate_recipe_macros, NutritionInfo

nutrition_db = {
    "Atlantic Salmon Fillet": NutritionInfo(
        protein_g=20.4, carbs_g=0, fat_g=13.4, kcal=208
    ),
    "Baby Spinach": NutritionInfo(protein_g=2.9, carbs_g=3.6, fat_g=0.4, kcal=23),
}

macros = calculate_recipe_macros(dish, nutrition_registry=nutrition_db)
print(
    f"Per serving: {macros.per_serving.kcal:.0f} kcal, "
    f"{macros.per_serving.protein_g:.0f}g protein"
)
```

## Stock Tracking: Walk-In to Prep Sheet

Track what's in the walk-in and deduct what you use:

```python
from wright import Stock, SupplyItem

walk_in = Stock([
    SupplyItem(name="Atlantic Salmon Fillet", quantity=5000, unit="g"),
    SupplyItem(name="Arborio Rice", quantity=2000, unit="g"),
    SupplyItem(name="Olive Oil", quantity=3000, unit="ml"),
])

# Deduct 30 salmon dishes
needs = [SupplyItem(name="Atlantic Salmon Fillet", quantity=30 * 170, unit="g")]
walk_in, deficit = walk_in.use(needs)

if deficit:
    for d in deficit:
        print(f"Order: {d.quantity} {d.unit} {d.name}")
# → Nothing — 5000g stock covers 5100g needed? Wait, that's a deficit!
# → Order: 100.0 g Atlantic Salmon Fillet
```

## Pricing Rules

```python
from wright import margin_price, multiplier_price

cost = Decimal("5.62")

# Industry standard: 30% food cost target = 70% margin
price = margin_price(cost, 0.70)  # → $18.73

# Or simple 3x multiplier
price = multiplier_price(cost, 3)  # → $16.86
```

## Custom Categorization: Your Kitchen Layout

Map ingredients to your kitchen's prep stations:

```python
from wright import categorize_item, CategoryRule

station_rules = [
    CategoryRule(
        category="Butcher/Protein",
        priority=0,
        keywords=["salmon", "chicken", "beef", "pork", "fish"],
    ),
    CategoryRule(
        category="Produce Wash",
        priority=1,
        keywords=["spinach", "mushroom", "onion", "carrot", "celery", "lemon"],
    ),
    CategoryRule(
        category="Pantry/Dry Storage",
        priority=2,
        keywords=["rice", "flour", "oil", "salt", "sugar", "vinegar"],
    ),
    CategoryRule(
        category="Dairy/Cheese",
        priority=3,
        keywords=["butter", "cream", "cheese", "milk", "parmesan"],
    ),
]

for item in shopping.all_items:
    station = categorize_item(item.name, rules=station_rules)
    print(f"  [{station}] {item.name}")
```

## Set Menus and Banquet Events

A banquet order is a structure: 60 guests, every guest gets every
course. `wright` turns that structure into itemized production
quantities and a costed shopping list with `analyze_menu`:

```python
from datetime import date
from decimal import Decimal

from wright import (
    ProductionItem,
    ProductionRun,
    Purchase,
    Recipe,
    RecipeComponent,
    Ingredient,
    analyze_menu,
    margin_price,
)

spring_caesar = Recipe(
    name="Spring Caesar",
    components=[
        RecipeComponent(
            name="Plate",
            ingredients=[
                Ingredient(name="Romaine", quantity=100, unit="g"),
                Ingredient(name="Caesar Dressing", quantity=2, unit="tbsp"),
                Ingredient(name="Croutons", quantity=40, unit="g"),
                Ingredient(name="Parmesan", quantity=20, unit="g"),
            ],
        )
    ],
    servings=1,
)

seared_salmon = Recipe(
    name="Pan-Seared Salmon",
    components=[
        RecipeComponent(
            name="Plate",
            ingredients=[
                Ingredient(name="Salmon Fillet", quantity=170, unit="g"),
                Ingredient(name="Olive Oil", quantity=2, unit="tbsp"),
                Ingredient(name="Asparagus", quantity=150, unit="g"),
            ],
        )
    ],
    servings=1,
)

olive_oil_cake = Recipe(
    name="Olive Oil Cake",
    components=[
        RecipeComponent(
            name="Base",
            ingredients=[
                Ingredient(name="Flour", quantity=200, unit="g"),
                Ingredient(name="Sugar", quantity=150, unit="g"),
                Ingredient(name="Olive Oil", quantity=100, unit="ml"),
                Ingredient(name="Egg", quantity=3, unit="each"),
                Ingredient(name="Almond Milk", quantity=150, unit="ml"),
            ],
        )
    ],
    servings=8,
)

courses = [spring_caesar, seared_salmon, olive_oil_cake]

supplier = [
    Purchase(name="Salmon Fillet", quantity=2000, unit="g", price=Decimal("44.00")),
    Purchase(name="Olive Oil", quantity=1000, unit="ml", price=Decimal("8.99")),
    Purchase(name="Asparagus", quantity=1000, unit="g", price=Decimal("5.90")),
    Purchase(name="Romaine", quantity=1000, unit="g", price=Decimal("2.20")),
    # A liquid bought by volume prices cleanly against a volume item.
    Purchase(name="Caesar Dressing", quantity=128, unit="floz", price=Decimal("12.50")),
    Purchase(name="Croutons", quantity=500, unit="g", price=Decimal("3.50")),
    Purchase(name="Parmesan", quantity=500, unit="g", price=Decimal("11.00")),
    Purchase(name="Flour", quantity=5000, unit="g", price=Decimal("4.50")),
    Purchase(name="Sugar", quantity=4000, unit="g", price=Decimal("3.80")),
    Purchase(name="Egg", quantity=180, unit="each", price=Decimal("6.20")),
    Purchase(name="Almond Milk", quantity=1900, unit="ml", price=Decimal("3.29")),
]

# The banquet order: 60 guests, everyone gets every course.
# The cake yields 8 slices per batch, so 60 covers 60 plated desserts.
event = ProductionRun(
    date=date(2027, 3, 20),
    production=[
        ProductionItem(assembly="Spring Caesar", quantity=60),
        ProductionItem(assembly="Pan-Seared Salmon", quantity=60),
        ProductionItem(assembly="Olive Oil Cake", quantity=60),
    ],
    target_dates=[date(2027, 3, 21)],
)

analysis = analyze_menu(event.production, courses, supplier, date=date(2027, 3, 21))
print(f"Event food cost: ${analysis.total_cost:.2f}")
print(f"Per guest:        ${analysis.total_cost / 60:.2f}")

plate = analysis.total_cost / 60
print(f"Set menu price at 70% margin: ${margin_price(plate, Decimal('0.70')):.2f}")
print()
top5 = sorted(analysis.items, key=lambda m: m.total_cost or Decimal(0), reverse=True)[
    :5
]
unit_w = max(len(mc.item.unit) for mc in top5)
for mc in top5:
    print(
        f"  {mc.item.name:16s} {mc.item.quantity:>9.1f} "
        f"{mc.item.unit:<{unit_w}s} ${mc.total_cost:.2f}"
    )
```

```
Event food cost: $450.69
Per guest:        $7.51
Set menu price at 70% margin: $25.04

  Salmon Fillet      10200.0 g      $224.40
  Olive Oil              2.0 gallon $69.76
  Asparagus           9000.0 g      $53.10
  Parmesan            1200.0 g      $26.40
  Croutons            2400.0 g      $16.80
```

The itemization is the prep order too: 10.2 kg of salmon, 9 kg of
asparagus, 6 kg of romaine, 12 kg of flour. Half your plate cost sits in
the salmon, so that is the line to negotiate or re-portion first.

## Dietary Restrictions at Service

Guests ask three questions at booking: what contains what, what is
vegan, and what is gluten-free. `detect_allergens` answers the first,
`detect_dietary_properties` the other two:

```python
from wright import (
    Recipe,
    RecipeComponent,
    Ingredient,
    detect_allergens,
    detect_dietary_properties,
    DEFAULT_DAIRY_KEYS,
    DEFAULT_GLUTEN_KEYS,
    DEFAULT_NON_VEGAN_KEYS,
)

spring_caesar = Recipe(
    name="Spring Caesar",
    components=[
        RecipeComponent(
            name="Plate",
            ingredients=[
                Ingredient(name="Romaine", quantity=100, unit="g"),
                Ingredient(name="Caesar Dressing", quantity=2, unit="tbsp"),
                Ingredient(name="Croutons", quantity=40, unit="g"),
                Ingredient(name="Parmesan", quantity=20, unit="g"),
            ],
        )
    ],
    servings=1,
)

seared_salmon = Recipe(
    name="Pan-Seared Salmon",
    components=[
        RecipeComponent(
            name="Plate",
            ingredients=[
                Ingredient(name="Salmon Fillet", quantity=170, unit="g"),
                Ingredient(name="Olive Oil", quantity=2, unit="tbsp"),
                Ingredient(name="Asparagus", quantity=150, unit="g"),
            ],
        )
    ],
    servings=1,
)

quinoa_bowl = Recipe(
    name="Quinoa Power Bowl",
    components=[
        RecipeComponent(
            name="Plate",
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

olive_oil_cake = Recipe(
    name="Olive Oil Cake",
    components=[
        RecipeComponent(
            name="Base",
            ingredients=[
                Ingredient(name="Flour", quantity=200, unit="g"),
                Ingredient(name="Sugar", quantity=150, unit="g"),
                Ingredient(name="Olive Oil", quantity=100, unit="ml"),
                Ingredient(name="Egg", quantity=3, unit="each"),
                Ingredient(name="Almond Milk", quantity=150, unit="ml"),
            ],
        )
    ],
    servings=8,
)

menu = [
    ("Spring Caesar", spring_caesar),
    ("Pan-Seared Salmon", seared_salmon),
    ("Quinoa Power Bowl", quinoa_bowl),
    ("Olive Oil Cake", olive_oil_cake),
]

allergy_map = {
    "milk": "Milk",
    "parmesan": "Milk",
    "wheat": "Wheat",
    "flour": "Wheat",
    "crouton": "Wheat",
    "egg": "Egg",
    "salmon": "Fish",
    "almond": "Tree Nuts",
}

# The built-in keyword lists cover common names ("cheese", "fish") but
# not every menu ingredient ("parmesan", "salmon"). Extend them with
# your own ingredient names, or a dish can pass as vegan that isn't.
vegan_keys = DEFAULT_NON_VEGAN_KEYS | {"parmesan", "salmon"}
dairy_keys = DEFAULT_DAIRY_KEYS | {"parmesan"}
gluten_keys = DEFAULT_GLUTEN_KEYS | {"crouton"}

vegan_friendly = []
for label, recipe in menu:
    contains = detect_allergens(recipe, allergy_map)
    badges = detect_dietary_properties(
        recipe,
        non_vegan_keys=vegan_keys,
        dairy_keys=dairy_keys,
        gluten_keys=gluten_keys,
    )
    print(
        f"{label}: {', '.join(contains) or 'no listed allergens'} | {', '.join(badges) or 'no badges'}"
    )
    if "VEGAN" in badges:
        vegan_friendly.append(label)
print(f"Vegan-guest options: {vegan_friendly}")
```

```
Spring Caesar: Milk, Wheat | no badges
Pan-Seared Salmon: Fish | DAIRY-FREE, GLUTEN-FREE
Quinoa Power Bowl: no listed allergens | VEGAN, GLUTEN-FREE
Olive Oil Cake: Egg, Milk, Tree Nuts, Wheat | no badges
Vegan-guest options: ['Quinoa Power Bowl']
```

Print this table with the menu, and the floor staff answers the three
questions without walking back to the kitchen. Badges are conservative
by construction: a dish earns VEGAN only when every non-byproduct
ingredient qualifies.

## Sourcing Swaps: Standard vs Organic

The same dish, two purchase catalogs. Swap standard suppliers for
organic ones and see exactly what it does to plate cost and menu price:

```python
from decimal import Decimal

from wright import (
    Recipe,
    RecipeComponent,
    Ingredient,
    Purchase,
    calculate_recipe_cost,
    margin_price,
)

seared_salmon = Recipe(
    name="Pan-Seared Salmon",
    components=[
        RecipeComponent(
            name="Plate",
            ingredients=[
                Ingredient(name="Salmon Fillet", quantity=170, unit="g"),
                Ingredient(name="Olive Oil", quantity=2, unit="tbsp"),
                Ingredient(name="Asparagus", quantity=150, unit="g"),
            ],
        )
    ],
    servings=1,
)

DENSITY = {"liquids": {"Olive Oil": 0.91}}
MENU_PRICE = Decimal("26.00")

standard = [
    Purchase(name="Salmon Fillet", quantity=2000, unit="g", price=Decimal("44.00")),
    Purchase(name="Olive Oil", quantity=1000, unit="ml", price=Decimal("8.99")),
    Purchase(name="Asparagus", quantity=1000, unit="g", price=Decimal("5.90")),
]
organic = [
    Purchase(name="Salmon Fillet", quantity=2000, unit="g", price=Decimal("59.00")),
    Purchase(name="Olive Oil", quantity=1000, unit="ml", price=Decimal("14.50")),
    Purchase(name="Asparagus", quantity=1000, unit="g", price=Decimal("7.40")),
]

std_cost = calculate_recipe_cost(
    seared_salmon, standard, density_data=DENSITY
).total_cost_range.midpoint
org_cost = calculate_recipe_cost(
    seared_salmon, organic, density_data=DENSITY
).total_cost_range.midpoint

print(f"Standard plate: ${std_cost:.2f}")
print(f"Organic plate:  ${org_cost:.2f} (+${org_cost - std_cost:.2f})")
print()
for label, cost in [("standard", std_cost), ("organic", org_cost)]:
    price = margin_price(cost, Decimal("0.70"))
    food_cost_pct = cost / MENU_PRICE * 100
    print(
        f"{label:9s} plate ${cost:.2f} -> price at 70% margin "
        f"${price:.2f} -> at ${MENU_PRICE:.0f} menu: food cost {food_cost_pct:.0f}%"
    )
```

```
Standard plate: $4.89
Organic plate:  $6.55 (+$1.66)

standard  plate $4.89 -> price at 70% margin $16.30 -> at $26 menu: food cost 19%
organic   plate $6.55 -> price at 70% margin $21.85 -> at $26 menu: food cost 25%
```

At a $26 menu price the organic swap stays inside a comfortable food
cost, so the decision is positioning, not arithmetic. Change the prices
to your supplier quotes and the same ten lines answer it for your
kitchen.

## Where to Go From Here

- Build a prep list generator on top of `generate_shopping_list`:
  the [production planning guide](core/planning.md) covers the full
  pipeline from `ProductionRun` to consolidated list
- Feed `Stock.use()` from your walk-in inventory database: the same
  deduction pattern is shown in the [Beyond Food guide](domains.md)
- Use `analyze_menu` to track food cost % week over week: the
  [food cost calculator](food-cost.md) guide covers the pricing math
- Wire `calculate_recipe_cost` into your menu engineering spreadsheet:
  [BOM cost analysis](bom-cost.md) shows cost-driver breakdowns for
  finding what to renegotiate

`wright` handles the math.  The application — ordering, scheduling, POS,
dashboards — is yours to build.
