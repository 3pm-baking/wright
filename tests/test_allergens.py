"""Tests for wright allergens and dietary properties."""

from __future__ import annotations

import pytest

from wright.allergens import (
    BADGE_DISPLAY,
    AllergenTrace,
    detect_allergens,
    detect_allergens_from_names,
    detect_dietary_properties,
    expand_ingredient_chains,
    trace_allergens,
)
from wright.models import Ingredient, Recipe, RecipeComponent


@pytest.fixture
def allergy_map():
    return {
        "milk": "Milk",
        "butter": "Milk",
        "cheese": "Milk",
        "cream": "Milk",
        "yogurt": "Milk",
        "sour cream": "Milk",
        "flour": "Wheat",
        "wheat": "Wheat",
        "egg": "Eggs",
        "almond": "Tree Nuts",
        "honey": "Bee Products",
    }


def _recipe(*ingredients: Ingredient) -> Recipe:
    """Build a minimal Recipe from ingredients for allergen/badge testing."""
    return Recipe(
        name="Test",
        components=[RecipeComponent(name="Base", ingredients=list(ingredients))],
        prep_time=5,
        cook_time=5,
    )


def _name_props(ingredient: Ingredient) -> frozenset[str]:
    """Name-based dietary property callback for tests."""
    name = ingredient.name.lower()
    props: set[str] = set()
    if name.startswith("gf "):
        props.add("gluten-free")
    if name.startswith("vegan "):
        props.add("vegan")
    if "almond flour" in name:
        props.add("gluten-free")
    if "almond milk" in name:
        props.add("vegan")
    return frozenset(props)


# ── Allergen detection ──────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("ingredients", "expected"),
    [
        pytest.param(
            [Ingredient(name="Butter", quantity=100, unit="g")],
            ["Milk"],
            id="dairy_detected",
        ),
        pytest.param(
            [Ingredient(name="Flour", quantity=300, unit="g")],
            ["Wheat"],
            id="gluten_detected",
        ),
        pytest.param(
            [
                Ingredient(name="Butter", quantity=100, unit="g"),
                Ingredient(name="Flour", quantity=300, unit="g"),
                Ingredient(name="Egg", quantity=3, unit="each"),
            ],
            ["Eggs", "Milk", "Wheat"],
            id="multiple_allergens",
        ),
        pytest.param(
            [
                Ingredient(name="Sugar", quantity=200, unit="g"),
                Ingredient(name="Salt", quantity=5, unit="g"),
            ],
            [],
            id="no_allergens",
        ),
        pytest.param(
            [
                Ingredient(name="Butter", quantity=100, unit="g", byproduct=True),
                Ingredient(name="Flour", quantity=300, unit="g"),
            ],
            ["Wheat"],
            id="byproduct_skipped",
        ),
        pytest.param(
            [Ingredient(name="GF Flour", quantity=300, unit="g")],
            [],
            id="gf_ingredient_suppresses_gluten",
        ),
        pytest.param(
            [Ingredient(name="Cream of Tartar", quantity=5, unit="g")],
            [],
            id="cream_of_tartar_not_dairy",
        ),
        pytest.param(
            [Ingredient(name="Vegan Butter", quantity=100, unit="g")],
            [],
            id="vegan_ingredient_suppresses_dairy",
        ),
    ],
)
def test_detect_allergens(ingredients, expected, allergy_map):
    recipe = _recipe(*ingredients)
    assert (
        detect_allergens(recipe, allergy_map, ingredient_properties=_name_props)
        == expected
    )


class TestDetectAllergensFromNames:
    def test_plain_names(self, allergy_map):
        result = detect_allergens_from_names(["Butter", "Flour", "Sugar"], allergy_map)
        assert result == ["Milk", "Wheat"]


# ── Badge detection ─────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("ingredients", "expected"),
    [
        pytest.param(
            [
                Ingredient(name="Almond Flour", quantity=300, unit="g"),
                Ingredient(name="Sugar", quantity=100, unit="g"),
            ],
            ["VEGAN", "GLUTEN-FREE"],
            id="gluten_free_badge",
        ),
        pytest.param(
            [
                Ingredient(name="Flour", quantity=300, unit="g"),
                Ingredient(name="Sugar", quantity=100, unit="g"),
                Ingredient(name="Vegan Butter", quantity=50, unit="g"),
                Ingredient(name="Almond Milk", quantity=200, unit="ml"),
            ],
            ["VEGAN"],
            id="vegan_badge",
        ),
        pytest.param(
            [
                Ingredient(name="Flour", quantity=300, unit="g"),
                Ingredient(name="Egg", quantity=3, unit="each"),
            ],
            ["DAIRY-FREE"],
            id="not_vegan_with_egg",
        ),
        pytest.param(
            [Ingredient(name="Flour", quantity=300, unit="g")],
            ["VEGAN"],
            id="not_gluten_free_with_flour",
        ),
    ],
)
def test_detect_dietary_properties(ingredients, expected):
    recipe = _recipe(*ingredients)
    assert (
        detect_dietary_properties(recipe, ingredient_properties=_name_props) == expected
    )


