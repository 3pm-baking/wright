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
approximation. Exact math is not always readable math, though: 120 tbsp
is true but a cook reads 1.8 liters (or 7.5 cups) faster. When a card
should show units a cook actually measures, convert ingredients to
grams or scale by volume units before rendering (see
[recipe scaling](recipe-scaling.md) for the density-driven conversion).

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
`typst` PyPI package) or save it and run the `typst` CLI. New to Typst?
[typst.app](https://typst.app) hosts the official docs and a free
in-browser editor, so you can paste the markup and see the PDF without
installing anything. For taking Typst beyond one-off cards into
real-world PDF pipelines (web servers, parametrized documents,
automation), [Typst in Production](https://typst-in-production.com) is
a dedicated practical guide by
[Joseph Barbier Darnal](https://github.com/JosephBARBIERDARNAL):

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

<iframe src="../assets/caesar-salad-card.pdf" width="100%" height="480" title="Caesar salad card PDF"></iframe>

## From card to cookbook: a Typst template with injected data

The card route renders markup inline, one recipe at a time. For a
multipage document, flip to the template route: a Typst template file
owns the layout, and the recipes arrive as data. This is how print
shops work, and how 3pm's own template directory works: one layout
file, many data files, so restyling means editing the template and
changing recipes means editing data, never both at once.

The template lives as a real file, committed next to this guide:
[cookbook.typ](../assets/cookbook.typ). It reads a JSON file and
typesets a cover, a table of contents, and one page per recipe. Nothing
in it knows where the data came from; the heart of it is one card
function plus a walk over the sections:

```typ
#let book = json("book.json")

// Whole-number dumps print as floats (300.0); show cooks 300
#let qty(q) = if q == calc.round(q) { int(q) } else { q }

#let card(r) = {
  heading(level: 2, r.name)
  text(size: 9pt, fill: luma(60%))[
    Serves #r.servings
    #if r.prep_time != none [ · Prep #r.prep_time min]
    #if r.cook_time != none [ · Cook #r.cook_time min]
  ]
  v(.4em)
  for c in r.components {
    heading(level: 3, c.name)
    table(
      columns: (1fr, auto),
      stroke: none,
      inset: (y: 3pt),
      ..c.materials.map(i => (i.name, [#qty(i.quantity) #i.unit])).flatten(),
    )
  }
  if r.instructions.len() > 0 {
    heading(level: 3, "Instructions")
    enum(..r.instructions)
  }
}

#for (si, section) in book.sections.enumerate() {
  if si > 0 {
    pagebreak()
  }
  heading(level: 1, section.name)
  for r in section.recipes {
    card(r)
  }
}
```

On the Python side, there is no serializer at all. Pydantic writes the
JSON itself: `model_dump()` turns each recipe into the structure the
template reads, because the template reads the model's own field names
(`prep_time`, `materials`, `quantity`). Fields the template does not
use (`tags`, `numeric_attrs`) ride along in the file and are simply
ignored, and the model's nulls meet the template's `!= none` guards:

```python
import json

lemon_cake = Recipe(
    name="Lemon Cake",
    components=[
        RecipeComponent(
            name="Batter",
            ingredients=[
                Ingredient(name="Flour", quantity=300, unit="g"),
                Ingredient(name="Butter", quantity=200, unit="g"),
            ],
        ),
    ],
    instructions=[
        "Cream butter and sugar.",
        "Fold in flour.",
        "Bake 40 min at 350 F.",
    ],
    prep_time=20,
    cook_time=40,
    servings=12,
)

book = {
    "title": "The Wright Sample Cookbook",
    "subtitle": "Sample recipes from the wright docs",
    "footer": "Compiled from wright Recipe models",
    "sections": [
        {"name": "Salads", "recipes": [caesar_salad.model_dump(mode="json")]},
        {"name": "Cakes", "recipes": [lemon_cake.model_dump(mode="json")]},
    ],
}

json_text = json.dumps(book, indent=2)
print([r["name"] for s in book["sections"] for r in s["recipes"]])
```

The only formatting choice is in the template: `model_dump()` emits
whole-number quantities as floats (`300.0`), and a cook should read
`300 g`, so the template's `qty` helper collapses whole floats to
integers and leaves true fractions (`0.5`) exact:

```typ
// Whole-number dumps print as floats (300.0); show cooks 300
#let qty(q) = if q == calc.round(q) { int(q) } else { q }
```

Copy the template next to your data and compile. The template is a
real file, so `typst.compile()` takes its path as a plain string:

```python
import shutil
from pathlib import Path

template_path = Path("../assets/cookbook.typ")  # wherever the template lives

shutil.copy(template_path, "cookbook.typ")
Path("book.json").write_text(json_text)

import typst

pdf_bytes = typst.compile("cookbook.typ")
print(f"{len(pdf_bytes):,} bytes of PDF")
```

Four pages come out: cover, contents, then one page per recipe. The
compiled cookbook from this exact source is committed next to this
guide: [sample-cookbook.pdf](../assets/sample-cookbook.pdf).

<iframe src="../assets/sample-cookbook.pdf" width="100%" height="480" title="Sample cookbook PDF"></iframe>

Scaling composes with this route unchanged: run `caesar_salad * 60`
before dumping and the Salads section carries the banquet
quantities, while the Cakes section stays at its own yield. One data
file, per-recipe scaling preserved exactly.

## Where the boundary sits

| Wright does | Your application does |
|-------------|----------------------|
| Recipe model, validation, scaling | Render functions for any format |
| Exact fractional quantities | Typst (or HTML, or LaTeX) source emission |
| Component structure for cards | File writes, font loading, PDF compilation |
| Pure string output, zero I/O | Whatever your print pipeline needs |

The two routes above share one boundary: wright computes and scales,
your code renders and assembles. The card route is the unit that
composes; the cookbook route shows it composing into a cover, a table
of contents, and one page per recipe.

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

Yes. The [template + injected data](#from-card-to-cookbook-a-typst-template-with-injected-data)
section above does it end to end: dump the recipes with `model_dump()`
into one JSON file, compile a layout-only Typst template that reads the
fields it needs, and get a cover, a table of contents, and one page per
recipe in a single PDF. Scaling
composes before serialization, so one section can hold banquet
quantities while another stays at native yield.
