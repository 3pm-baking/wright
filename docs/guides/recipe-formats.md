---
title: Recipe Formats - From Recipe to Printable Card
description: Turn a scaled recipe into a printable recipe card - render Typst markup with wright and compile it to PDF. wright is a Python library for recipe scaling and unit conversion.
---

# Recipe Formats - From Recipe to Printable Card

`wright` is a pure library: it computes, it never touches files. That is
what makes it safe to embed anywhere, and it is also why printing works
as a clean handoff. Wright renders the card as text; your process hands
that text to any Typst compiler and gets a PDF.

## Build the recipe

Recipes are pydantic models. The Caesar Salad from the
[restaurant guide](restaurant.md) carries what a card needs: components,
instructions, times, and a serving count.

```python
from wright import Ingredient, Recipe, RecipeComponent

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
        ),
    ],
    instructions=[
        "Toss the romaine with dressing until coated.",
        "Top with parmesan and croutons.",
    ],
    prep_time=10,
    servings=1,
)
```

## Scale it for the print run

A card for the counter is one thing; a card for a 60-cover banquet is
another. Scale with the multiplier operator before rendering, so the
card shows the quantities a cook actually measures:

```python
banquet_card = caesar_salad * 60

romaine = banquet_card.components[0].ingredients[0]
print(f"{romaine.name}: {romaine.quantity:g} {romaine.unit}")
```

Scaling is exact (see [recipe scaling](recipe-scaling.md)), so 2 tbsp of
dressing becomes 120 tbsp on the 60-cover card instead of a rounded
approximation.

## Render the card as Typst source

The render function is plain Python: walk the model, emit Typst
markup. It lives in your application, not in wright, so you can style
it however you like:

```python
def recipe_card_typst(recipe: Recipe) -> str:
    """Render a one-page recipe card as Typst markup."""
    lines = ["#set page(width: 12cm, margin: 1.5cm)", f"= {recipe.name}"]
    meta = []
    if recipe.servings:
        meta.append(f"Serves {recipe.servings}")
    if recipe.prep_time:
        meta.append(f"Prep {recipe.prep_time} min")
    if recipe.cook_time:
        meta.append(f"Cook {recipe.cook_time} min")
    if meta:
        lines.append(" · ".join(meta))
    for component in recipe.components:
        lines.append(f"== {component.name}")
        for ingredient in component.ingredients:
            lines.append(
                f"- {ingredient.name}: {ingredient.quantity:g} {ingredient.unit}"
            )
    if recipe.instructions:
        lines.append("== Instructions")
        lines.extend(f"{n}. {step}" for n, step in enumerate(recipe.instructions, 1))
    return "\n".join(lines)


source = recipe_card_typst(banquet_card)
print(source)
```

## Compile to PDF

The string is portable Typst. Hand it to `typst.compile()` (the
`typst` PyPI package) or save it and run the `typst` CLI:

```python
import typst

pdf_bytes = typst.compile(source.encode())
print(f"{len(pdf_bytes):,} bytes of PDF")
```

The `typst` package takes a file path as a string, so pass the markup as
`bytes` to compile from memory. The compiled card from this exact source is committed next to this
guide: [caesar-salad-card.pdf](../assets/caesar-salad-card.pdf). Quantities
render grams-first because the recipe stores metric units; if you want
imperial-first cards, convert ingredients with
`convert_ingredient_to_grams` and its inverse before rendering (see
[recipe scaling](recipe-scaling.md) for the density-driven conversion).

## Where the boundary sits

| Wright does | Your application does |
|-------------|----------------------|
| Recipe model, validation, scaling | Render functions for any format |
| Exact fractional quantities | Typst (or HTML, or LaTeX) source emission |
| Component structure for cards | File writes, font loading, PDF compilation |
| Pure string output, zero I/O | Whatever your print pipeline needs |

The same pattern scales up: a cookbook is the same render function per
recipe, concatenated into one Typst document with a table of contents,
then compiled once. The card above is the unit that composes.

## FAQ

### How do I turn a recipe into a printable card?

Build the recipe as a `Recipe` model, scale it to the print run, and
render it with a small function that returns Typst markup as a string.
Hand the string to a Typst compiler (`typst-py` or the `typst` CLI) for
the PDF. Wright itself never writes files, which keeps it embeddable
and dependency-free.

### Does wright compile the PDF itself?

No. Wright is a pure library with zero file I/O: rendering stops at the
Typst markup string. The compile step belongs to your application, via
`typst.compile()` or the `typst` CLI. That boundary is why wright can
be embedded in a web server, an agent, or a batch job without shipping
a rendering stack.

### Can this scale to a whole cookbook?

Yes. A cookbook is the same card render function applied per recipe,
concatenated into one Typst document with a table of contents, then
compiled once. Wright supplies the exact scaled quantities per serving
count; the document assembly stays in your code.
