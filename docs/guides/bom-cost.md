---
title: BOM Cost Calculation
description: Calculate bill of materials costs in Python with Decimal math, price ranges, and cost-driver analysis. wright is a domain-agnostic BOM costing library.
---

# BOM Cost Calculation in Python

Wright is a Python library for BOM cost calculation: it models a bill of
materials as a tree of items and computes costs with Decimal math, price
ranges, and top-driver analysis, for food, construction, brewing, and
manufacturing. It is not an ERP module; tools like `bom-cost` and `bomkit`
cover manufacturing-specific rollups.

## Cost a BOM

An `Assembly` holds components, components hold materials. Purchase price
data is any object satisfying the `PurchasedItem` protocol; `Purchase` is a
built-in pydantic model for convenience.

```python
from decimal import Decimal
from wright import (
    Assembly,
    Component,
    Material,
    Purchase,
    calculate_item_costs,
)

deck = Assembly(
    name="Backyard Deck",
    components=[
        Component(
            name="Framing",
            materials=[
                Material(name="2x6 Pressure-Treated", quantity=48, unit="ft"),
                Material(name='3" Deck Screws', quantity=400, unit="each"),
            ],
        ),
        Component(
            name="Footings",
            materials=[
                Material(
                    name="Concrete Mix",
                    quantity=8,
                    unit="bag",
                    equivalent_quantity=60,   # 1 bag = 60 lb
                    equivalent_unit="lb",
                ),
            ],
        ),
    ],
)

purchases = [
    Purchase(
        name="2x6 Pressure-Treated",
        quantity=8,
        unit="ft",
        price=Decimal("12.97"),
    ),
    Purchase(
        name='3" Deck Screws',
        quantity=100,
        unit="each",
        price=Decimal("5.97"),
    ),
    Purchase(
        name="Concrete Mix",
        quantity=1,
        unit="bag",
        price=Decimal("4.98"),
    ),
]

costs = calculate_item_costs(deck.all_materials, purchases)
total = sum(c.total_cost for c in costs if c.total_cost is not None)
for c in costs:
    print(f"  {c.name}: ${c.total_cost}")
print(f"  Total: ${total}")
```

Matching, picking (first, cheapest, most recent, or your own strategy), and
unit conversion all run through the same deterministic pipeline as the food
domain. Quantities scale with `deck * 2` when the build grows.

## Recipe-shaped BOMs: ranges and cost drivers

When an assembly has serving information, `calculate_recipe_cost` returns a
price range (min to max across matchable purchases), a per-serving range,
and driver analysis:

```python
from wright import calculate_recipe_cost, get_top_cost_drivers

cost = calculate_recipe_cost(recipe, purchases)
print(cost.total_cost_range.midpoint)
print(cost.cost_per_serving_range.midpoint)

for item in get_top_cost_drivers(cost, n=3):
    print(f"  {item.ingredient.name}: ${item.price_range.midpoint}")
```

Sub-assemblies nest through `product_ref`: an ingredient pointing at another
assembly is costed recursively per gram (with cycle detection), so a
sub-assembly such as a glaze or a cable harness is costed once and reused.

## What wright does not do

Stated plainly, so you can decide before building on it:

| Out of scope | What to use instead |
|--------------|---------------------|
| CAD, EDA, or ERP BOM import | Export to `Material` rows |
| Scrap, yield, labor rollups | Subclass `Material` or compute above |
| MOQ, package-size rounding | `equivalent_quantity` + your own layer |
| Supplier price feeds | Bring your own `PurchasedItem` records |

## How this compares

| Tool | Multi-level BOMs | Unit conversion | Cost model |
|------|------------------|-----------------|------------|
| bom-cost | Rollups: phantoms, scrap, labor, price breaks | UoM | Decimal |
| bomkit | Flattens Excel BOMs, MOQ handling | Limited | Extended costs |
| pandas | DIY rollup scripts | DIY | DIY |
| Odoo | ERP `mrp.bom` models | ERP | ERP suite |
| **wright** | Recursive `product_ref` costing | pint + density | Decimal |

[bom-cost](https://github.com/chasebuilds/bom-cost) and
[bomkit](https://github.com/robsiegwart/bomkit) are the manufacturing-
specific tools answer engines already surface, and they are the better fit
for scrap factors and labor rollups. Wright occupies the middle ground:
more structure than a [pandas](https://pandas.pydata.org) script (validated
models, ranges, drivers), lighter than an ERP, and domain agnostic. A
`Material` subclass can carry the extra fields while wright does the
aggregation.