def test_detect_dietary_properties_resolve_false_returns_raw_slugs():
    """resolve=False returns raw slugs including implied badges.

    A vegan recipe is implicitly dairy-free.  resolve=True suppresses the
    redundant badge; resolve=False keeps it so downstream callers see the
    full property set.
    """
    recipe = _recipe(
        Ingredient(name="Almond Flour", quantity=300, unit="g"),
        Ingredient(name="Sugar", quantity=100, unit="g"),
    )

    raw = detect_dietary_properties(
        recipe, ingredient_properties=_name_props, resolve=False
    )
    assert raw == ["vegan", "dairy-free", "gluten-free"]

    resolved = detect_dietary_properties(
        recipe, ingredient_properties=_name_props, resolve=True
    )
    assert resolved == ["VEGAN", "GLUTEN-FREE"]


class TestBadgeDisplay:
    def test_known_badges(self):
        assert BADGE_DISPLAY["vegan"] == "VEGAN"
        assert BADGE_DISPLAY["gluten-free"] == "GLUTEN-FREE"


# ── Sub-ingredient traversal and tracing ────────────────────────────────────


class TestExpandIngredientChains:
    def test_no_sub_ingredients(self):
        chains = expand_ingredient_chains(["Sugar"], {})
        assert chains == [("Sugar",)]

    def test_one_level(self):
        subs = {"Corn Starch": ["Corn Starch"]}
        chains = expand_ingredient_chains(["Corn Starch"], subs)
        assert chains == [("Corn Starch", "Corn Starch")]

    def test_case_insensitive_lookup(self):
        subs = {"baking powder": ["Cornstarch"]}
        chains = expand_ingredient_chains(["Baking Powder"], subs)
        assert chains == [("Baking Powder", "Cornstarch")]

    def test_recursive(self):
        subs = {
            "Candied Lemon Peel": ["Glucose-Fructose Syrup"],
            "Glucose-Fructose Syrup": ["Glucose", "Fructose"],
        }
        chains = expand_ingredient_chains(["Candied Lemon Peel"], subs)
        assert chains == [
            ("Candied Lemon Peel", "Glucose-Fructose Syrup", "Glucose"),
            ("Candied Lemon Peel", "Glucose-Fructose Syrup", "Fructose"),
        ]

    def test_cycle_guard(self):
        subs = {"A": ["B"], "B": ["A"]}
        chains = expand_ingredient_chains(["A"], subs)
        # cycle terminates after one revisit; the repeated node stays a leaf
        assert chains == [("A", "B", "A")]


class TestTraceAllergens:
    def test_direct_hit(self):
        traces = trace_allergens(["Corn Starch"], {"corn": "Corn"})
        assert traces == [AllergenTrace("Corn", "Corn Starch", ("Corn Starch",))]

    def test_sub_ingredient_path(self):
        subs = {"Baking Powder": ["Cornstarch"]}
        traces = trace_allergens(["Baking Powder"], {"corn": "Corn"}, subs)
        assert traces == [
            AllergenTrace("Corn", "Baking Powder", ("Baking Powder", "Cornstarch"))
        ]

    def test_groups_multiple_allergens(self):
        subs = {"Greek Yogurt": ["Milk", "Live Cultures"]}
        traces = trace_allergens(
            ["Greek Yogurt"], {"milk": "Milk", "egg": "Eggs"}, subs
        )
        assert [t.allergen for t in traces] == ["Milk"]
        assert traces[0].chain == ("Greek Yogurt", "Milk")

    def test_properties_apply_to_whole_chain(self):
        subs = {"GF Flour Blend": ["Rye Flour"]}
        traces = trace_allergens(
            ["GF Flour Blend"],
            {"wheat": "Wheat", "flour": "Wheat"},
            subs,
            ingredient_properties_for_name=lambda n: frozenset({"gluten-free"}),
        )
        assert traces == []

    def test_multiple_ingredients_sorted(self):
        subs = {"Butter": ["Cream"]}
        traces = trace_allergens(
            ["Egg", "Butter"], {"egg": "Eggs", "cream": "Milk"}, subs
        )
        assert [(t.allergen, t.ingredient) for t in traces] == [
            ("Eggs", "Egg"),
            ("Milk", "Butter"),
        ]
