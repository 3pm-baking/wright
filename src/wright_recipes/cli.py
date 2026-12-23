"""wright-core CLI: chainable recipe extraction and shopping-list planning.

Four commands, composable with pipes:

    parse  — fetch a recipe web page, extract a validated Recipe (LLM).
             Machine-readable output (JSON, YAML) on stdout.
    scale  — scale a single Recipe deterministically (servings, batches).
             Pure transformation: recipe in, scaled recipe out.
    swap   — substitute an ingredient in a single Recipe (name, share,
             component filter).  Pure transformation: recipe in, swapped
             recipe out.
    shop   — turn one or more Recipes into a consolidated shopping list
             (deterministic).  Reads files or stdin; human-readable list
             on stderr, machine-readable plan on stdout.  Scaling flags
             are deprecated — scale before shopping.
    plan   — production-run specs (dates, batches) plus the Recipes in,
             one consolidated plan document out (deterministic).

The seam between parse and shop is deliberate: extraction is
probabilistic, planning is deterministic, and the boundary is where
humans and agents review, tweak, or transform the recipe.

Typical chains:

    # one pipe: URL in, shopping list out
    wright-core parse URL | wright-core shop

    # swap an ingredient, then shop
    wright-core parse URL | wright-core swap --from Flour --to "Almond Flour" \
        | wright-core shop

    # per-recipe scaling, then consolidation
    wright-core parse URL_A | wright-core scale --servings 24 > a.json
    wright-core parse URL_B | wright-core scale --batches 2 > b.json
    wright-core shop a.json b.json

    # a week of cook nights: runs in, one plan + grocery list out
    wright-core plan week-runs.yaml recipes/

Errors and diagnostics always go to stderr; stdout is clean data.
Exit codes: 0 success, 1 failure, 2 bad flags.
"""

from __future__ import annotations

import json
import sys
from datetime import date
from functools import partial
from pathlib import Path

import typer
import yaml

from wright import (
    DEFAULT_CATEGORY_RULES,
    ProductionItem,
    ProductionRun,
    Recipe,
    Replacement,
    ServingRange,
    Substitution,
    generate_shopping_list,
    group_shopping_items,
)

from . import fetch
from .extract import ExtractionError, extract_recipe, recipe_to_json, recipe_to_yaml
from .fetch import FetchError, fetch_html, page_to_text
from .jsonld import extract_jsonld_recipe, structured_block
from .names import load_aliases, variant_key
from .providers import ProviderError, resolve_provider
from .units_display import metric_display

app = typer.Typer(
    name="wright-core",
    help="Chainable recipe tools: parse a web page into a Recipe, shop for it.",
    no_args_is_help=True,
)


def _err(msg: str) -> None:
    typer.echo(msg, err=True)


def _split_json_objects(text: str) -> list[str]:
    """Split a stream of concatenated JSON objects into individual texts."""
    decoder = json.JSONDecoder()
    objects: list[str] = []
    idx = 0
    text = text.strip()
    while idx < len(text):
        while idx < len(text) and text[idx] in " \t\r\n":
            idx += 1
        if idx >= len(text):
            break
        _, end = decoder.raw_decode(text, idx)
        objects.append(text[idx:end])
        idx = end
    return objects


def _load_recipe_text(text: str, source: str) -> Recipe:
    """Parse Recipe JSON or YAML from text, with a clear error on failure."""
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        try:
            data = yaml.safe_load(text)
        except yaml.YAMLError as exc:
            _err(f"Error: {source} is neither valid JSON nor YAML: {exc}")
            raise typer.Exit(1) from exc
    if not isinstance(data, dict):
        _err(f"Error: {source} does not contain a recipe object.")
        raise typer.Exit(1)
    try:
        return Recipe.model_validate(data)
    except Exception as exc:
        _err(f"Error: {source} is not a valid wright Recipe: {exc}")
        raise typer.Exit(1) from exc


