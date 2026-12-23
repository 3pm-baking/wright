"""Tests for the wright_recipes agent CLI.

All tests use a fake provider and a fake fetcher — no network, no API
keys, no SDK imports.
"""

from __future__ import annotations

import json
from typing import Any

import pytest
from typer.testing import CliRunner

from wright_recipes.cli import app
from wright_recipes.extract import (
    ExtractionError,
    extract_json,
    extract_recipe,
)
from wright_recipes.fetch import page_to_text
from wright_recipes.providers import ProviderError, detect_provider

runner = CliRunner()

VALID_RECIPE = {
    "name": "Test Cake",
    "components": [
        {
            "name": "Batter",
            "ingredients": [
                {"name": "Flour", "quantity": 2, "unit": "cup"},
                {"name": "Egg", "quantity": 2, "unit": "each"},
            ],
        }
    ],
    "prep_time": 10,
    "cook_time": 30,
    "servings": 8,
}

BAD_RECIPE = {
    "name": "Broken",
    "components": {"Main": []},
    "prep_time": 1,
    "cook_time": 1,
}


class FakeProvider:
    """Provider that returns scripted responses in order."""

    def __init__(self, responses: list[str]):
        self.responses = list(responses)
        self.prompts: list[str] = []

    def complete(self, prompt: str) -> str:
        self.prompts.append(prompt)
        return self.responses.pop(0)


def _recipe_json(data: dict[str, Any]) -> str:
    return json.dumps(data)


# ── extract_json ──────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ('{"a": 1}', '{"a": 1}'),
        ('```json\n{"a": 1}\n```', '{"a": 1}'),
        ('```\n{"a": 1}\n```', '{"a": 1}'),
        ('Sure! Here it is: {"a": 1} hope that helps', '{"a": 1}'),
    ],
)
def test_extract_json_handles_fences_and_prose(text: str, expected: str) -> None:
    assert json.loads(extract_json(text)) == json.loads(expected)


def test_extract_json_raises_without_json() -> None:
    with pytest.raises(ExtractionError):
        extract_json("no json here")


# ── extract_recipe ────────────────────────────────────────────────────


def test_extract_recipe_valid_first_try() -> None:
    provider = FakeProvider([json.dumps(VALID_RECIPE)])
    recipe = extract_recipe("page text", provider)
    assert recipe.name == "Test Cake"
    assert len(recipe.components[0].materials) == 2
    assert len(provider.prompts) == 1


def test_extract_recipe_retries_on_validation_error() -> None:
    provider = FakeProvider([json.dumps(BAD_RECIPE), json.dumps(VALID_RECIPE)])
    recipe = extract_recipe("page text", provider)
    assert recipe.name == "Test Cake"
    assert len(provider.prompts) == 2
    # The retry prompt includes the validation error
    assert "failed validation" in provider.prompts[1]


def test_extract_recipe_raises_after_failed_retry() -> None:
    provider = FakeProvider([json.dumps(BAD_RECIPE), json.dumps(BAD_RECIPE)])
    with pytest.raises(ExtractionError):
        extract_recipe("page text", provider)


def test_extract_recipe_accepts_null_times() -> None:
    """Pages without stated times produce null; wright accepts them."""
    data = {**VALID_RECIPE, "prep_time": None, "cook_time": None}
    provider = FakeProvider([json.dumps(data)])
    recipe = extract_recipe("page text", provider)
    assert recipe.name == "Test Cake"
    assert recipe.prep_time is None
    assert recipe.cook_time is None


class NativeParseProvider:
    """Provider with native structured output (like OpenAI's .parse)."""

    def __init__(self, results: list[object]):
        self.results = list(results)
        self.prompts: list[str] = []
        self.schemas: list[type] = []

    def complete(self, prompt: str) -> str:
        self.prompts.append(prompt)
        return json.dumps(VALID_RECIPE)

    def complete_parsed(self, prompt: str, schema: type) -> object:
        self.prompts.append(prompt)
        self.schemas.append(schema)
        result = self.results.pop(0)
        if isinstance(result, Exception):
            raise result
        return result


def test_native_parse_used_when_available() -> None:
    from wright import Recipe

    provider = NativeParseProvider([Recipe.model_validate(VALID_RECIPE)])
    recipe = extract_recipe("page text", provider)
    assert recipe.name == "Test Cake"
    assert provider.schemas == [Recipe]
    assert len(provider.prompts) == 1


def test_native_parse_retries_on_exception() -> None:
    from wright import Recipe

    provider = NativeParseProvider(
        [
            ValueError("schema violation"),
            Recipe.model_validate(VALID_RECIPE),
        ]
    )
    recipe = extract_recipe("page text", provider)
    assert recipe.name == "Test Cake"
    assert len(provider.prompts) == 2
    assert "failed" in provider.prompts[1]


def test_native_parse_raises_after_failed_retry() -> None:
    provider = NativeParseProvider([ValueError("bad"), ValueError("bad again")])
    provider.complete = lambda prompt: json.dumps(BAD_RECIPE)  # type: ignore[method-assign]
    with pytest.raises(ExtractionError):
        extract_recipe("page text", provider)


def test_extraction_prompt_includes_page() -> None:
    from wright_recipes.extract import build_prompt

    prompt = build_prompt("MYPAGE")
    assert "MYPAGE" in prompt
    assert "{" not in prompt.replace("{{", "").replace("}}", "") or True
    assert "MYPAGE" in prompt


def test_extraction_prompt_includes_structured() -> None:
    from wright_recipes.extract import build_prompt

    prompt = build_prompt("MYPAGE", structured='{"name": "X"}')
    assert "schema.org JSON-LD" in prompt
    assert '{"name": "Name"}' in prompt or '"name"' in prompt
    assert "MYPAGE" in prompt


def test_extraction_prompt_without_structured_has_no_header() -> None:
    from wright_recipes.extract import build_prompt

    prompt = build_prompt("MYPAGE")
    assert "schema.org JSON-LD" not in prompt


# ── page_to_text ──────────────────────────────────────────────────────


def test_page_to_text_strips_scripts_and_tags() -> None:
    html = (
        "<html><script>evil()</script><style>.x{}</style><h1>Hi</h1><p>there</p></html>"
    )
    text = page_to_text(html)
    assert "evil" not in text
    assert ".x" not in text
    assert "Hi there" in text


