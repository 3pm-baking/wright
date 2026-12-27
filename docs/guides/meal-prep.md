---
title: Meal Prep
description: A 5-day meal prep planner built on wright — define recipes, schedule your week, generate a consolidated grocery list, and compute daily macro totals.
---

# Meal Prep

A 5-day work-week planner — define recipes, schedule your week, and generate
a consolidated grocery list with daily macro totals.  All built on wright
primitives composed into a custom `plan_week()` function.

[`examples/meal_prep.py`](https://github.com/3pm-baking/wright/blob/e25becf/examples/meal_prep.py)
— full runnable script.

## Scenario

You cook **Sunday** and **Wednesday** evenings.  Breakfast alternates between
overnight oats and a green smoothie.  Lunch is a quinoa power bowl every day.
Dinner is grilled lemon chicken Mon–Wed, then a chickpea bowl Thu–Fri.

## 1. Define your recipes

Five recipes: two breakfasts, one lunch, two dinners.  Each is a single serving
— scale batch sizes in the schedule.

```python
from wright import Recipe, Ingredient, RecipeComponent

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
    prep_time=5,
    cook_time=0,
    servings=1,
)

lemon_chicken = Recipe(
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
                Ingredient(name="Sweet Potato", quantity=1, unit="each"),
            ],
        ),
    ],
    prep_time=10,
    cook_time=25,
    servings=1,
)

# ... green smoothie, quinoa power bowl, chickpea bowl
```

See the [full script](https://github.com/3pm-baking/wright/blob/e25becf/examples/meal_prep.py)
for all five.

## 2. Set your weekly schedule

A dict of weekday → list of `(recipe_name, quantity, slot)`:

```python
SCHEDULE = {
    "Monday": [
        ("Overnight Oats", 1, "breakfast"),
        ("Quinoa Power Bowl", 1, "lunch"),
        ("Grilled Lemon Chicken & Sweet Potato", 1, "dinner"),
    ],
    "Tuesday": [
        ("Green Smoothie", 1, "breakfast"),
        ("Quinoa Power Bowl", 1, "lunch"),
        ("Grilled Lemon Chicken & Sweet Potato", 1, "dinner"),
    ],
    "Wednesday": [
        ("Overnight Oats", 1, "breakfast"),
        ("Quinoa Power Bowl", 1, "lunch"),
        ("Grilled Lemon Chicken & Sweet Potato", 1, "dinner"),
    ],
    "Thursday": [
        ("Overnight Oats", 1, "breakfast"),
        ("Quinoa Power Bowl", 1, "lunch"),
        ("Quinoa Chickpea Bowl", 1, "dinner"),
    ],
    "Friday": [
        ("Green Smoothie", 1, "breakfast"),
        ("Quinoa Power Bowl", 1, "lunch"),
        ("Quinoa Chickpea Bowl", 1, "dinner"),
    ],
}
```

## 3. Build `plan_week()` — compose wright primitives

No new library code.  Everything delegates to wright:

- **Cook sessions** — aggregate Mon–Wed and Thu–Fri into two `ProductionRun` objects.
- **Grocery list** — combine both sessions into a single `generate_shopping_list()` call
  (you buy everything Sunday morning).
- **Macros** — `calculate_recipe_macros()` per recipe, then sum per day.

```python
from collections import defaultdict
from datetime import date
from wright import (
    ProductionItem,
    ProductionRun,
    MacroPerServing,
    generate_shopping_list,
    calculate_recipe_macros,
)


def plan_week(schedule, recipes):
    sun_items, wed_items = defaultdict(float), defaultdict(float)
    for day, meals in schedule.items():
        target = sun_items if day in ("Monday", "Tuesday", "Wednesday") else wed_items
        for name, qty, _slot in meals:
            target[name] += qty

    # Two cook sessions
    sun_run = ProductionRun(
        date=date(2026, 6, 15),
        production=[
            ProductionItem(assembly=n, quantity=q) for n, q in sorted(sun_items.items())
        ],
        target_dates=[date(2026, 6, 15), date(2026, 6, 17)],
    )
    wed_run = ProductionRun(
        date=date(2026, 6, 17),
        production=[
            ProductionItem(assembly=n, quantity=q) for n, q in sorted(wed_items.items())
        ],
        target_dates=[date(2026, 6, 17), date(2026, 6, 19)],
    )

    # Single grocery list — buy everything Sunday
    all_qty = defaultdict(float, sun_items)
    for k, v in wed_items.items():
        all_qty[k] += v
    combined = ProductionRun(
        date=date(2026, 6, 15),
        production=[
            ProductionItem(assembly=n, quantity=q) for n, q in sorted(all_qty.items())
        ],
        target_dates=[date(2026, 6, d) for d in range(15, 20)],
    )
    shopping = generate_shopping_list(combined, recipes)

    # Per-recipe macros (uses a nutrition lookup callback)
    recipe_macros = {
        name: calculate_recipe_macros(
            recipes[name],
            ingredient_nutrition_lookup=my_nutrition_lookup,
            density_data=my_density_data,
        )
        for name in sorted(all_qty.keys())
    }

    # Daily macros — MacroPerServing supports + and * for clean aggregation
    daily = {}
    for day, meals in schedule.items():
        daily[day] = sum(
            (recipe_macros[name].total * qty for name, qty, _ in meals),
            start=MacroPerServing.zero(),
        )

    return {
        "sessions": [("Sunday (Mon–Wed)", sun_run), ("Wednesday (Thu–Fri)", wed_run)],
        "shopping": shopping,
        "daily_macros": daily,
        "per_recipe": recipe_macros,
    }
```

## 4. Output

Run `plan_week(SCHEDULE, RECIPES)` and display:

```
Weekly Meal Plan
────────────────────────────────────────────────────────────────────
  Sunday (Mon–Wed)
    1× Green Smoothie, 3× Grilled Lemon Chicken, 2× Overnight Oats, 3× Quinoa Power Bowl
  Wednesday (Thu–Fri)
    1× Green Smoothie, 1× Overnight Oats, 2× Quinoa Chickpea Bowl, 2× Quinoa Power Bowl

  Grocery List (buy Sunday morning)
   Dairy & Eggs  ────────────────────   Meat  ───────
    Greek Yogurt           300 g         Chicken Breast    600 g
    Almond Milk         28.4 floz
                                        Produce  ────
   Dry Goods  ──────────────────────    Banana           2 each
    Protein Powder          30 g         Spinach         2 quart
    Salt                  2.2 tbsp       Garlic          8 clove
                                        Sweet Potato   13 each
   Pantry  ────────────────────────
    Honey                   3 tbsp       ... etc ...
    Lemon Juice            15 tbsp

  Daily Macros
            Protein  Carbs   Fat   Fiber   Kcal
   Monday     119g    203g    93g    27g   2112
   Tuesday    127g    149g    90g    20g   1900
   Wednesday  119g    203g    93g    27g   2112
   Thursday    95g    341g   101g    56g   2616
   Friday     102g    288g    98g    49g   2405

  Per Recipe
   Recipe                            serves  protein   kcal  slot
   Overnight Oats                         1      19g    387  breakfast
   Quinoa Power Bowl                      1      38g   1274  lunch
   Grilled Lemon Chicken                  1      62g    451  dinner
   Green Smoothie                         1      27g    176  breakfast
   Quinoa Chickpea Bowl                   1      38g    956  dinner
```

## What you get

- **Two cook sessions** scheduled for Sunday and Wednesday.
- **One grocery trip** — consolidated shopping list grouped by store aisle
  (`DEFAULT_CATEGORY_RULES`).
- **Daily macro breakdown** — protein, carbs, fat, fiber, and calories per day.
- **Per-recipe reference** — macros and serving count for each recipe.

## Making it your own

- **Swap recipes** — replace any recipe in the schedule dict.
- **Swap an ingredient** — substitute an item across every recipe before
  planning with `recipe.swap("Almond Milk", "Oat Milk")`
  (case-insensitive exact name matching; see
  [Swap](agents.md#swap-per-ingredient-substitution-deterministic-no-llm-no-network)).
- **Change batch sizes** — adjust the quantity per meal (e.g. `("Overnight Oats", 2, "breakfast")`).
- **Add more cook days** — extend the `mon_to_wed` set to three or four cook sessions.
- **Add costs** — pipe the shopping list through `calculate_shopping_list_cost()` to get
  per-item and total costs; see
  [Food Cost Calculator](food-cost.md) for a full worked example with
  per-serving and per-day numbers.
- **Custom categories** — pass your own `CategoryRule` list to `group_shopping_items()`
  for a store layout that matches where you shop.
- **Different nutrition sources** — swap the inline lookup table for
  `load_nutrition_registry("nutrients.yaml")` or a USDA API callback.

## How it fits together

```
schedule dict                 recipes dict
     │                              │
     └────────── plan_week() ───────┘
                    │
         ┌─────────┼─────────┐
         ▼         ▼         ▼
   ProductionRun   macros    shopping
  (2 cook sessions)          list
         │                    │
         ▼                    ▼
   daily macros      grouped by aisle
  (MacroPerServing)  (IngredientGroup[])
```

No new framework.  `plan_week()` is ~80 lines of pure composition on top of wright.
Copy it, tweak it, make it yours.

## The grocery list only? Use the CLI

If you want the consolidated grocery list without the macro machinery, skip
the script and use `wright-core plan`. It models the same shape — one
ProductionRun per cook night, merged, one shopping list — straight from a
spec file:

```yaml
# week-runs.yaml
- date: "2026-12-28"           # Sunday batch session
  target_dates: ["2026-12-28", "2026-12-30"]
  production:
  - assembly: "Grilled Lemon Chicken"
    quantity: 3
  - assembly: "Overnight Oats"
    quantity: 3
- date: "2026-12-30"
  target_dates: ["2026-12-30", "2027-01-01"]
  production:
  - assembly: "Quinoa Power Bowl"
    quantity: 2
```

```bash
wright-core plan week-runs.yaml recipes/            # plan doc on stdout
wright-core plan week-runs.yaml recipes/ --format json   # for further chaining
```

Assemblies are matched by recipe name, multiple runs merge into one list, and
the plan document (per-run table + grouped list) lands on stdout. Reach for
`plan_week()` when you also want daily macros; reach for `plan` when the
schedule file is the source of truth.
## Pantry clean-out

January's cheapest groceries are the ones already in your kitchen. Wright
models what you have as a `Stock`, and every pantry question reduces to the
same move: build the shopping list, deduct the stock, read the deficit.

Say what you have (the "I have this, this, and this" list):

```python
from wright import Stock, SupplyItem

pantry = Stock([
    SupplyItem(name="Quinoa", quantity=400, unit="g"),
    SupplyItem(name="Chickpeas", quantity=800, unit="g"),
    SupplyItem(name="Spinach", quantity=200, unit="g"),
    SupplyItem(name="Olive Oil", quantity=500, unit="ml"),
    SupplyItem(name="Lemon Juice", quantity=6, unit="tbsp"),
])
print(pantry)
```

```
Stock({Quinoa=400.0g, Chickpeas=800.0g, Spinach=200.0g, Olive Oil=500.0ml, Lemon Juice=6.0tbsp})
```

Two recipes you are eyeing, plus two helpers that make the questions one-liners:

```python
from datetime import date
from wright import (
    Recipe,
    RecipeComponent,
    Ingredient,
    ProductionItem,
    ProductionRun,
    generate_shopping_list,
)

quinoa_bowl = Recipe(
    name="Quinoa Bowl",
    components=[
        RecipeComponent(
            name="Bowl",
            servings=1,
            ingredients=[
                Ingredient(name="Quinoa", quantity=100, unit="g"),
                Ingredient(name="Chickpeas", quantity=120, unit="g"),
                Ingredient(name="Spinach", quantity=50, unit="g"),
                Ingredient(name="Olive Oil", quantity=2, unit="tbsp"),
                Ingredient(name="Lemon Juice", quantity=1, unit="tbsp"),
            ],
        )
    ],
)

pizza = Recipe(
    name="Pizza",
    components=[
        RecipeComponent(
            name="Dough",
            servings=1,
            ingredients=[
                Ingredient(name="Flour", quantity=300, unit="g"),
                Ingredient(name="Olive Oil", quantity=2, unit="tbsp"),
            ],
        )
    ],
)


def run_for(*recipes, qty=1):
    """One cook session making these recipes."""
    return ProductionRun(
        date=date(2026, 1, 3),
        production=[ProductionItem(assembly=r.name, quantity=qty) for r in recipes],
        target_dates=[date(2026, 1, 3)],
    )


def deficit_of(*recipes, qty=1):
    """Build the list, deduct the pantry, return what is still missing."""
    shopping = generate_shopping_list(run_for(*recipes, qty=qty), recipes)
    _, deficit = pantry.use(shopping.all_items)
    return deficit
```

**What can I make?** Check each recipe in isolation:

```python
for recipe in (quinoa_bowl, pizza):
    missing = deficit_of(recipe)
    if not missing:
        print(f"{recipe.name}: everything is in the pantry")
    else:
        need = ", ".join(f"{i.quantity:g} {i.unit} {i.name}" for i in missing)
        print(f"{recipe.name}: need {need}")
```

```
Quinoa Bowl: everything is in the pantry
Pizza: need 300 g Flour
```

**If I make this and this, what else would I need?** One merged cook session,
one deduction:

```python
missing = deficit_of(quinoa_bowl, pizza)
need = ", ".join(f"{i.quantity:g} {i.unit} {i.name}" for i in missing)
print(f"Making both, shop for: {need}")
```

```
Making both, shop for: 300 g Flour
```

**How little can I get away with?** The deficit list is already the answer:
exact quantities, not package sizes. Buy exactly what the recipes need and
nothing more:

```python
names = ", ".join(i.name for i in missing)
qty_need = ", ".join(f"{i.quantity:g} {i.unit} {i.name}" for i in missing)
print(f"Minimal trip: {len(missing)} item ({names})")
print(f"Buy exactly: {qty_need}")
```

```
Minimal trip: 1 item (Flour)
Buy exactly: 300 g Flour
```

And the same deduction loop answers **how many servings the pantry covers**
before something runs out:

```python
for qty in range(1, 10):
    missing = deficit_of(quinoa_bowl, qty=qty)
    if missing:
        need = ", ".join(f"{i.quantity:g} {i.unit} {i.name}" for i in missing)
        print(f"Pantry covers {qty - 1} servings; serving {qty} needs {need}")
        break
```

```
Pantry covers 4 servings; serving 5 needs 100 g Quinoa, 50 g Spinach
```

Stock matching is by exact name (use the same normalization you use
everywhere else, e.g. `--aliases` in the CLI). Volume units convert natively,
so a `500 ml` bottle covers the `2 tbsp` a batch needs. When your stock is in
grams and the recipe wants a volume, wright bridges the gap with density data
you bring yourself. Leave the bridge out and the item quietly shows up in
every deficit, so check the deficit list before you trust it:

```python
oil_pantry = Stock([SupplyItem(name="Olive Oil", quantity=300, unit="g")])
density = {"liquids": {"olive oil": 0.91}}  # g per ml, your data

shopping = generate_shopping_list(run_for(pizza), [pizza])
_, plain = oil_pantry.use(shopping.all_items)
print("without density:", [f"{i.quantity:g} {i.unit} {i.name}" for i in plain])

_, bridged = oil_pantry.use(shopping.all_items, density_data=density)
print("with density:   ", [f"{i.quantity:g} {i.unit} {i.name}" for i in bridged])
```

```
without density: ['300 g Flour', '2 tbsp Olive Oil']
with density:    ['300 g Flour']
```

To price the trip instead of just sizing it, pipe the deficit through
[Food Cost Calculator](food-cost.md).
