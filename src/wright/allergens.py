"""Allergen and dietary badge detection — pure functions, no I/O."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass

from wright.models import Ingredient, Recipe

# ---------------------------------------------------------------------------
# Badge configuration
# ---------------------------------------------------------------------------

BADGE_DISPLAY: dict[str, str] = {
    "vegan": "VEGAN",
    "gluten-free": "GLUTEN-FREE",
    "dairy-free": "DAIRY-FREE",
    "nut-free": "NUT-FREE",
    "soy-free": "SOY-FREE",
    "organic": "ORGANIC",
    "local": "LOCAL",
    "no-refined-sugar": "NO REFINED SUGAR",
}

BADGE_IMPLIES: dict[str, set[str]] = {
    "vegan": {"dairy-free"},
}


# ── Default dietary keyword sets (English food vocabulary) ──────────────────

DEFAULT_NON_VEGAN_KEYS: frozenset[str] = frozenset(
    {
        "egg",
        "honey",
        "gelatin",
        "lard",
        "meat",
        "chicken",
        "beef",
        "pork",
        "fish",
        "shrimp",
        "anchovy",
        "milk",
        "cream",
        "butter",
        "cheese",
        "yogurt",
        "sour cream",
        "cream cheese",
        "whey",
        "casein",
    }
)
"""Default ingredient-name keywords that disqualify vegan."""

DEFAULT_DAIRY_KEYS: frozenset[str] = frozenset(
    {
        "milk",
        "cream",
        "butter",
        "cheese",
        "yogurt",
        "sour cream",
        "cream cheese",
        "whey",
        "casein",
    }
)
"""Default ingredient-name keywords that disqualify dairy-free."""

DEFAULT_GLUTEN_KEYS: frozenset[str] = frozenset(
    {
        "flour",
        "wheat",
        "barley",
        "rye",
        "spelt",
        "semolina",
    }
)
"""Default ingredient-name keywords that disqualify gluten-free."""

_WHEAT_ALLERGEN_KEYS: frozenset[str] = frozenset({"flour", "wheat"})
"""Allergen-map keys suppressed for gluten-free ingredients."""


@dataclass(frozen=True)
class AllergenTrace:
    """One allergen hit: which top-level ingredient carries it and via what path.

    ``chain`` lists names from the top-level recipe ingredient down to the
    node that matched (single-element when the ingredient itself matched).
    """

    allergen: str
    ingredient: str
    chain: tuple[str, ...]


def expand_ingredient_chains(
    ingredient_names: list[str],
    sub_ingredients: Mapping[str, Sequence[str]],
) -> list[tuple[str, ...]]:
    """Expand ingredient names into chains through sub-ingredient definitions.

    Keys and values of ``sub_ingredients`` are matched case-insensitively.
    Expansion is recursive with a cycle guard; ingredients without an entry
    yield a single-element chain. Order follows the input names, then each
    sub-ingredient in definition order (depth-first).

    Returns a list of name chains, e.g.
    ``[("Candied Lemon Peel", "Glucose-Fructose Syrup")]``.
    """
    lookup = {
        key.strip().lower(): list(value) for key, value in sub_ingredients.items()
    }
    chains: list[tuple[str, ...]] = []

    def walk(prefix: tuple[str, ...], name: str, seen: frozenset[str]) -> None:
        key = name.strip().lower()
        subs = lookup.get(key)
        if not subs or key in seen:
            chains.append(prefix + (name,))
            return
        seen = seen | {key}
        for sub in subs:
            walk(prefix + (name,), sub, seen)

    for name in ingredient_names:
        walk((), name, frozenset())
    return chains


def trace_allergens(
    ingredient_names: list[str],
    allergy_map: Mapping[str, str],
    sub_ingredients: Mapping[str, Sequence[str]] | None = None,
    *,
    ingredient_properties_for_name: Callable[[str], frozenset[str]] | None = None,
) -> list[AllergenTrace]:
    """Trace allergens through ingredient names and their sub-ingredients.

    Unlike :func:`detect_allergens_from_names` (which dedupes to a set of
    allergen names for labels), this records every hit with its path so
    callers can explain *where* an allergen comes from: direct ingredient
    or a sub-ingredient such as glucose syrup inside a candied peel.

    Uses the same skip rules as :func:`detect_allergens_from_names`
    (gluten-free/vegan property suppression, cream-of-tartar exclusion).
    The properties callback is evaluated on the top-level ingredient name
    and applies to its whole expansion chain.

    Args:
        ingredient_names: Top-level ingredient names from the recipe.
        allergy_map: Mapping of lowercase keyword to display name.
        sub_ingredients: Mapping of ingredient name to sub-ingredient names.
        ingredient_properties_for_name: Optional callback
            ``(name) -> frozenset[str]`` for authoritative dietary properties.

    Returns:
        ``AllergenTrace`` records sorted by allergen, ingredient, chain.
    """
    traces: list[AllergenTrace] = []
    seen: set[tuple[str, str, tuple[str, ...]]] = set()

    for chain in expand_ingredient_chains(ingredient_names, sub_ingredients or {}):
        top = chain[0]
        props: frozenset[str] = frozenset()
        if ingredient_properties_for_name is not None:
            props = ingredient_properties_for_name(top)
        gf = "gluten-free" in props
        vegan = "vegan" in props

        for node in chain:
            node_lower = node.lower()
            for key, allergy in allergy_map.items():
                if key in _WHEAT_ALLERGEN_KEYS and gf and key != "wheat":
                    continue
                if key == "wheat" and gf and "wheat" not in node_lower:
                    continue
                if key in DEFAULT_DAIRY_KEYS and vegan:
                    continue
                if key == "cream" and "cream of tartar" in node_lower:
                    continue
                if key not in node_lower:
                    continue
                identity = (allergy, top, chain)
                if identity not in seen:
                    seen.add(identity)
                    traces.append(AllergenTrace(allergy, top, chain))

    traces.sort(key=lambda t: (t.allergen, t.ingredient, t.chain))
    return traces


def detect_allergens(
    recipe: Recipe,
    allergy_map: Mapping[str, str],
    *,
    ingredient_properties: Callable[[Ingredient], frozenset[str]] | None = None,
) -> list[str]:
    """Detect allergens present in a recipe's ingredients.

    Consult the *ingredient_properties* callback (if provided) per
    ingredient to suppress wheat/dairy keyword matches when the
    ingredient is known to be gluten-free or vegan.

    Args:
        recipe: The recipe to scan.
        allergy_map: Mapping of lowercase keyword → display name
            (e.g. ``{"milk": "Milk", "wheat": "Wheat"}``).
        ingredient_properties: Optional callback
            ``(ingredient) -> frozenset[str]`` for authoritative dietary
            properties (e.g. ``{"vegan", "gluten-free"}``).

    Returns:
        Sorted list of allergen display names.
    """
    found: set[str] = set()

    for ingredient in recipe.all_ingredients:
        if ingredient.byproduct:
            continue

        name_lower = ingredient.name.lower()

        props: frozenset[str] = frozenset()
        if ingredient_properties is not None:
            props = ingredient_properties(ingredient)

        gf = "gluten-free" in props
        vegan = "vegan" in props

        for key, allergy in allergy_map.items():
            if allergy in found:
                continue

            if key in _WHEAT_ALLERGEN_KEYS and gf and key != "wheat":
                continue
            if key == "wheat" and gf and "wheat" not in name_lower:
                continue

            if key in DEFAULT_DAIRY_KEYS and vegan:
                continue

            if key == "cream" and "cream of tartar" in name_lower:
                continue

            if key in name_lower:
                found.add(allergy)

    return sorted(found)


def detect_allergens_from_names(
    ingredient_names: list[str],
    allergy_map: dict[str, str],
    *,
    ingredient_properties_for_name: Callable[[str], frozenset[str]] | None = None,
) -> list[str]:
    """Detect allergens from a plain list of ingredient name strings.

    Useful when working with flat ingredient lists rather than structured
    ``Recipe`` objects.

    Args:
        ingredient_names: List of ingredient name strings.
        allergy_map: Mapping of lowercase keyword → display name.
        ingredient_properties_for_name: Optional callback
            ``(name) -> frozenset[str]`` for authoritative dietary properties.

    Returns:
        Sorted list of allergen display names.
    """
    found: set[str] = set()

    for name in ingredient_names:
        name_lower = name.lower()

        props: frozenset[str] = frozenset()
        if ingredient_properties_for_name is not None:
            props = ingredient_properties_for_name(name)

        gf = "gluten-free" in props
        vegan = "vegan" in props

        for key, allergy in allergy_map.items():
            if allergy in found:
                continue

            if key in _WHEAT_ALLERGEN_KEYS and gf and key != "wheat":
                continue
            if key == "wheat" and gf and "wheat" not in name_lower:
                continue

            if key in DEFAULT_DAIRY_KEYS and vegan:
                continue

            if key == "cream" and "cream of tartar" in name_lower:
                continue

            if key in name_lower:
                found.add(allergy)

    return sorted(found)


# ---------------------------------------------------------------------------
# Badge detection
# ---------------------------------------------------------------------------


def _resolve_badges(
    raw_badges: list[str],
    badge_display: dict[str, str] | None = None,
    badge_implies: dict[str, set[str]] | None = None,
) -> list[str]:
    """Normalize badge slugs, suppress redundant ones, return display labels."""
    _display = badge_display or BADGE_DISPLAY
    _implies = badge_implies or BADGE_IMPLIES
    normalized = [b.lower().strip() for b in raw_badges]
    suppressed: set[str] = set()
    for badge in normalized:
        for redundant in _implies.get(badge, set()):
            suppressed.add(redundant)

    result: list[str] = []
    for badge in normalized:
        if badge not in suppressed:
            result.append(_display.get(badge, badge.upper()))
    return result


def detect_dietary_properties(
    recipe: Recipe,
    *,
    resolve: bool = True,
    ingredient_properties: Callable[[Ingredient], frozenset[str]] | None = None,
    non_vegan_keys: frozenset[str] | None = None,
    dairy_keys: frozenset[str] | None = None,
    gluten_keys: frozenset[str] | None = None,
    badge_display: dict[str, str] | None = None,
    badge_implies: dict[str, set[str]] | None = None,
) -> list[str]:
    """Derive dietary/quality display badges from a recipe's ingredients.

    A badge is awarded only when ALL non-byproduct ingredients qualify.

    Supported built-in badges (in display order):
        - ``VEGAN`` -- no animal products detected.
        - ``DAIRY-FREE`` -- no dairy detected (suppressed when VEGAN present).
        - ``GLUTEN-FREE`` -- no gluten/wheat detected.

    Additional badges (e.g. ``keto``, ``paleo``) are supported via the
    *ingredient_properties* callback -- any property key returned by the
    callback is tracked the same way.

    **Detection priority per ingredient**:

    1. If *ingredient_properties* returns a frozenset containing the property
       name, that is authoritative (``True``).
    2. If *ingredient_properties* returns a non-empty frozenset without the
       property, the ingredient is skipped for that property.
    3. If *ingredient_properties* returns ``frozenset()`` (or the callback
       is ``None``), keyword disqualification is used: any ingredient name
       matching *non_vegan_keys* / *dairy_keys* / *gluten_keys* disqualifies
       the corresponding badge.

    Args:
        recipe: The recipe to scan.
        resolve: When ``True`` (default), returns display-ready badges with
            redundant badges suppressed. When ``False``, returns raw badge
            slugs (e.g. ``["vegan", "dairy-free"]``) without suppression.
        ingredient_properties: Optional callback ``(ingredient) -> frozenset[str]``
            that returns dietary properties for an ingredient from an
            external data source (e.g. purchase tags, brand database).
        non_vegan_keys: Ingredient-name keywords that disqualify vegan.
            Defaults to the built-in English food vocabulary.
        dairy_keys: Ingredient-name keywords that disqualify dairy-free.
            Defaults to the built-in set.
        gluten_keys: Ingredient-name keywords that disqualify gluten-free.
            Defaults to the built-in set.
        badge_display: Mapping of badge slug → display label.
            Defaults to :data:`BADGE_DISPLAY`.
        badge_implies: Mapping of badge slug → set of redundant badges.
            Defaults to :data:`BADGE_IMPLIES`.

    Returns:
        List of display strings (e.g. ``["VEGAN", "GLUTEN-FREE"]``).
    """
    _non_vegan = non_vegan_keys or DEFAULT_NON_VEGAN_KEYS
    _dairy = dairy_keys or DEFAULT_DAIRY_KEYS
    _gluten = gluten_keys or DEFAULT_GLUTEN_KEYS
    _badge_display = badge_display or BADGE_DISPLAY
    _badge_implies = badge_implies or BADGE_IMPLIES

    all_callback_keys: set[str] = set()

    props: dict[str, bool] = {"vegan": True, "dairy-free": True, "gluten-free": True}

    for ing in recipe.all_ingredients:
        if ing.byproduct:
            continue
        name_lower = ing.name.lower()

        cb_props: frozenset[str] = frozenset()
        if ingredient_properties is not None:
            cb_props = ingredient_properties(ing)
            all_callback_keys.update(cb_props)

        # Vegan
        if cb_props:
            pass
        else:
            for key in _non_vegan:
                if key in name_lower:
                    props["vegan"] = False
                    break

        # Dairy-free
        if cb_props:
            pass
        else:
            for key in _dairy:
                if key in name_lower:
                    props["dairy-free"] = False
                    break

        # Gluten-free
        if cb_props:
            pass
        else:
            for key in _gluten:
                if key in name_lower:
                    props["gluten-free"] = False
                    break

        # Additional properties from callback only (no keyword fallback)
        for extra_key in all_callback_keys - {"vegan", "dairy-free", "gluten-free"}:
            if extra_key not in props:
                props[extra_key] = True
            if not (cb_props and extra_key in cb_props):
                props[extra_key] = False

    raw_badges: list[str] = []
    for prop_name in [
        "vegan",
        "dairy-free",
        "gluten-free",
        *sorted(all_callback_keys - {"vegan", "dairy-free", "gluten-free"}),
    ]:
        if props.get(prop_name, False):
            raw_badges.append(prop_name)

    if not resolve:
        return raw_badges
    return _resolve_badges(raw_badges, _badge_display, _badge_implies)