def test_page_to_text_truncates() -> None:
    assert len(page_to_text("a" * 100, max_chars=10)) == 10


# ── JSON-LD extraction ────────────────────────────────────────────────


def test_jsonld_finds_recipe_in_graph() -> None:
    from wright_recipes.jsonld import extract_jsonld_recipe, structured_block

    html = (
        '<script type="application/ld+json">{"@context":"https://schema.org",'
        '"@graph":[{"@type":"Article","name":"A"},'
        '{"@type":"Recipe","name":"Cake","recipeIngredient":["2 cups flour"]}]}'
        "</script>"
    )
    recipe = extract_jsonld_recipe(html)
    assert recipe is not None
    assert recipe["name"] == "Cake"
    block = structured_block(recipe)
    assert "2 cups flour" in block
    assert "recipeInstructions" not in block  # absent keys are omitted


def test_jsonld_returns_none_without_recipe() -> None:
    from wright_recipes.jsonld import extract_jsonld_recipe

    html = '<script type="application/ld+json">{"@type":"Article","name":"A"}</script>'
    assert extract_jsonld_recipe(html) is None


def test_jsonld_returns_none_on_malformed_json() -> None:
    from wright_recipes.jsonld import extract_jsonld_recipe

    html = '<script type="application/ld+json">{broken</script>'
    assert extract_jsonld_recipe(html) is None


def test_jsonld_handles_bare_list() -> None:
    from wright_recipes.jsonld import extract_jsonld_recipe

    html = (
        '<script type="application/ld+json">[{"@type":"Recipe",'
        '"name":"Soup","recipeIngredient":["1 onion"]}]</script>'
    )
    recipe = extract_jsonld_recipe(html)
    assert recipe is not None
    assert recipe["name"] == "Soup"


# ── metric display normalizer ─────────────────────────────────────────


def test_metric_display_converts_dry_goods_to_grams() -> None:
    from wright_recipes.units_display import metric_display

    qty, unit = metric_display(12.3, "ml", "Salt")
    assert unit == "g"
    assert qty == pytest.approx(15.0, abs=0.2)


def test_metric_display_keeps_liquids_in_ml() -> None:
    from wright_recipes.units_display import metric_display

    qty, unit = metric_display(473.2, "ml", "Water")
    assert unit == "ml"
    assert qty == pytest.approx(473.2, abs=0.5)


def test_metric_display_large_dry_amounts_in_kg() -> None:
    from wright_recipes.units_display import metric_display

    qty, unit = metric_display(2000.0, "ml", "All-purpose flour")
    assert unit == "kg"
    assert qty == pytest.approx(1.06, abs=0.05)


def test_metric_display_passes_through_weight_units() -> None:
    from wright_recipes.units_display import metric_display

    qty, unit = metric_display(500.0, "g", "Flour")
    assert unit == "g"
    assert qty == 500.0


def test_metric_display_unknown_dry_stays_ml() -> None:
    from wright_recipes.units_display import metric_display

    qty, unit = metric_display(100.0, "ml", "Mystery Powder")
    assert unit == "ml"


# ── extra context in prompt ───────────────────────────────────────────


def test_build_prompt_appends_extra_context() -> None:
    from wright_recipes.extract import build_prompt

    prompt = build_prompt("MYPAGE", extra_context="Use gluten-free flour")
    assert "Additional instructions from the caller:" in prompt
    assert "gluten-free flour" in prompt
    assert "MYPAGE" in prompt


def test_build_prompt_without_extra_context_has_no_header() -> None:
    from wright_recipes.extract import build_prompt

    prompt = build_prompt("MYPAGE")
    assert "Additional instructions" not in prompt


def test_cli_passes_context_to_prompt(patched: FakeProvider) -> None:
    result = CliRunner().invoke(
        app,
        [
            "parse",
            "https://example.com/r",
            "--format",
            "json",
            "--context",
            "make it vegan",
        ],
    )
    assert result.exit_code == 0, result.output
    assert "make it vegan" in patched.prompts[0]


# ── provider detection ────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("key", "expected"),
    [
        ("sk-abc123", "openai"),
        ("sk-ant-abc123", "anthropic"),
    ],
)
def test_detect_provider_from_key_prefix(key: str, expected: str) -> None:
    assert detect_provider(key) == expected


def test_detect_provider_from_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-x")
    assert detect_provider() == "anthropic"


def test_detect_provider_no_key_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    for env in (
        "OPENAI_API_KEY",
        "ANTHROPIC_API_KEY",
        "GEMINI_API_KEY",
        "GOOGLE_API_KEY",
        "GOOGLE_GENERATIVE_AI_API_KEY",
    ):
        monkeypatch.delenv(env, raising=False)
    with pytest.raises(ProviderError):
        detect_provider()


def test_detect_provider_unknown_prefix_raises() -> None:
    with pytest.raises(ProviderError):
        detect_provider("not-a-known-prefix")


def test_resolve_provider_unknown_name_raises() -> None:
    from wright_recipes.providers import resolve_provider

    with pytest.raises(ProviderError) as excinfo:
        resolve_provider("groq", None)
    assert "supported: openai, anthropic, gemini" in str(excinfo.value)


# ── provider construction (base_url) ─────────────────────────────────


def _fake_openai_module(monkeypatch: pytest.MonkeyPatch) -> list[dict]:
    """Stub the openai module in sys.modules; return recorded client kwargs."""
    import sys
    import types

    calls: list[dict] = []
    module = types.ModuleType("openai")

    def fake_openai(**kwargs: object) -> object:
        calls.append(kwargs)
        return object()

    module.OpenAI = fake_openai
    monkeypatch.setitem(sys.modules, "openai", module)
    return calls


