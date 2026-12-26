"""Validation run for the cook-from-stock docs example.

Builds a small set of generic example recipes inline (no external
data), runs the two-phase cook-from-stock scenario against the REAL
wright library (Stock/SupplyItem/Recipe), and prints the bands. The
output in docs/guides/cook-from-stock.md is this script's actual
output — docs from working code.
"""

from wright import Ingredient, Recipe, RecipeComponent, Stock, SupplyItem

TOLERANCE = 2  # missing items we're still willing to shop for


def _recipe(name, components):
    return Recipe(
        name=name,
        components=[
            RecipeComponent(name=cname, ingredients=items)
            for cname, items in components
        ],
    )


def _ing(name, quantity, unit):
    return Ingredient(name=name, quantity=quantity, unit=unit)


# Generic example recipes — ordinary dishes, invented for the docs.
# A sub-recipe: rice steamed in a batch, referenced by name from the
# dishes that use it (product_ref). Made once, used across dishes.
STEAMED_RICE = _recipe(
    "Steamed Rice",
    [("Batch", [_ing("White Rice", 400, "g"), _ing("Water", 500, "ml")])],
)
STEAMED_RICE.servings = None  # not portioned as a dish
STEAMED_RICE.net_weight_grams = 900  # yield after cooking


def _rice(quantity: float) -> Ingredient:
    """Ingredient line that recurses into the Steamed Rice sub-recipe."""
    return Ingredient(
        name="Steamed Rice",
        quantity=quantity,
        unit="cup",
        product_ref="Steamed Rice",
    )


RECIPES = [
    _recipe(
        "Veggie Fried Rice",
        [
            (
                "Rice",
                [
                    _rice(3),
                    _ing("Vegetable Oil", 2, "tbsp"),
                    _ing("Garlic", 2, "clove"),
                    _ing("Frozen Peas", 1, "cup"),
                ],
            ),
            (
                "Finish",
                [
                    _ing("Egg", 2, "each"),
                    _ing("Soy Sauce", 2, "tbsp"),
                    _ing("Sesame Oil", 1, "tsp"),
                    _ing("Scallions", 2, "each"),
                ],
            ),
        ],
    ),
    _recipe(
        "Red Lentil Soup",
        [
            (
                "Soup",
                [
                    _ing("Red Lentils", 1, "cup"),
                    _ing("Onion", 1, "each"),
                    _ing("Garlic", 3, "clove"),
                    _ing("Curry Powder", 1, "tbsp"),
                    _ing("Olive Oil", 2, "tbsp"),
                    _ing("Vegetable Broth", 6, "cup"),
                ],
            ),
        ],
    ),
    _recipe(
        "Breakfast Burritos",
        [
            (
                "Filling",
                [
                    _ing("Egg", 6, "each"),
                    _ing("Potato", 2, "each"),
                    _ing("Cheddar Cheese", 100, "g"),
                    _ing("Salsa", 0.5, "cup"),
                ],
            ),
            (
                "Assembly",
                [
                    _ing("Flour Tortillas", 4, "each"),
                ],
            ),
        ],
    ),
    _recipe(
        "Chicken and Rice Soup",
        [
            (
                "Soup",
                [
                    _ing("Chicken Thighs", 500, "g"),
                    _ing("White Rice", 1, "cup"),
                    _ing("Onion", 1, "each"),
                    _ing("Garlic", 4, "clove"),
                    _ing("Kale", 1, "bunch"),
                    _ing("Chicken Broth", 8, "cup"),
                ],
            ),
        ],
    ),
    _recipe(
        "Beef Bulgogi Bowl",
        [
            (
                "Beef",
                [
                    _ing("Ground Beef", 450, "g"),
                    _ing("Soy Sauce", 4, "tbsp"),
                    _ing("Brown Sugar", 2, "tbsp"),
                    _ing("Sesame Oil", 1, "tbsp"),
                    _ing("Mirin", 2, "tbsp"),
                    _ing("Garlic", 4, "clove"),
                    _ing("Toasted Sesame Seeds", 1, "tbsp"),
                ],
            ),
            (
                "Assembly",
                [
                    _rice(2),
                    _ing("Scallions", 3, "each"),
                ],
            ),
        ],
    ),
    _recipe(
        "Yogurt Parfait",
        [
            (
                "Parfait",
                [
                    _ing("Greek Yogurt", 400, "g"),
                    _ing("Berries", 1, "cup"),
                    _ing("Honey", 2, "tbsp"),
                    _ing("Rolled Oats", 0.5, "cup"),
                ],
            ),
        ],
    ),
]

# The spoken read-off, as a dict. None = "some, enough for one recipe".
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
OUT = {"yogurt", "milk", "cream"}  # read-off said "no yogurt or milk"

# Pantry assumed on hand, same shape — the staples tier.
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
    "frozen peas": (None, "cup"),  # freezer
    "chicken broth": (None, "cup"),
    "vegetable broth": (None, "cup"),
}


def is_out(name: str) -> bool:
    """True when a canonicalized ingredient name hits an exclusion."""
    name = canonical(name)
    return any(x in name for x in OUT)


def canonical(name: str) -> str:
    """Canonical form for matching: trimmed and lowercase."""
    return name.strip().lower()


def supply(ingredients):
    """Convert recipe ingredients to SupplyItems for Stock.use()."""
    return [
        SupplyItem(name=canonical(i.name), quantity=i.quantity, unit=i.unit)
        for i in ingredients
    ]


def main():
    """Run the two-phase scenario and print the bands and the delta."""
    have = {canonical(k) for k in FRIDGE} | {canonical(k) for k in STAPLES}

    bands = {"have-all": [], "within-tolerance": [], "missing": [], "excluded": []}
    for r in RECIPES:
        names = [canonical(i.name) for i in r.all_ingredients]
        # Exclusions are a filter, not a ranking penalty.
        if any(is_out(n) for n in names):
            bands["excluded"].append(r.name)
            continue
        # Phase 1 is name-level: a spoken read-off has no units.
        missing = sorted(set(names) - have)
        if not missing:
            bands["have-all"].append(r.name)
        elif len(missing) <= TOLERANCE:
            bands["within-tolerance"].append(f"{r.name} ({', '.join(missing)})")
        else:
            bands["missing"].append(r.name)

    for band in ("have-all", "within-tolerance", "missing", "excluded"):
        print(f"\n== {band} ==")
        for entry in bands[band]:
            print(f"  {entry}")

    # Phase 2: quantified shopping delta for the picked recipe.
    # Stock.use() applies once quantities/units exist on BOTH sides.
    print("\n== shopping delta (Stock.use) ==")
    picked = next(r for r in RECIPES if r.name == "Veggie Fried Rice")
    declared = Stock([
        SupplyItem(name="steamed rice", quantity=3, unit="cup"),
        SupplyItem(name="egg", quantity=12, unit="each"),
        SupplyItem(name="soy sauce", quantity=500, unit="ml"),
        SupplyItem(name="sesame oil", quantity=30, unit="ml"),
    ])
    _, delta = declared.use(supply(picked.all_ingredients))
    for d in delta:
        print(f"  buy: {d.name}, {d.quantity} {d.unit}")


if __name__ == "__main__":
    main()
