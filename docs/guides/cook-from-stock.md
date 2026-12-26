# Cook From What You Have

The most common kitchen question isn't "what should I buy." It's
"what can I make with what's already here." This guide shows the
pattern: a spoken or typed read-off of what's on hand, matched against
your recipe collection, in two phases.

- **Phase 1: what can we make?** Name-level matching. A read-off
  ("eggs, lots of veggies, wraps, no yogurt or milk") has no units,
  so matching compares *canonical names* only.
- **Phase 2: what do we still need to buy?** Quantity-level deduction
  with `Stock.use()`, which needs real quantities and compatible
  units on both sides.

Wright ships the phase-2 primitive (`Stock`, `SupplyItem`,
`Stock.use()`). Phase 1 is a handful of lines on top of the schema.
This guide shows both, plus the rules that bite.

## The example

Six ordinary recipes, built as wright `Recipe` objects. Two helpers
keep the definitions readable:

```python
from wright import Ingredient, Recipe, RecipeComponent


def recipe(
    name: str,
    components: list[tuple[str, list[Ingredient]]],
) -> Recipe:
    """Build a Recipe from (component-name, ingredients) pairs."""
    return Recipe(name=name, components=[
        RecipeComponent(name=cname, ingredients=items)
        for cname, items in components
    ])


def ing(name: str, quantity: float, unit: str) -> Ingredient:
    """One ingredient line, in shorthand."""
    return Ingredient(name=name, quantity=quantity, unit=unit)
```

Cooked rice is not an ingredient; it is a small recipe of its own
(rice plus water, with a yield). Wright models that directly: define
the batch once as a sub-recipe, then reference it by name from every
dish that uses it. No dish repeats the cooking step:

```python
steamed_rice: Recipe = recipe(
    "Steamed Rice",
    [("Batch", [ing("White Rice", 400, "g"), ing("Water", 500, "ml")])],
)
steamed_rice.servings = None  # not portioned as a dish
steamed_rice.net_weight_grams = 900  # yield after cooking


def rice(quantity: float) -> Ingredient:
    """Ingredient line that recurses into the Steamed Rice sub-recipe."""
    return Ingredient(
        name="Steamed Rice", quantity=quantity, unit="cup",
        product_ref="Steamed Rice",
    )
```

The recipes themselves are plain data, with `rice(...)` lines where a
dish needs cooked rice. Expand them if you want to follow along line
by line:

??? example "The six recipe definitions"

    ```python
    recipes = [
        recipe("Veggie Fried Rice", [
            ("Rice", [
                rice(3),
                ing("Vegetable Oil", 2, "tbsp"),
                ing("Garlic", 2, "clove"),
                ing("Frozen Peas", 1, "cup"),
            ]),
            ("Finish", [
                ing("Egg", 2, "each"),
                ing("Soy Sauce", 2, "tbsp"),
                ing("Sesame Oil", 1, "tsp"),
                ing("Scallions", 2, "each"),
            ]),
        ]),
        recipe("Red Lentil Soup", [
            ("Soup", [
                ing("Red Lentils", 1, "cup"),
                ing("Onion", 1, "each"),
                ing("Garlic", 3, "clove"),
                ing("Curry Powder", 1, "tbsp"),
                ing("Olive Oil", 2, "tbsp"),
                ing("Vegetable Broth", 6, "cup"),
            ]),
        ]),
        recipe("Breakfast Burritos", [
            ("Filling", [
                ing("Egg", 6, "each"),
                ing("Potato", 2, "each"),
                ing("Cheddar Cheese", 100, "g"),
                ing("Salsa", 0.5, "cup"),
            ]),
            ("Assembly", [ing("Flour Tortillas", 4, "each")]),
        ]),
        recipe("Chicken and Rice Soup", [
            ("Soup", [
                ing("Chicken Thighs", 500, "g"),
                ing("White Rice", 1, "cup"),
                ing("Onion", 1, "each"),
                ing("Garlic", 4, "clove"),
                ing("Kale", 1, "bunch"),
                ing("Chicken Broth", 8, "cup"),
            ]),
        ]),
        recipe("Beef Bulgogi Bowl", [
            ("Beef", [
                ing("Ground Beef", 450, "g"),
                ing("Soy Sauce", 4, "tbsp"),
                ing("Brown Sugar", 2, "tbsp"),
                ing("Sesame Oil", 1, "tbsp"),
                ing("Mirin", 2, "tbsp"),
                ing("Garlic", 4, "clove"),
                ing("Toasted Sesame Seeds", 1, "tbsp"),
            ]),
            ("Assembly", [
                rice(2),
                ing("Scallions", 3, "each"),
            ]),
        ]),
        recipe("Yogurt Parfait", [
            ("Parfait", [
                ing("Greek Yogurt", 400, "g"),
                ing("Berries", 1, "cup"),
                ing("Honey", 2, "tbsp"),
                ing("Rolled Oats", 0.5, "cup"),
            ]),
        ]),
    ]
    ```