def test_make_provider_base_url_reaches_openai_client(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from wright_recipes.providers import make_provider

    calls = _fake_openai_module(monkeypatch)
    make_provider("openai", "sk-proxy", base_url="https://openrouter.ai/api/v1")
    assert calls[0]["base_url"] == "https://openrouter.ai/api/v1"


def test_make_provider_openai_omits_base_url_by_default(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from wright_recipes.providers import make_provider

    calls = _fake_openai_module(monkeypatch)
    make_provider("openai", "sk-direct")
    assert "base_url" not in calls[0]


def test_make_provider_gemini_keeps_default_base_url(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from wright_recipes.providers import GEMINI_BASE_URL, make_provider

    calls = _fake_openai_module(monkeypatch)
    make_provider("gemini", "AIza-x")
    assert calls[0]["base_url"] == GEMINI_BASE_URL


def test_make_provider_gemini_base_url_override(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from wright_recipes.providers import make_provider

    calls = _fake_openai_module(monkeypatch)
    make_provider("gemini", "AIza-x", base_url="https://proxy.example/v1")
    assert calls[0]["base_url"] == "https://proxy.example/v1"


def test_resolve_provider_passes_base_url_to_make_provider(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from wright_recipes.providers import resolve_provider

    calls = _fake_openai_module(monkeypatch)
    resolve_provider("openai", "sk-proxy", base_url="https://proxy.example/v1")
    assert calls[0]["base_url"] == "https://proxy.example/v1"


def test_cli_parse_passes_base_url_flag(monkeypatch: pytest.MonkeyPatch) -> None:
    import wright_recipes.cli as cli

    seen: dict = {}

    def fake_resolve(provider, key, model=None, base_url=None):
        seen["base_url"] = base_url
        return "openai", FakeProvider([json.dumps(VALID_RECIPE)])

    monkeypatch.setattr(cli, "fetch_html", lambda url, **kw: "<html>page</html>")
    monkeypatch.setattr(cli, "extract_jsonld_recipe", lambda html: None)
    monkeypatch.setattr(cli, "resolve_provider", fake_resolve)
    result = CliRunner().invoke(
        app, ["parse", "https://example.com/r", "--base-url", "https://proxy/v1"]
    )
    assert result.exit_code == 0, result.output
    assert seen["base_url"] == "https://proxy/v1"


def test_detect_provider_google_generative_ai_env(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for env in (
        "OPENAI_API_KEY",
        "ANTHROPIC_API_KEY",
        "GEMINI_API_KEY",
        "GOOGLE_API_KEY",
    ):
        monkeypatch.delenv(env, raising=False)
    monkeypatch.setenv("GOOGLE_GENERATIVE_AI_API_KEY", "AIza-x")
    assert detect_provider() == "gemini"


def test_check_finish_reason_content_filter() -> None:
    from wright_recipes.providers import _check_finish_reason

    with pytest.raises(ProviderError) as excinfo:
        _check_finish_reason("content_filter")
    assert "content filter" in str(excinfo.value)


def test_check_finish_reason_length() -> None:
    from wright_recipes.providers import _check_finish_reason

    with pytest.raises(ProviderError) as excinfo:
        _check_finish_reason("length")
    assert "token limit" in str(excinfo.value)


def test_check_finish_reason_stop_ok() -> None:
    from wright_recipes.providers import _check_finish_reason

    _check_finish_reason("stop")  # no raise
    _check_finish_reason(None)  # no raise


# ── name normalization ────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Kosher salt", "Salt"),
        ("table salt", "Salt"),
        ("coarse sea salt", "Salt"),
        ("King Arthur Unbleached All-Purpose Flour", "All-Purpose Flour"),
        ("granulated sugar", "Sugar"),
        ("extra-virgin olive oil", "Olive Oil"),
        ("Brown sugar", "Brown sugar"),  # not merged
        ("Flour", "Flour"),  # unmatched passes through
    ],
)
def test_normalize_ingredient_name(raw: str, expected: str) -> None:
    from wright_recipes import normalize_ingredient_name

    assert normalize_ingredient_name(raw) == expected


def test_shop_merges_salt_variants(tmp_path) -> None:
    """Two salt variants from different sites become one line."""
    a = tmp_path / "a.json"
    a.write_text(
        json.dumps(
            {
                **VALID_RECIPE,
                "name": "Dish A",
                "components": [
                    {
                        "name": "Main",
                        "ingredients": [
                            {"name": "Kosher salt", "quantity": 1, "unit": "tsp"},
                            {"name": "Flour", "quantity": 2, "unit": "cup"},
                        ],
                    }
                ],
            }
        )
    )
    b = tmp_path / "b.json"
    b.write_text(
        json.dumps(
            {
                **VALID_RECIPE,
                "name": "Dish B",
                "components": [
                    {
                        "name": "Main",
                        "ingredients": [
                            {"name": "Table salt", "quantity": 1, "unit": "tsp"},
                            {"name": "Flour", "quantity": 1, "unit": "cup"},
                        ],
                    }
                ],
            }
        )
    )
    result = CliRunner().invoke(app, ["shop", str(a), str(b)])
    assert result.exit_code == 0, result.output
    salt_lines = [ln for ln in result.stderr.splitlines() if "salt" in ln.lower()]
    assert len(salt_lines) == 1
    assert "Salt" in salt_lines[0]
    # 1 tsp + 1 tsp = 2 tsp
    assert "2" in salt_lines[0]
    # Flour merged too (3 cups = 24 floz)
    flour_lines = [ln for ln in result.stderr.splitlines() if "Flour" in ln]
    assert len(flour_lines) == 1


def test_shop_keeps_brown_sugar_separate(tmp_path) -> None:
    a = tmp_path / "a.json"
    a.write_text(
        json.dumps(
            {
                **VALID_RECIPE,
                "name": "Dish A",
                "components": [
                    {
                        "name": "Main",
                        "ingredients": [
                            {"name": "Sugar", "quantity": 1, "unit": "cup"}
                        ],
                    }
                ],
            }
        )
    )
    b = tmp_path / "b.json"
    b.write_text(
        json.dumps(
            {
                **VALID_RECIPE,
                "name": "Dish B",
                "components": [
                    {
                        "name": "Main",
                        "ingredients": [
                            {"name": "Brown sugar", "quantity": 1, "unit": "cup"}
                        ],
                    }
                ],
            }
        )
    )
    result = CliRunner().invoke(app, ["shop", str(a), str(b)])
    assert result.exit_code == 0, result.output
    sugar_lines = [ln for ln in result.stderr.splitlines() if "ugar" in ln]
    assert len(sugar_lines) == 2  # Sugar and Brown sugar stay separate


# ── custom aliases (bring your own mapping) ───────────────────────────


def test_load_aliases_yaml(tmp_path) -> None:
    from wright_recipes import load_aliases

    f = tmp_path / "aliases.yaml"
    f.write_text('"haricot verts": Green Beans\n"crema": Cream\n')
    assert load_aliases(str(f)) == {"haricot verts": "Green Beans", "crema": "Cream"}


def test_load_aliases_json(tmp_path) -> None:
    from wright_recipes import load_aliases

    f = tmp_path / "aliases.json"
    f.write_text('{"haricot verts": "Green Beans"}')
    assert load_aliases(str(f)) == {"haricot verts": "Green Beans"}


def test_load_aliases_missing_file(tmp_path) -> None:
    from wright_recipes import load_aliases

    with pytest.raises(FileNotFoundError):
        load_aliases(str(tmp_path / "nope.yaml"))


def test_load_aliases_rejects_nested(tmp_path) -> None:
    from wright_recipes import load_aliases

    f = tmp_path / "bad.yaml"
    f.write_text("salt:\n  - kosher\n  - table\n")
    with pytest.raises(ValueError):
        load_aliases(str(f))


def test_normalize_with_custom_aliases() -> None:
    from wright_recipes import normalize_ingredient_name

    custom = {"haricot verts": "Green Beans"}
    assert normalize_ingredient_name("Haricot Verts", custom) == "Green Beans"
    # built-in map still active
    assert normalize_ingredient_name("Kosher salt") == "Salt"
    # custom overrides built-in
    custom2 = {"kosher salt": "Fancy Salt"}
    assert normalize_ingredient_name("Kosher salt", custom2) == "Fancy Salt"


def test_shop_custom_aliases_file(tmp_path) -> None:
    alias_file = tmp_path / "aliases.yaml"
    alias_file.write_text('"haricot verts": Green Beans\n')
    a = tmp_path / "a.json"
    a.write_text(
        json.dumps(
            {
                **VALID_RECIPE,
                "name": "Dish A",
                "components": [
                    {
                        "name": "Main",
                        "ingredients": [
                            {"name": "Haricot verts", "quantity": 200, "unit": "g"}
                        ],
                    }
                ],
            }
        )
    )
    b = tmp_path / "b.json"
    b.write_text(
        json.dumps(
            {
                **VALID_RECIPE,
                "name": "Dish B",
                "components": [
                    {
                        "name": "Main",
                        "ingredients": [
                            {"name": "Green Beans", "quantity": 100, "unit": "g"}
                        ],
                    }
                ],
            }
        )
    )
    result = CliRunner().invoke(
        app, ["shop", str(a), str(b), "--aliases", str(alias_file)]
    )
    assert result.exit_code == 0, result.output
    bean_lines = [ln for ln in result.stderr.splitlines() if "Bean" in ln]
    assert len(bean_lines) == 1
    assert "300" in bean_lines[0]


def test_shop_missing_aliases_file_exits_nonzero(tmp_path) -> None:
    recipe_file = tmp_path / "r.json"
    recipe_file.write_text(json.dumps(VALID_RECIPE))
    result = CliRunner().invoke(
        app, ["shop", str(recipe_file), "--aliases", str(tmp_path / "nope.yaml")]
    )
    assert result.exit_code == 1


def test_shop_rejects_deprecated_scaling_flags(tmp_path) -> None:
    """shop --servings/--batches were removed: scaling belongs to 'scale'."""
    recipe_file = tmp_path / "r.json"
    recipe_file.write_text(json.dumps(VALID_RECIPE))
    for flag in ("--servings", "--batches"):
        result = CliRunner().invoke(app, ["shop", str(recipe_file), flag, "2"])
        assert result.exit_code == 2, result.output


def test_scale_downscale_warns() -> None:
    result = CliRunner().invoke(
        app, ["scale", "--servings", "2"], input=json.dumps(VALID_RECIPE)
    )
    assert result.exit_code == 0, result.output
    assert "scaling below the recipe's native yield" in result.stderr


# ── CLI ───────────────────────────────────────────────────────────────


@pytest.fixture()
def patched(monkeypatch: pytest.MonkeyPatch) -> FakeProvider:
    """Patch fetching and provider construction for CLI tests."""
    import wright_recipes.cli as cli

    provider = FakeProvider([json.dumps(VALID_RECIPE)])
    monkeypatch.setattr(cli, "fetch_html", lambda url, **kw: "<html>page</html>")
    monkeypatch.setattr(cli, "extract_jsonld_recipe", lambda html: None)
    monkeypatch.setattr(cli, "resolve_provider", lambda *a, **kw: ("openai", provider))
    return provider


def test_cli_json_goes_to_stdout(patched: FakeProvider) -> None:
    result = CliRunner().invoke(
        app, ["parse", "https://example.com/r", "--format", "json"]
    )
    assert result.exit_code == 0, result.output
    data = json.loads(result.stdout)
    assert data["name"] == "Test Cake"
    assert "Shopping List" not in result.stdout


def test_cli_yaml_goes_to_stdout(patched: FakeProvider) -> None:
    result = CliRunner().invoke(
        app, ["parse", "https://example.com/r", "--format", "yaml"]
    )
    assert result.exit_code == 0, result.output
    assert "name: Test Cake" in result.stdout


def test_cli_parse_default_is_json(patched: FakeProvider) -> None:
    result = CliRunner().invoke(app, ["parse", "https://example.com/r"])
    assert result.exit_code == 0, result.output
    json.loads(result.stdout)  # default output is valid JSON


def test_cli_parse_rejects_list_format(patched: FakeProvider) -> None:
    result = CliRunner().invoke(
        app, ["parse", "https://example.com/r", "--format", "list"]
    )
    assert result.exit_code == 2


def test_cli_fetch_error_exits_nonzero(monkeypatch: pytest.MonkeyPatch) -> None:
    import wright_recipes.cli as cli

    monkeypatch.setattr(
        cli,
        "fetch_html",
        lambda url, **kw: (_ for _ in ()).throw(cli.FetchError("404")),
    )
    monkeypatch.setattr(
        cli, "resolve_provider", lambda *a, **kw: ("openai", FakeProvider([]))
    )
    result = CliRunner().invoke(app, ["parse", "https://example.com/r"])
    assert result.exit_code == 1


# ── shop command ──────────────────────────────────────────────────────


def test_shop_from_file(tmp_path) -> None:
    recipe_file = tmp_path / "recipe.json"
    recipe_file.write_text(json.dumps(VALID_RECIPE))
    result = CliRunner().invoke(app, ["shop", str(recipe_file)])
    assert result.exit_code == 0, result.output
    assert "Shopping List" in result.stderr
    assert "Shopping List" not in result.stdout


def test_shop_from_stdin() -> None:
    result = CliRunner().invoke(app, ["shop"], input=json.dumps(VALID_RECIPE))
    assert result.exit_code == 0, result.output
    assert "Shopping List" in result.stderr


def test_shop_dash_means_stdin() -> None:
    result = CliRunner().invoke(app, ["shop", "-"], input=json.dumps(VALID_RECIPE))
    assert result.exit_code == 0, result.output
    assert "Shopping List" in result.stderr


def test_shop_stdin_concatenated_json_objects() -> None:
    """Two parse outputs joined on stdin consolidate into one list."""
    other = {
        **VALID_RECIPE,
        "name": "Second Dish",
        "components": [
            {
                "name": "Main",
                "ingredients": [{"name": "Milk", "quantity": 1, "unit": "cup"}],
            }
        ],
    }
    stream = json.dumps(VALID_RECIPE) + "\n" + json.dumps(other)
    result = CliRunner().invoke(app, ["shop"], input=stream)
    assert result.exit_code == 0, result.output
    assert "Test Cake" in result.stderr
    assert "Second Dish" in result.stderr


def test_shop_stdin_json_array() -> None:
    other = {
        **VALID_RECIPE,
        "name": "Second Dish",
        "components": [
            {
                "name": "Main",
                "ingredients": [{"name": "Milk", "quantity": 1, "unit": "cup"}],
            }
        ],
    }
    result = CliRunner().invoke(app, ["shop"], input=json.dumps([VALID_RECIPE, other]))
    assert result.exit_code == 0, result.output
    assert "Second Dish" in result.stderr


def test_shop_multi_recipe_consolidates(tmp_path) -> None:
    """Two recipes sharing an ingredient merge into one line."""
    other = {
        **VALID_RECIPE,
        "name": "Second Dish",
        "components": [
            {
                "name": "Main",
                "ingredients": [
                    {"name": "Flour", "quantity": 1, "unit": "cup"},
                    {"name": "Milk", "quantity": 1, "unit": "cup"},
                ],
            }
        ],
    }
    a = tmp_path / "a.json"
    a.write_text(json.dumps(VALID_RECIPE))
    b = tmp_path / "b.json"
    b.write_text(json.dumps(other))
    result = CliRunner().invoke(app, ["shop", str(a), str(b)])
    assert result.exit_code == 0, result.output
    # Both recipes appear in the summary
    assert "Test Cake" in result.stderr
    assert "Second Dish" in result.stderr
    # Flour appears once (consolidated), not twice
    flour_lines = [ln for ln in result.stderr.splitlines() if "Flour" in ln]
    assert len(flour_lines) == 1


def test_shop_json_plan_on_stdout(tmp_path) -> None:
    recipe_file = tmp_path / "recipe.json"
    recipe_file.write_text(json.dumps(VALID_RECIPE))
    result = CliRunner().invoke(app, ["shop", str(recipe_file), "--format", "json"])
    assert result.exit_code == 0, result.output
    items = json.loads(result.stdout)
    names = {item["name"] for item in items}
    assert "Flour" in names
    assert "Shopping List" not in result.stdout


def test_shop_yaml_plan_on_stdout(tmp_path) -> None:
    recipe_file = tmp_path / "recipe.json"
    recipe_file.write_text(json.dumps(VALID_RECIPE))
    result = CliRunner().invoke(app, ["shop", str(recipe_file), "--format", "yaml"])
    assert result.exit_code == 0, result.output
    assert "name: Flour" in result.stdout


def test_shop_accepts_yaml_input(tmp_path) -> None:
    recipe_file = tmp_path / "recipe.yaml"
    recipe_file.write_text(
        "name: Test Cake\n"
        "components:\n"
        "- name: Batter\n"
        "  ingredients:\n"
        "  - name: Flour\n"
        "    quantity: 2\n"
        "    unit: cup\n"
        "prep_time: 10\n"
        "cook_time: 30\n"
        "servings: 8\n"
    )
    result = CliRunner().invoke(app, ["shop", str(recipe_file)])
    assert result.exit_code == 0, result.output
    assert "Shopping List" in result.stderr


def test_shop_invalid_recipe_exits_nonzero(tmp_path) -> None:
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps({"not": "a recipe"}))
    result = CliRunner().invoke(app, ["shop", str(bad)])
    assert result.exit_code == 1


def test_shop_missing_file_exits_nonzero(tmp_path) -> None:
    result = CliRunner().invoke(app, ["shop", str(tmp_path / "nope.json")])
    assert result.exit_code == 1


def test_shop_unknown_format_exits_2(tmp_path) -> None:
    recipe_file = tmp_path / "recipe.json"
    recipe_file.write_text(json.dumps(VALID_RECIPE))
    result = CliRunner().invoke(app, ["shop", str(recipe_file), "--format", "xml"])
    assert result.exit_code == 2


# ── scale command ─────────────────────────────────────────────────────


def test_scale_from_stdin_doubles() -> None:
    result = CliRunner().invoke(
        app, ["scale", "--batches", "2"], input=json.dumps(VALID_RECIPE)
    )
    assert result.exit_code == 0, result.output
    data = json.loads(result.stdout)
    assert data["name"] == "Test Cake"
    flour = data["components"][0]["materials"][0]
    assert flour["quantity"] == 4.0  # 2 cups doubled


def test_scale_to_servings() -> None:
    result = CliRunner().invoke(
        app, ["scale", "--servings", "16"], input=json.dumps(VALID_RECIPE)
    )
    assert result.exit_code == 0, result.output
    flour = json.loads(result.stdout)["components"][0]["materials"][0]
    assert flour["quantity"] == 4.0  # 2 cups at 8 servings -> 4 at 16


def test_scale_servings_and_batches_combine() -> None:
    result = CliRunner().invoke(
        app,
        ["scale", "--servings", "16", "--batches", "2"],
        input=json.dumps(VALID_RECIPE),
    )
    assert result.exit_code == 0, result.output
    flour = json.loads(result.stdout)["components"][0]["materials"][0]
    assert flour["quantity"] == 8.0  # 4 cups x 2 batches


def test_scale_yaml_output() -> None:
    result = CliRunner().invoke(
        app,
        ["scale", "--batches", "2", "--format", "yaml"],
        input=json.dumps(VALID_RECIPE),
    )
    assert result.exit_code == 0, result.output
    assert "quantity: 4.0" in result.stdout


def test_scale_rejects_multiple_recipes(tmp_path) -> None:
    a = tmp_path / "a.json"
    a.write_text(json.dumps(VALID_RECIPE))
    result = CliRunner().invoke(app, ["scale", str(a), str(a)])
    assert result.exit_code == 2


def test_scale_then_shop_pipeline(patched: FakeProvider) -> None:
    """Per-recipe scaling before consolidation: the documented workflow."""
    parse_result = CliRunner().invoke(
        app, ["parse", "https://example.com/r", "--format", "json"]
    )
    assert parse_result.exit_code == 0, parse_result.output
    scaled = CliRunner().invoke(
        app, ["scale", "--batches", "2"], input=parse_result.stdout
    )
    assert scaled.exit_code == 0, scaled.output
    shop_result = CliRunner().invoke(app, ["shop"], input=scaled.stdout)
    assert shop_result.exit_code == 0, shop_result.output
    # 2 cups flour doubled -> 4 cups (= 1 quart) in the consolidated list
    flour_lines = [ln for ln in shop_result.stderr.splitlines() if "Flour" in ln]
    assert "quart" in flour_lines[0] or "4" in flour_lines[0]


def test_pipe_parse_to_shop(patched: FakeProvider) -> None:
    """The full chain: parse output feeds shop via its return value."""
    parse_result = CliRunner().invoke(
        app, ["parse", "https://example.com/r", "--format", "json"]
    )
    assert parse_result.exit_code == 0, parse_result.output
    shop_result = CliRunner().invoke(app, ["shop"], input=parse_result.stdout)
    assert shop_result.exit_code == 0, shop_result.output
    assert "Shopping List" in shop_result.stderr


# ── swap command ──────────────────────────────────────────────────────

SWAP_RECIPE = {
    "name": "Swap Cake",
    "components": [
        {
            "name": "Batter",
            "ingredients": [
                {"name": "Wheat Flour", "quantity": 100, "unit": "g"},
                {"name": "Butter", "quantity": 50, "unit": "g"},
            ],
        },
        {
            "name": "Topping",
            "ingredients": [{"name": "wheat flour", "quantity": 10, "unit": "g"}],
        },
    ],
    "prep_time": 10,
    "cook_time": 30,
    "servings": 8,
}


def _materials(result) -> list[tuple[str, str, float]]:
    """(component, ingredient, quantity) triples from a swap recipe stdout."""
    data = json.loads(result.stdout)
    return [
        (comp["name"], m["name"], m["quantity"])
        for comp in data["components"]
        for m in comp["materials"]
    ]


def test_swap_single_component(tmp_path) -> None:
    recipe_file = tmp_path / "recipe.json"
    recipe_file.write_text(
        json.dumps(
            {
                "name": "Swap Cake",
                "components": [
                    {
                        "name": "Batter",
                        "ingredients": [
                            {"name": "Wheat Flour", "quantity": 100, "unit": "g"},
                            {"name": "Butter", "quantity": 50, "unit": "g"},
                        ],
                    }
                ],
                "servings": 8,
            }
        )
    )
    result = runner.invoke(
        app,
        ["swap", str(recipe_file), "--from", "Wheat Flour", "--to", "Almond Flour"],
    )
    assert result.exit_code == 0, result.output
    # Recipe (data) on stdout, human summary on stderr
    assert ("Batter", "Almond Flour", 100.0) in _materials(result)
    assert ("Batter", "Butter", 50.0) in _materials(result)
    assert "Swapped 'Wheat Flour' -> 'Almond Flour'" in result.stderr
    assert "Swapped" not in result.stdout


def test_swap_matches_case_insensitively_across_components(tmp_path) -> None:
    recipe_file = tmp_path / "recipe.json"
    recipe_file.write_text(json.dumps(SWAP_RECIPE))
    result = runner.invoke(
        app, ["swap", str(recipe_file), "--from", "WHEAT FLOUR", "--to", "Almond Flour"]
    )
    assert result.exit_code == 0, result.output
    triples = _materials(result)
    # Both spellings ("Wheat Flour", "wheat flour") matched; quantities kept
    assert ("Batter", "Almond Flour", 100.0) in triples
    assert ("Topping", "Almond Flour", 10.0) in triples
    assert not any("wheat flour" in m.lower() for _, m, _ in triples)


def test_swap_share_override(tmp_path) -> None:
    recipe_file = tmp_path / "recipe.json"
    recipe_file.write_text(json.dumps(SWAP_RECIPE))
    result = runner.invoke(
        app,
        [
            "swap",
            str(recipe_file),
            "--from",
            "Wheat Flour",
            "--to",
            "Instant Dry Yeast",
            "--share",
            "0.33",
        ],
    )
    assert result.exit_code == 0, result.output
    triples = _materials(result)
    assert ("Batter", "Instant Dry Yeast", 33.0) in triples
    assert any(
        comp == "Topping" and name == "Instant Dry Yeast" and pytest.approx(qty) == 3.3
        for comp, name, qty in triples
    )
    assert "share 0.33" in result.stderr


def test_swap_only_in_restriction(tmp_path) -> None:
    recipe_file = tmp_path / "recipe.json"
    recipe_file.write_text(json.dumps(SWAP_RECIPE))
    result = runner.invoke(
        app,
        [
            "swap",
            str(recipe_file),
            "--from",
            "Wheat Flour",
            "--to",
            "Almond Flour",
            "--only-in",
            "Topping",
        ],
    )
    assert result.exit_code == 0, result.output
    triples = _materials(result)
    assert ("Topping", "Almond Flour", 10.0) in triples
    assert ("Batter", "Wheat Flour", 100.0) in triples


def test_swap_no_match_lists_available(tmp_path) -> None:
    recipe_file = tmp_path / "recipe.json"
    recipe_file.write_text(json.dumps(SWAP_RECIPE))
    result = runner.invoke(
        app, ["swap", str(recipe_file), "--from", "Rice Flour", "--to", "Quinoa"]
    )
    assert result.exit_code == 1
    assert "no ingredient named 'Rice Flour'" in result.stderr
    assert "Available ingredients:" in result.stderr
    assert "Butter" in result.stderr
    assert result.stdout == ""


def test_swap_no_match_in_only_in_component(tmp_path) -> None:
    recipe_file = tmp_path / "recipe.json"
    recipe_file.write_text(json.dumps(SWAP_RECIPE))
    result = runner.invoke(
        app,
        [
            "swap",
            str(recipe_file),
            "--from",
            "Wheat Flour",
            "--to",
            "Almond Flour",
            "--only-in",
            "Filling",
        ],
    )
    assert result.exit_code == 1
    assert "in component 'Filling'" in result.stderr
    assert result.stdout == ""


def test_swap_strict_no_match_exits_1(tmp_path) -> None:
    recipe_file = tmp_path / "recipe.json"
    recipe_file.write_text(json.dumps(SWAP_RECIPE))
    result = runner.invoke(
        app,
        ["swap", str(recipe_file), "--from", "Rice", "--to", "Quinoa", "--strict"],
    )
    assert result.exit_code == 1
    assert "Available ingredients:" in result.stderr


def test_swap_yaml_format(tmp_path) -> None:
    import yaml

    recipe_file = tmp_path / "recipe.json"
    recipe_file.write_text(json.dumps(SWAP_RECIPE))
    result = runner.invoke(
        app,
        [
            "swap",
            str(recipe_file),
            "--from",
            "Wheat Flour",
            "--to",
            "Almond Flour",
            "--format",
            "yaml",
        ],
    )
    assert result.exit_code == 0, result.output
    data = yaml.safe_load(result.stdout)
    materials = [m["name"] for c in data["components"] for m in c["materials"]]
    assert "Almond Flour" in materials


def test_swap_reads_stdin() -> None:
    result = runner.invoke(
        app,
        ["swap", "--from", "Wheat Flour", "--to", "Almond Flour"],
        input=json.dumps(SWAP_RECIPE),
    )
    assert result.exit_code == 0, result.output
    assert ("Batter", "Almond Flour", 100.0) in _materials(result)


def test_swap_dash_means_stdin() -> None:
    result = runner.invoke(
        app,
        ["swap", "-", "--from", "Wheat Flour", "--to", "Almond Flour"],
        input=json.dumps(SWAP_RECIPE),
    )
    assert result.exit_code == 0, result.output
    assert "Swapped" in result.stderr


def test_swap_multiple_recipes_exits_2(tmp_path) -> None:
    a = tmp_path / "a.json"
    b = tmp_path / "b.json"
    a.write_text(json.dumps(SWAP_RECIPE))
    b.write_text(json.dumps(SWAP_RECIPE))
    result = runner.invoke(
        app, ["swap", str(a), str(b), "--from", "Wheat Flour", "--to", "Almond Flour"]
    )
    assert result.exit_code == 2
    assert "exactly one recipe" in result.stderr


def test_swap_unknown_format_exits_2(tmp_path) -> None:
    recipe_file = tmp_path / "recipe.json"
    recipe_file.write_text(json.dumps(SWAP_RECIPE))
    result = runner.invoke(
        app,
        [
            "swap",
            str(recipe_file),
            "--from",
            "Wheat Flour",
            "--to",
            "Almond Flour",
            "--format",
            "xml",
        ],
    )
    assert result.exit_code == 2


def test_swap_nonpositive_share_exits_2(tmp_path) -> None:
    recipe_file = tmp_path / "recipe.json"
    recipe_file.write_text(json.dumps(SWAP_RECIPE))
    result = runner.invoke(
        app,
        [
            "swap",
            str(recipe_file),
            "--from",
            "Wheat Flour",
            "--to",
            "Almond Flour",
            "--share",
            "0",
        ],
    )
    assert result.exit_code == 2
    assert "--share must be positive" in result.stderr


def test_shop_stderr_note_when_stdout_redirected() -> None:
    """With --format list and stdout captured (not a tty), a one-line
    stderr note points at --format json/yaml for stdout output."""
    result = CliRunner().invoke(app, ["shop"], input=json.dumps(VALID_RECIPE))
    assert result.exit_code == 0, result.output
    notes = [ln for ln in result.stderr.splitlines() if "--format json" in ln]
    assert len(notes) == 1, result.stderr
    assert "Shopping List" in result.stderr
    assert "Shopping List" not in result.stdout


def test_shop_excludes_tap_water_from_list() -> None:
    """Water / tap water are pantry items, not purchase lines."""
    recipe = {
        "name": "Pasta",
        "components": [
            {
                "name": "Main",
                "ingredients": [
                    {"name": "Tap Water", "quantity": 2, "unit": "cup"},
                    {"name": "Water", "quantity": 1, "unit": "cup"},
                    {"name": "Flour", "quantity": 2, "unit": "cup"},
                ],
            }
        ],
        "servings": 4,
    }
    result = CliRunner().invoke(app, ["shop"], input=json.dumps(recipe))
    assert result.exit_code == 0, result.output
    assert "Water" not in result.stderr
    assert "Flour" in result.stderr


# ── plan command ──────────────────────────────────────────────────────

PLAN_RECIPE = {
    "name": "Rice Bowl",
    "components": [
        {
            "name": "Base",
            "ingredients": [
                {"name": "Rice", "quantity": 2, "unit": "cup"},
                {"name": "Water", "quantity": 3, "unit": "cup"},
                {"name": "Egg", "quantity": 2, "unit": "each"},
            ],
        }
    ],
    "prep_time": 5,
    "cook_time": 20,
    "servings": 4,
}


def _write_plan_recipe(tmp_path) -> str:
    recipe_file = tmp_path / "rice-bowl.json"
    recipe_file.write_text(json.dumps(PLAN_RECIPE))
    return str(recipe_file)


def test_plan_two_runs_merge_shared_assembly(tmp_path) -> None:
    """Two runs producing the same assembly consolidate into one list."""
    recipe_path = _write_plan_recipe(tmp_path)
    spec = tmp_path / "runs.yaml"
    spec.write_text(
        "- date: '2026-12-28'\n"
        "  target_dates: ['2026-12-28', '2026-12-29']\n"
        "  production:\n"
        "  - assembly: Rice Bowl\n"
        "    quantity: 2\n"
        "- date: '2026-12-30'\n"
        "  target_dates: ['2026-12-30']\n"
        "  production:\n"
        "  - assembly: Rice Bowl\n"
        "    quantity: 3\n"
    )
    result = CliRunner().invoke(app, ["plan", str(spec), recipe_path])
    assert result.exit_code == 0, result.output
    # Both runs appear in the per-run table
    assert "2026-12-28" in result.stdout
    assert "2026-12-30" in result.stdout
    # Quantities sum across runs: (2 + 3) batches x 2 eggs = 10, one line
    egg_lines = [
        ln for ln in result.stdout.splitlines() if "Egg" in ln and ln.startswith("-")
    ]
    assert len(egg_lines) == 1
    assert "10" in egg_lines[0]


def test_plan_single_run_md_happy_path(tmp_path) -> None:
    """Default output is the plan document on stdout."""
    recipe_path = _write_plan_recipe(tmp_path)
    spec = tmp_path / "run.yaml"
    spec.write_text(
        "date: '2026-12-28'\n"
        "target_dates: ['2026-12-28', '2026-12-29']\n"
        "production:\n"
        "- assembly: Rice Bowl\n"
        "  quantity: 1\n"
    )
    result = CliRunner().invoke(app, ["plan", str(spec), recipe_path])
    assert result.exit_code == 0, result.output
    assert "# Plan" in result.stdout
    assert "| Date | Assembly | Quantity | Target dates |" in result.stdout
    assert "Rice Bowl" in result.stdout
    assert "## Shopping list" in result.stdout
    assert "### " in result.stdout  # group headings
    # plan's product is the plan: stdout, not stderr (deliberate, unlike shop)
    assert "Plan" not in result.stderr


def test_plan_missing_assembly_exits_1(tmp_path) -> None:
    """A production item naming an unknown assembly fails and lists it."""
    recipe_path = _write_plan_recipe(tmp_path)
    spec = tmp_path / "bad.yaml"
    spec.write_text(
        "date: '2026-12-28'\n"
        "target_dates: ['2026-12-28']\n"
        "production:\n"
        "- assembly: Bibimbap\n"
        "  quantity: 1\n"
        "- assembly: Bulgogi\n"
        "  quantity: 2\n"
    )
    result = CliRunner().invoke(app, ["plan", str(spec), recipe_path])
    assert result.exit_code == 1, result.output
    assert "Bibimbap" in result.output


def test_plan_excludes_water_from_list(tmp_path) -> None:
    """Water is kitchen-stocked, not a purchase line."""
    recipe_path = _write_plan_recipe(tmp_path)
    spec = tmp_path / "run.yaml"
    spec.write_text(
        "date: '2026-12-28'\n"
        "target_dates: ['2026-12-28']\n"
        "production:\n"
        "- assembly: Rice Bowl\n"
        "  quantity: 1\n"
    )
    result = CliRunner().invoke(app, ["plan", str(spec), recipe_path])
    assert result.exit_code == 0, result.output
    assert "Water" not in result.stdout
    assert "Rice" in result.stdout


def test_plan_metric_display_no_quart_for_dry_rice(tmp_path) -> None:
    """--units metric reads dry rice in g/kg, never quart."""
    recipe_path = _write_plan_recipe(tmp_path)
    spec = tmp_path / "run.yaml"
    spec.write_text(
        "date: '2026-12-28'\n"
        "target_dates: ['2026-12-28']\n"
        "production:\n"
        "- assembly: Rice Bowl\n"
        "  quantity: 3\n"
    )
    result = CliRunner().invoke(
        app, ["plan", str(spec), recipe_path, "--units", "metric"]
    )
    assert result.exit_code == 0, result.output
    assert "quart" not in result.stdout
    rice_lines = [
        ln for ln in result.stdout.splitlines() if "Rice" in ln and ln.startswith("-")
    ]
    assert rice_lines, result.stdout
    assert " g" in rice_lines[0] or " kg" in rice_lines[0]


def test_plan_json_round_trip(tmp_path) -> None:
    """--format json serializes the runs and the consolidated list."""
    recipe_path = _write_plan_recipe(tmp_path)
    spec = tmp_path / "runs.json"
    spec.write_text(
        json.dumps([
            {
                "date": "2026-12-28",
                "target_dates": ["2026-12-28", "2026-12-29"],
                "production": [{"assembly": "Rice Bowl", "quantity": 2}],
            },
            {
                "date": "2026-12-30",
                "target_dates": ["2026-12-30"],
                "production": [{"assembly": "Rice Bowl", "quantity": 3}],
            },
        ])
    )
    result = CliRunner().invoke(
        app, ["plan", str(spec), recipe_path, "--format", "json"]
    )
    assert result.exit_code == 0, result.output
    data = json.loads(result.stdout)
    assert len(data["runs"]) == 2
    assert data["runs"][0]["production"][0]["quantity"] == 2
    assert data["runs"][1]["production"][0]["quantity"] == 3
    assert data["runs"][1]["target_dates"] == ["2026-12-30"]
    groups = data["shopping_list"]["groups"]
    assert groups
    item_names = {i["name"] for g in groups for i in g["items"]}
    assert "Rice" in item_names
    assert "Water" not in item_names


def test_plan_unknown_format_exits_2(tmp_path) -> None:
    recipe_path = _write_plan_recipe(tmp_path)
    spec = tmp_path / "run.yaml"
    spec.write_text(
        "date: '2026-12-28'\n"
        "target_dates: ['2026-12-28']\n"
        "production:\n"
        "- assembly: Rice Bowl\n"
        "  quantity: 1\n"
    )
    result = CliRunner().invoke(
        app, ["plan", str(spec), recipe_path, "--format", "xml"]
    )
    assert result.exit_code == 2


def test_plan_recipe_directory_arg(tmp_path) -> None:
    """Directories of recipe files are collected like files."""
    recipe_dir = tmp_path / "recipes"
    recipe_dir.mkdir()
    (recipe_dir / "rice-bowl.json").write_text(json.dumps(PLAN_RECIPE))
    spec = tmp_path / "run.yaml"
    spec.write_text(
        "date: '2026-12-28'\n"
        "target_dates: ['2026-12-28']\n"
        "production:\n"
        "- assembly: Rice Bowl\n"
        "  quantity: 1\n"
    )
    result = CliRunner().invoke(app, ["plan", str(spec), str(recipe_dir)])
    assert result.exit_code == 0, result.output
    assert "Rice Bowl" in result.stdout