def _load_recipes_from_text(text: str, source: str) -> list[Recipe]:
    """Load one or more recipes from a text blob.

    Accepts a single JSON/YAML recipe, a JSON array of recipes, or
    concatenated JSON objects (e.g. several `parse` runs joined).
    """
    stripped = text.strip()
    if not stripped:
        _err(f"Error: {source} is empty.")
        raise typer.Exit(1)
    if stripped.startswith("["):
        try:
            data = json.loads(stripped)
            if isinstance(data, list):
                return [Recipe.model_validate(item) for item in data]
        except Exception as exc:
            _err(f"Error: {source} is not a valid recipe array: {exc}")
            raise typer.Exit(1) from exc
    chunks = _split_json_objects(stripped) if stripped.startswith("{") else []
    if len(chunks) > 1:
        return [_load_recipe_text(chunk, source) for chunk in chunks]
    return [_load_recipe_text(stripped, source)]


def _read_recipes(paths: tuple[str, ...]) -> list[Recipe]:
    """Load recipes from files, stdin ('-' or no args), or inline JSON."""
    if not paths or paths == ("-",):
        return _load_recipes_from_text(sys.stdin.read(), "stdin")
    recipes = []
    for raw in paths:
        if raw == "-":
            recipes.extend(_load_recipes_from_text(sys.stdin.read(), "stdin"))
            continue
        path = Path(raw)
        if not path.exists():
            _err(f"Error: file not found: {path}")
            raise typer.Exit(1)
        recipes.extend(_load_recipes_from_text(path.read_text(), str(path)))
    return recipes


def _scale_factor(recipe: Recipe, servings: int | None) -> float:
    """Factor to scale *recipe* so it yields *servings* (1.0 if no scaling)."""
    if servings is None:
        return 1.0
    recipe_servings = recipe.servings
    if recipe_servings is None:
        _err(f"Warning: recipe has no serving count; ignoring --servings ({servings}).")
        return 1.0
    base = (
        float(recipe_servings.midpoint)
        if isinstance(recipe_servings, ServingRange)
        else float(recipe_servings)
    )
    if base > 0 and servings < base:
        _err(
            f"Note: scaling below the recipe's native yield "
            f"({base:g} -> {servings} servings). Quantities are exact scaled "
            "math — some items split fine (half a can), others do not "
            "(a fraction of an egg means 'at least one')."
        )
    return servings / base if base > 0 else 1.0


def _build_plan(
    recipes: list[Recipe],
    units: str,
    aliases: dict[str, str] | None = None,
    session: ProductionRun | None = None,
):
    """Generate the consolidated shopping list (no scaling; use 'scale').

    ``session`` overrides the default one-recipe-one-batch run so 'plan'
    can supply its own merged production runs.
    """
    if session is None:
        session = ProductionRun(
            date=date.today(),
            production=[ProductionItem(assembly=r.name, quantity=1) for r in recipes],
            target_dates=[date.today()],
        )
    return generate_shopping_list(
        session,
        recipes,
        key_fn=partial(variant_key, aliases=aliases),
        display_normalizer=metric_display if units == "metric" else None,
    )


KITCHEN_ITEMS = frozenset({"water", "tap water"})


def _print_list(shopping) -> None:
    """Human-readable grouped shopping list, on stderr.

    Kitchen-stocked items (tap water) are excluded from the list.  When
    stdout is redirected (the usual piping/capture case), one note line
    on stderr points at ``--format json/yaml`` for stdout output.
    """
    grouped = group_shopping_items(
        shopping.all_items,
        kitchen_items=KITCHEN_ITEMS,
        category_rules=DEFAULT_CATEGORY_RULES,
    )
    width = 62
    divider = "-" * width
    if not sys.stdout.isatty():
        _err("note: the list goes to stderr; use --format json/yaml for stdout output")
    _err("")
    _err("Shopping List".center(width))
    _err(divider)
    _err(f"  Making: {', '.join(shopping.production_summary)}")
    _err("")
    for group in grouped:
        _err(f"  {group.group_name}  ".ljust(width, "-"))
        for item in group.items:
            _err(f"  {item.name:<24s} {item.quantity:>10g} {item.unit}")
        _err("")
    _err(divider)


@app.callback()
def _root() -> None:
    """wright-core CLI (subcommands: parse, scale, swap, shop, plan)."""