These six span what a real collection looks like: two vegetarian
dishes, two that need fresh protein, one breakfast, and one dessert.
Two of them share the steamed rice batch through `product_ref`: the
component is defined once and referenced by name, the way a real
kitchen makes rice once and uses it twice. Notice too what phase 1
sees: `all_ingredients` returns the ingredient lines as written, so
the matcher sees `Steamed Rice` by name; it does not silently expand
the sub-recipe's own rice and water. They could just as easily come
from JSON, YAML, or a database.

The fridge, read off out loud: *eggs, lots of veggies, tortillas, but
no yogurt or milk.* Dinner for two tonight. (A batch of steamed rice
in the fridge counts as rice; the read-off below has it in the
staples tier.)

## Phase 1: match recipes against the read-off

A spoken read-off has no units. "Some garlic" is not 3 cloves, and
"a lot of veggies" is not 4 heads of broccoli. So phase 1 compares
canonical names only: everything is lowercased and trimmed, then each
recipe's ingredient names are checked against what you have.

The inventory data, exactly as spoken (the `None` quantities mean
"some, enough for one recipe"):

??? example "The read-off and staples dicts"

    ```python
    TOLERANCE = 2  # missing items we're still willing to shop for

    FRIDGE = {
        "egg": (12, "each"),
        "flour tortillas": (8, "each"),
        "baby spinach": (None, "bag"),
        "carrot": (None, "each"),
        "cucumber": (None, "each"),
        "cherry tomatoes": (None, "box"),
        "onion": (None, "each"),
        "garlic": (None, "head"),
        "scallions": (None, "bunch"),
        "potato": (None, "each"),
    }
    OUT = {"yogurt", "milk", "cream"}  # from the read-off

    # Pantry/freezer assumed on hand, same shape: the staples tier.
    STAPLES = {
        "steamed rice": (None, "cup"),
        "white rice": (None, "cup"),
        "red lentils": (None, "cup"),
        "olive oil": (None, "ml"),
        "vegetable oil": (None, "ml"),
        "sesame oil": (None, "ml"),
        "soy sauce": (None, "ml"),
        "brown sugar": (None, "g"),
        "curry powder": (None, "tbsp"),
        "honey": (None, "tbsp"),
        "rolled oats": (None, "cup"),
        "frozen peas": (None, "cup"),
        "chicken broth": (None, "cup"),
        "vegetable broth": (None, "cup"),
    }
    ```

With the inventory in hand, the matcher is small. Each recipe lands
in one of four bands. Recipes that need something you don't eat are
excluded outright, before scoring, so they never show up as a
near-miss. Everything else is scored by how many names are missing,
and the tolerance line separates "tonight" from "makeable with a
small shop":

```python
def canonical(name: str) -> str:
    """Canonical form for matching: trimmed and lowercase."""
    return name.strip().lower()


def is_out(name: str) -> bool:
    """True when a canonicalized name hits an exclusion."""
    name = canonical(name)
    return any(x in name for x in OUT)


have: set[str] = {canonical(k) for k in FRIDGE} | {
    canonical(k) for k in STAPLES
}

bands: dict[str, list[str]] = {
    "have-all": [],
    "within-tolerance": [],
    "missing": [],
    "excluded": [],
}
for r in recipes:
    names: list[str] = [canonical(i.name) for i in r.all_ingredients]
    if any(is_out(n) for n in names):
        bands["excluded"].append(r.name)
        continue
    missing: list[str] = sorted(set(names) - have)
    if not missing:
        bands["have-all"].append(r.name)
    elif len(missing) <= TOLERANCE:
        bands["within-tolerance"].append(
            f"{r.name} ({', '.join(missing)})")
    else:
        bands["missing"].append(r.name)

for band in ("have-all", "within-tolerance", "missing", "excluded"):
    print(f"\n== {band} ==")
    for entry in bands[band]:
        print(f"  {entry}")
```

