---
title: Allergens & Nutrition
description: Detect allergens and dietary badges from recipes, calculate per-serving macronutrients, and inject custom ingredient property callbacks.
---

# Allergens & Nutrition

Wright provides allergen detection for Python: scan your own recipe or
ingredient list against an allergen keyword map and get matched allergens,
sub-recipe traces, and dietary badges. Unlike the openfoodfacts SDK, which
looks up packaged products by barcode, wright detects allergens in recipes
you define.

## Allergen detection

Provide an allergy keyword map and call `detect_allergens`:

```python
from wright import detect_allergens

allergy_map = {
    "milk": "Dairy",
    "cheese": "Dairy",
    "butter": "Dairy",
    "wheat": "Gluten",
    "flour": "Gluten",
    "egg": "Eggs",
    "fish": "Fish",
}

allergens = detect_allergens(recipe, allergy_map)
print(f"Contains: {', '.join(allergens)}")
# → "Contains: Dairy, Eggs, Gluten"
```

Allergens are returned as sorted display names. Only the ones actually present
in the recipe appear. If an ingredient isn't in the map, it doesn't trigger
anything — wc_right won't guess.

## Tracing allergens through sub-ingredients

Recipes are bill-of-materials, and purchased ingredients are bill-of-materials
too: "Candied Lemon Peel" is itself made of glucose-fructose syrup, which is
corn-derived in most packaged goods. `detect_allergens` answers *what* badges
to print; `trace_allergens` answers *where* each allergen comes from, so a
question like "does this contain corn?" can be answered with a path instead
of a guess:

```python
from wright import trace_allergens

sub_ingredients = {
    "Candied Lemon Peel": ["Glucose-Fructose Syrup"],
    "Baking Powder": ["Sodium Bicarbonate", "Cream of Tartar", "Cornstarch"],
}
allergy_map = {"corn": "Corn", "milk": "Milk"}

traces = trace_allergens(
    ["Candied Lemon Peel", "Butter"],
    allergy_map,
    sub_ingredients,
)

for trace in traces:
    print(trace.allergen, "via", " -> ".join(trace.chain))
# Corn via Candied Lemon Peel -> Glucose-Fructose Syrup
# Milk via Butter
```

Each result is an `AllergenTrace(allergen, ingredient, chain)`: the allergen
name, the top-level recipe ingredient that carries it, and the full name
chain from that ingredient down to the node that matched. Matching uses the
same keyword rules and skip rules as `detect_allergens`, and the optional
`ingredient_properties_for_name` callback (gluten-free, vegan, ...) applies
to the whole expansion chain of its ingredient.

The traversal itself is exposed too, for searches that are about ingredient
identity rather than allergens:

```python
from wright import expand_ingredient_chains

expand_ingredient_chains(["Baking Powder"], sub_ingredients)
# [("Baking Powder", "Sodium Bicarbonate"),
#  ("Baking Powder", "Cream of Tartar"),
#  ("Baking Powder", "Cornstarch")]
```

Together these turn an ingredient tree into searchable data: filter recipes
by any node in the tree, list what a recipe is actually made of, and answer
sensitivity questions with evidence instead of recall. Everything is pure
functions - you supply the sub-ingredient map and the allergy map, so the
same data that drives labels can drive the search.

## Dietary badges

Keyword-based detection for vegan, dairy-free, and gluten-free labeling:

```python
from wright import detect_dietary_properties

badges = detect_dietary_properties(recipe)
# → ["VEGAN", "GLUTEN-FREE"]
```

Customize by injecting an `ingredient_properties` callback. The same callback
works for both `detect_allergens` and `detect_dietary_properties`:

```python
def my_properties(ingredient):
    """Read properties from our database."""
    purchase = my_db.lookup(ingredient.name)
    if purchase is None:
        return frozenset()
    props = set()
    if "vegan" in purchase.tags:
        props.update({"vegan", "dairy-free"})
    if "gluten-free" in purchase.tags:
        props.add("gluten-free")
    return frozenset(props)


badges = detect_dietary_properties(recipe, ingredient_properties=my_properties)
```

## Nutrition

Calculate per-serving macronutrients from your own ingredient database:

```python
from wright import calculate_recipe_macros, NutritionInfo

registry = {
    "Rolled Oats": NutritionInfo(protein_g=13.5, carbs_g=66.3, fat_g=6.5, kcal=389),
    "Greek Yogurt": NutritionInfo(protein_g=10.0, carbs_g=3.6, fat_g=0.7, kcal=59),
}

macros = calculate_recipe_macros(recipe, nutrition_registry=registry)
# → RecipeMacros(.recipe_name, .total, .per_serving)

print(
    f"Per serving: {macros.per_serving.kcal:.0f} kcal, "
    f"{macros.per_serving.protein_g:.0f}g protein"
)
```

For live lookups (USDA API, etc.), pass `ingredient_nutrition_lookup`:

```python
def usda_lookup(name: str) -> NutritionInfo | None:
    result = fetch_from_usda(name)
    return NutritionInfo(**result) if result else None


macros = calculate_recipe_macros(
    recipe,
    nutrition_registry=registry,
    ingredient_nutrition_lookup=usda_lookup,
)
```

`MacroPerServing` supports `+` and `*` for clean aggregation across meals:

```python
from wright import MacroPerServing

daily = sum(
    (recipe_macros[name].total * qty for name, qty in meals.items()),
    start=MacroPerServing.zero(),
)
```