@app.command()
def parse(
    url: str = typer.Argument(..., help="URL of the recipe web page."),
    key: str | None = typer.Option(
        None,
        "--key",
        help=(
            "API key. Defaults to OPENAI_API_KEY / ANTHROPIC_API_KEY / "
            "GEMINI_API_KEY / GOOGLE_GENERATIVE_AI_API_KEY."
        ),
    ),
    provider: str | None = typer.Option(
        None,
        "--provider",
        help="openai, anthropic, or gemini. Auto-detected from the key or environment.",
    ),
    model: str | None = typer.Option(
        None,
        "--model",
        help="Model name. Defaults to a cheap extraction model per provider.",
    ),
    base_url: str | None = typer.Option(
        None,
        "--base-url",
        help=(
            "API base URL for OpenAI-compatible proxies (OpenRouter, "
            "Ollama, LM Studio). Use with --provider openai and --model."
        ),
    ),
    output_format: str = typer.Option(
        "json",
        "--format",
        help="Output format: json (default) or yaml. Recipe goes to stdout.",
    ),
    user_agent: str | None = typer.Option(
        None,
        "--user-agent",
        help=(
            "User-Agent header for fetching. Defaults to a generic browser "
            "UA; override if a site blocks it."
        ),
    ),
    context: str | None = typer.Option(
        None,
        "--context",
        help=(
            "Extra instructions appended to the extraction prompt "
            "(e.g. dietary preferences, ingredient substitutions)."
        ),
    ),
) -> None:
    """Extract a validated Recipe from a recipe web page (stdout).

    This is the probabilistic stage.  Pipe the result into
    'wright-core shop' for the deterministic shopping list, or save it
    to review and tweak first.
    """
    try:
        _, llm = resolve_provider(provider, key, model, base_url)
    except ProviderError as exc:
        _err(f"Error: {exc}")
        raise typer.Exit(1) from exc

    try:
        html = fetch_html(url, user_agent=user_agent or fetch.DEFAULT_USER_AGENT)
    except FetchError as exc:
        _err(f"Error: {exc}")
        raise typer.Exit(1) from exc

    page_text = page_to_text(html)
    jsonld_recipe = extract_jsonld_recipe(html)
    structured = structured_block(jsonld_recipe) if jsonld_recipe else None

    try:
        recipe = extract_recipe(
            page_text, llm, structured=structured, extra_context=context
        )
    except ExtractionError as exc:
        _err(f"Error: {exc}")
        raise typer.Exit(1) from exc
    except ProviderError as exc:
        _err(f"Error: {exc}")
        raise typer.Exit(1) from exc

    if output_format == "json":
        typer.echo(recipe_to_json(recipe))
    elif output_format == "yaml":
        typer.echo(recipe_to_yaml(recipe))
    else:
        _err(f"Error: unknown format {output_format!r} (use json or yaml)")
        raise typer.Exit(2)


@app.command()
def shop(
    paths: list[str] = typer.Argument(  # noqa: B008 - typer's declared pattern
        None,
        help=(
            "Recipe files (JSON or YAML), '-' for stdin, or nothing to read "
            "stdin. Multiple files are consolidated into one list."
        ),
    ),
    units: str = typer.Option(
        "us",
        "--units",
        help="Display units: us (cups/tbsp) or metric (g/ml/kg).",
    ),
    aliases: str | None = typer.Option(
        None,
        "--aliases",
        help=(
            "YAML or JSON file with extra ingredient-name mappings "
            "(variant -> canonical), merged over the built-in map."
        ),
    ),
    output_format: str = typer.Option(
        "list",
        "--format",
        help="list (human, stderr), json or yaml (plan, stdout).",
    ),
) -> None:
    """Build a consolidated shopping list from one or more Recipes.

    Deterministic: no LLM, no network.  Reads Recipe JSON/YAML from
    files or stdin.  With --format list (default) the grouped list is
    printed to stderr; with json or yaml the consolidated plan goes to
    stdout for further chaining.
    """
    recipes = _read_recipes(tuple(paths) if paths else ())
    if not recipes:
        _err("Error: no recipes provided.")
        raise typer.Exit(1)

    custom_aliases: dict[str, str] | None = None
    if aliases:
        try:
            custom_aliases = load_aliases(aliases)
        except (FileNotFoundError, ValueError) as exc:
            _err(f"Error: {exc}")
            raise typer.Exit(1) from exc

    shopping = _build_plan(recipes, units, custom_aliases)

    if output_format == "list":
        _print_list(shopping)
    elif output_format == "json":
        typer.echo(
            json.dumps(
                [
                    {
                        "name": item.name,
                        "quantity": item.quantity,
                        "unit": item.unit,
                        "tags": item.tags,
                    }
                    for item in shopping.all_items
                ],
                indent=2,
            )
        )
    elif output_format == "yaml":
        typer.echo(
            yaml.safe_dump(
                [
                    {
                        "name": item.name,
                        "quantity": item.quantity,
                        "unit": item.unit,
                        "tags": item.tags,
                    }
                    for item in shopping.all_items
                ],
                sort_keys=False,
                allow_unicode=True,
            )
        )
    else:
        _err(f"Error: unknown format {output_format!r} (use list, json, or yaml)")
        raise typer.Exit(2)


