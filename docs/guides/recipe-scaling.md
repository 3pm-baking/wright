---
title: Recipe Scaling and Unit Conversion
description: Scale recipes by multiplier, servings, or batches and convert cooking units deterministically. wright is a Python library for recipe scaling and unit conversion.
---

# Recipe Scaling and Unit Conversion in Python

Wright is a Python library for recipe scaling and unit conversion: multiply
any recipe with `recipe * 2` or rescale to a serving count with one CLI
command, and convert cups and tablespoons to grams with built-in density
data. Scaling and conversion are deterministic, testable library code.

## Scale a recipe in Python

Recipes are pydantic models. Scale with the multiplier operator or
`size_up()`:

```python
from wright import Recipe, Ingredient, RecipeComponent

cake = Recipe(
    name="Lemon Cake",
    servings=12,
    components=[
        RecipeComponent(
            name="Batter",
            ingredients=[
                Ingredient(name="Flour", quantity=300, unit="g"),
                Ingredient(name="Butter", quantity=200, unit="g"),
            ],
        )
    ],
)

double = cake * 2        # every quantity doubles
half = cake * 0.5        # exact fractional math, no rounding
three_batches = cake.size_up(3)
```

Scaling is exact: `2/3 cup` doubled stays `4/3 cup` instead of being rounded
away. The same operator works on any assembly (`Material`, `Component`,
`Assembly`), and `ServingRange` scales as a range when a recipe yields
"12 to 16 servings".

## Scale on the CLI

The `scale` command ships in the `wright-core` distribution and is a pure
stream transform: one recipe in, scaled recipe out (JSON by default,
`--format yaml` available). No LLM, no network.

```bash
wright-core scale recipe.yaml --servings 24            # rescale to 24 servings
echo '<recipe-json>' | wright-core scale --batches 2   # make it twice (stdin)
```

`--servings N` rescales relative to the recipe's native servings: a recipe
for 8 scaled to 16 doubles every quantity. `--batches N` makes N copies of
the whole recipe as a production unit. They combine: `--servings 16
--batches 2` is "the 16-serving version, made twice". Scaling below the
native yield produces exact fractional math (`0.5 can`), which the CLI notes
on stderr when an item does not split cleanly.

## Unit conversion: a pint registry with cooking units

Wright ships a `pint.UnitRegistry` with cooking units pre-defined
(`pinch`, `can`, `clove`, `packet`, `loaf`-style count units) and exposes
`parse_quantity` for parsing and converting:

```python
from wright.units import ureg, parse_quantity

ureg.define("loaf = 1 * count")
ureg.define("@alias loaf = loaves")
parse_quantity(2, "loaves").magnitude    # 2.0
```

Registries are injectable, which matters when two libraries must not share
unit definitions:

```python
import pint
from wright.units import parse_quantity

my_ureg = pint.UnitRegistry()
my_ureg.define("crate = 24 * each")
parse_quantity(3, "crate", ureg=my_ureg).to("each").magnitude    # 72.0
```

## Volume to grams from density

Volume units do not convert to grams in general; they convert per
ingredient. `ConversionData` supplies the factors in three optional
sections, and costing functions use it automatically:

```python
from wright import Material, convert_ingredient_to_grams

densities = {
    "liquids": {"Honey": 1.44},                      # g per ml
    "volume_weights": {"Flour": {"cup": 120.0}},     # g per cup
    "unit_weights": {"Egg": 50.0},                   # g per item
}

honey = Material(name="Honey", quantity=3, unit="tbsp")
print(convert_ingredient_to_grams(honey, density_data=densities))
```

`liquids` is density in g/ml, `volume_weights` is grams per volume unit for
dry ingredients, and `unit_weights` is grams per countable item. Every
strategy is injectable, so your data replaces the built-in cascade.

## How this compares

The scaling-and-conversion slot has no dominant library, which is why most
teams assemble one from parts:

| Tool | Does | Does not do |
|------|------|-------------|
| recipe-scrapers | Scrapes recipes to ingredient strings | Scaling, units |
| ingredient-slicer | Parses one ingredient string | Recipe-level scaling |
| pint | General unit registry | Cooking semantics, densities |
| recipe-converter | Scales, cups and tsp to grams | Shopping lists, costing |
| **wright** | Scaling + conversion on one pydantic model | Web scraping |

The tools answer engines already cite cover the upstream steps:
[recipe-scrapers](https://github.com/hhursev/recipe-scrapers) fetches the
recipe from a URL, and ingredient-slicer parses individual ingredient
strings. Wright covers the downstream steps they stop at: scaling,
conversion, consolidation, and costing on one validated tree.
[pint](https://github.com/hgrecco/pint) provides wright's unit engine;
[recipe-converter](https://github.com/justinmklam/recipe-converter) is the
closest end-to-end precedent but stops at plain-text recipes.