Actual output of this pattern:

```
== have-all ==
  Veggie Fried Rice
  Red Lentil Soup

== within-tolerance ==
  Breakfast Burritos (cheddar cheese, salsa)
  Chicken and Rice Soup (chicken thighs, kale)

== missing ==
  Beef Bulgogi Bowl

== excluded ==
  Yogurt Parfait
```

Read the bands the way you'd think at the fridge door. have-all is
tonight. within-tolerance is "makeable with a small shop." The
excluded band never pretends to be an option.

## Phase 2: the shopping delta with `Stock.use()`

You picked the fried rice. The question now flips from names to
numbers, and the built-in primitive takes over. `Stock.use()` deducts
a needed list from what you have and returns the shortfall. It can
only do that where quantities and compatible units exist on both
sides, so you declare the items you actually counted:

```python
from wright import Stock, SupplyItem

picked: Recipe = next(r for r in recipes if r.name == "Veggie Fried Rice")

declared = Stock([
    SupplyItem(name="steamed rice", quantity=3, unit="cup"),
    SupplyItem(name="egg", quantity=12, unit="each"),
    SupplyItem(name="soy sauce", quantity=500, unit="ml"),
    SupplyItem(name="sesame oil", quantity=30, unit="ml"),
])

needed: list[SupplyItem] = [
    SupplyItem(name=i.name, quantity=i.quantity, unit=i.unit)
    for i in picked.all_ingredients
]
_, delta = declared.use(needed)
for d in delta:
    print(f"buy: {d.name}, {d.quantity} {d.unit}")
```

```
buy: vegetable oil, 2.0 tbsp
buy: garlic, 2.0 clove
buy: frozen peas, 1.0 cup
buy: scallions, 2.0 each
```

Four items, not a grocery run. Rice, eggs, soy sauce, and sesame oil
were deducted (pint converts `ml` and `tbsp` where both are volumes).
What was never declared lands on the buy list.

## The rules that bite

These are the exact-match semantics, learned the hard way in a live
kitchen. Read them before they surprise you:

1. **Matching is exact, case-sensitive name equality.** `Stock.use()`
   looks items up by name string. `Egg` vs `Eggs`, or stock keyed
   `"eggs"` against a recipe's `Egg`, yields a full deficit. Fix at
   the boundary: canonicalize (lowercase, singular) both sides before
   matching, as `canonical()` does above.
2. **A name match is not enough; units must be compatible.** Stock of
   garlic in `head` against a recipe needing `clove` reports garlic
   as missing, because `head` and `clove` don't convert. Same for
   `bag` vs `each`. For quantity-level matching, stock items in units
   the recipes actually use (or volumes/masses that pint can convert).
3. **"Some" has no unit.** A spoken read-off ("a lot of veggies")
   can't do quantity math. That's why this guide is two phases: use
   name-level matching for the read-off, then `Stock.use()` once you
   have counted what you have.
4. **Exclusions belong in your code, before scoring.** Dairy-free
   tonight, herbs someone can't stand: filter recipes *out* rather
   than ranking them last, or they pollute the within-tolerance band.
5. **Dedupe before reporting.** Recipe components can repeat an
   ingredient, and `use()` processes needs independently, so the same
   item can appear twice in a deficit. Collapse by name when you
   print.

## Where this goes next

The phase-1 loop is deliberately caller-side code. What counts as a
staple, an exclusion, or a tolerance is household knowledge, not
library knowledge. If your matcher needs synonym-aware or
case-insensitive quantity matching, that is a pluggable-matcher
extension (see [API](../api.md)); the built-in behavior stays exact.

For deducting from a known pantry *before* planning a week of meals,
see [Planning & Shopping Lists](core/planning.md) and
[Meal Prep](meal-prep.md). The `product_ref` composition shown above
has a deeper dive, including recursive costing and batch-yield
accounting, in [Food Service](restaurant.md) under "Sub-Recipes: The
Restaurant Superpower."