def _swap_targets(
    recipe: Recipe, from_name: str, only_in: str | None
) -> list[tuple[str, str]]:
    """(component, ingredient) pairs a swap will match, for reporting only.

    Mirrors the documented :meth:`wright.Assembly.substitute` rule
    (case-insensitive exact ingredient name, optional component filter)
    so the CLI can report what matched and enforce its no-match error;
    the substitution itself always runs through ``Assembly.swap``.
    """
    targets: list[tuple[str, str]] = []
    for comp in recipe.components:
        if only_in is not None and comp.name.lower() != only_in.lower():
            continue
        for material in comp.materials:
            if material.name.lower() == from_name.lower():
                targets.append((comp.name, material.name))
    return targets


@app.command()
def swap(
    paths: list[str] = typer.Argument(  # noqa: B008 - typer's declared pattern
        None,
        help=(
            "Recipe files (JSON or YAML), '-' for stdin, or nothing to read "
            "stdin. Exactly one recipe per swap, on stdout."
        ),
    ),
    from_name: str = typer.Option(
        ...,
        "--from",
        help="Ingredient name to replace (case-insensitive exact match).",
    ),
    to: str = typer.Option(
        ...,
        "--to",
        help="Replacement ingredient name.",
    ),
    share: float | None = typer.Option(
        None,
        "--share",
        help=(
            "Fraction of the matched ingredient's quantity to use "
            "(e.g. 0.33 for fresh yeast -> instant dry yeast). "
            "Default 1.0 (mass-conserving)."
        ),
    ),
    only_in: str | None = typer.Option(
        None,
        "--only-in",
        help="Restrict the swap to this component name.",
    ),
    strict: bool = typer.Option(
        False,
        "--strict",
        help=(
            "Forward strict mode to the library (fail if nothing matched). "
            "The CLI reports a no-match as an error either way."
        ),
    ),
    output_format: str = typer.Option(
        "json",
        "--format",
        help="Output format: json (default) or yaml.",
    ),
) -> None:
    """Substitute an ingredient in a Recipe (stdout).

    Pure transformation: no LLM, no network.  Matching is case-insensitive
    on exact ingredient name (a no-match exits 1 and lists the available
    ingredient names).  Use it between 'scale' and 'shop':

        parse URL | wright-core swap --from Flour --to "Almond Flour" \
            | wright-core shop
    """
    recipes = _read_recipes(tuple(paths) if paths else ())
    if len(recipes) != 1:
        _err("Error: swap takes exactly one recipe (use shop to consolidate).")
        raise typer.Exit(2)
    recipe = recipes[0]
    if share is not None and share <= 0:
        _err(f"Error: --share must be positive, got {share}.")
        raise typer.Exit(2)

    targets = _swap_targets(recipe, from_name, only_in)
    if not targets:
        available = sorted({m.name for c in recipe.components for m in c.materials})
        scope = f" in component {only_in!r}" if only_in is not None else ""
        _err(f"Error: no ingredient named {from_name!r}{scope} in {recipe.name!r}.")
        _err(f"Available ingredients: {', '.join(available)}")
        raise typer.Exit(1)

    # Build the Substitution directly so --share lands on the replacement
    # (a string target via swap() would keep the default share of 1.0 and
    # conflict with a mass-changing total).
    fraction = share if share is not None else 1.0
    sub = Substitution(
        from_name=from_name,
        replacements=[Replacement(name=to, share=fraction)],
        component=only_in,
        total=fraction,
    )
    try:
        swapped = recipe.swap(sub, strict=strict)
    except ValueError as exc:
        available = sorted({m.name for c in recipe.components for m in c.materials})
        _err(f"Error: {exc}")
        _err(f"Available ingredients: {', '.join(available)}")
        raise typer.Exit(1) from exc

    matched_components = ", ".join(dict.fromkeys(comp for comp, _ in targets))
    share_note = f" (share {share:g})" if share is not None else ""
    _err(
        f"Swapped {from_name!r} -> {to!r}{share_note} in "
        f"{len(targets)} place(s): {matched_components}."
    )

    if output_format == "json":
        typer.echo(recipe_to_json(swapped))
    elif output_format == "yaml":
        typer.echo(recipe_to_yaml(swapped))
    else:
        _err(f"Error: unknown format {output_format!r} (use json or yaml)")
        raise typer.Exit(2)


@app.command()
def scale(
    paths: list[str] = typer.Argument(  # noqa: B008 - typer's declared pattern
        None,
        help=(
            "Recipe files (JSON or YAML), '-' for stdin, or nothing to read "
            "stdin. One scaled recipe per input, on stdout."
        ),
    ),
    servings: int | None = typer.Option(
        None,
        "--servings",
        help="Scale the recipe to this many servings.",
    ),
    batches: int = typer.Option(
        1,
        "--batches",
        help="Multiply the recipe this many times.",
    ),
    output_format: str = typer.Option(
        "json",
        "--format",
        help="Output format: json (default) or yaml.",
    ),
) -> None:
    """Scale a Recipe deterministically (stdout).

    Pure transformation: no LLM, no network.  Use it before 'shop' when
    different recipes need different scaling — scale each one, then
    consolidate:

        parse URL_A | wright-core scale --servings 24 > a.json
        parse URL_B | wright-core scale --batches 2 > b.json
        wright-core shop a.json b.json
    """
    recipes = _read_recipes(tuple(paths) if paths else ())
    if len(recipes) != 1:
        _err("Error: scale takes exactly one recipe (use shop to consolidate).")
        raise typer.Exit(2)
    recipe = recipes[0]

    factor = _scale_factor(recipe, servings) * batches
    scaled = recipe.size_up(factor) if factor != 1.0 else recipe

    if output_format == "json":
        typer.echo(recipe_to_json(scaled))
    elif output_format == "yaml":
        typer.echo(recipe_to_yaml(scaled))
    else:
        _err(f"Error: unknown format {output_format!r} (use json or yaml)")
        raise typer.Exit(2)


def _load_spec_runs(text: str, source: str) -> list[ProductionRun]:
    """Parse a plan spec: one ProductionRun document, or a list of them."""
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        try:
            data = yaml.safe_load(text)
        except yaml.YAMLError as exc:
            _err(f"Error: {source} is neither valid JSON nor YAML: {exc}")
            raise typer.Exit(1) from exc
    docs = data if isinstance(data, list) else [data]
    try:
        return [ProductionRun.model_validate(doc) for doc in docs]
    except Exception as exc:
        _err(f"Error: {source} is not a valid production-run spec: {exc}")
        raise typer.Exit(1) from exc


def _collect_recipe_paths(paths: list[str]) -> tuple[str, ...]:
    """Expand directory args into their recipe files (json/yaml/yml)."""
    expanded: list[str] = []
    for raw in paths:
        path = Path(raw)
        if not path.is_dir():
            expanded.append(raw)
            continue
        found = sorted(
            p for suffix in ("*.json", "*.yaml", "*.yml") for p in path.glob(suffix)
        )
        if not found:
            _err(f"Error: no recipe files (*.json, *.yaml, *.yml) in: {path}")
            raise typer.Exit(1)
        expanded.extend(str(p) for p in found)
    return tuple(expanded)


def _print_plan_md(runs: list[ProductionRun], shopping) -> None:
    """The plan document on stdout: per-run table, then the grouped list."""
    lines = ["# Plan", ""]
    lines.append("| Date | Assembly | Quantity | Target dates |")
    lines.append("|---|---|---|---|")
    for run in runs:
        targets = ", ".join(str(d) for d in run.target_dates)
        for item in run.production:
            lines.append(
                f"| {run.date} | {item.assembly} | {item.quantity:g} | {targets} |"
            )
    lines.append("")
    lines.append("## Shopping list")
    lines.append("")
    for group in group_shopping_items(
        shopping.all_items,
        kitchen_items=KITCHEN_ITEMS,
        category_rules=DEFAULT_CATEGORY_RULES,
    ):
        lines.append(f"### {group.group_name}")
        lines.append("")
        for item in group.items:
            lines.append(f"- {item.name:<24s} {item.quantity:>10g} {item.unit}")
        lines.append("")
    typer.echo("\n".join(lines))


def _plan_payload(runs: list[ProductionRun], shopping) -> dict:
    """Machine-readable plan: the runs plus the consolidated list."""
    return {
        "runs": [run.model_dump(mode="json") for run in runs],
        "shopping_list": {
            "groups": [
                {
                    "group_name": group.group_name,
                    "items": [
                        {
                            "name": item.name,
                            "quantity": item.quantity,
                            "unit": item.unit,
                            "tags": item.tags,
                        }
                        for item in group.items
                    ],
                }
                for group in group_shopping_items(
                    shopping.all_items,
                    kitchen_items=KITCHEN_ITEMS,
                    category_rules=DEFAULT_CATEGORY_RULES,
                )
            ],
        },
    }


@app.command()
def plan(
    spec: str = typer.Argument(
        ...,
        help=(
            "JSON or YAML file with one ProductionRun document, or a list of "
            "them (fields: date, target_dates, production [{assembly, "
            "quantity}]). Multiple runs are merged into one list."
        ),
    ),
    paths: list[str] = typer.Argument(  # noqa: B008 - typer's declared pattern
        None,
        help=(
            "Recipe files (JSON or YAML) or directories of them. Assemblies "
            "are matched by recipe name."
        ),
    ),
    units: str = typer.Option(
        "us",
        "--units",
        help="Display units: us (cups/tbsp) or metric (g/ml/kg).",
    ),
    aliases: str | None = typer.Option(
        None,
        "--aliases",
        help=(
            "YAML or JSON file with extra ingredient-name mappings "
            "(variant -> canonical), merged over the built-in map."
        ),
    ),
    output_format: str = typer.Option(
        "md",
        "--format",
        help="md (the plan document), json or yaml (runs + shopping list).",
    ),
) -> None:
    """Build a consolidated plan and shopping list from production-run specs.

    Deterministic: no LLM, no network.  Unlike shop's human list (which
    goes to stderr), plan's document IS the product and goes to stdout —
    it is a planning artifact meant for files, diffs, and machine
    comparison.  Kitchen-stocked items (tap water) are excluded.
    """
    spec_path = Path(spec)
    if not spec_path.exists():
        _err(f"Error: file not found: {spec_path}")
        raise typer.Exit(1)
    runs = _load_spec_runs(spec_path.read_text(), str(spec_path))
    if not runs:
        _err(f"Error: {spec_path} contains no production runs.")
        raise typer.Exit(1)

    recipes = _read_recipes(_collect_recipe_paths(paths or []))
    if not recipes:
        _err("Error: no recipes provided.")
        raise typer.Exit(1)

    referenced = {item.assembly for run in runs for item in run.production}
    missing = sorted(referenced - {r.name for r in recipes})
    if missing:
        _err(
            f"Error: spec references assemblies not among the provided "
            f"recipes: {', '.join(missing)}"
        )
        raise typer.Exit(1)

    custom_aliases: dict[str, str] | None = None
    if aliases:
        try:
            custom_aliases = load_aliases(aliases)
        except (FileNotFoundError, ValueError) as exc:
            _err(f"Error: {exc}")
            raise typer.Exit(1) from exc

    merged = runs[0]
    for run in runs[1:]:
        merged = merged + run
    shopping = _build_plan(recipes, units, custom_aliases, session=merged)

    if output_format == "md":
        _print_plan_md(runs, shopping)
    elif output_format == "json":
        typer.echo(json.dumps(_plan_payload(runs, shopping), indent=2))
    elif output_format == "yaml":
        typer.echo(
            yaml.safe_dump(
                _plan_payload(runs, shopping), sort_keys=False, allow_unicode=True
            )
        )
    else:
        _err(f"Error: unknown format {output_format!r} (use md, json, or yaml)")
        raise typer.Exit(2)


def main() -> None:
    """Entry point for the wright-core console script."""
    app()


if __name__ == "__main__":
    main()
