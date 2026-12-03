"""Token budget and compact-schema contract (Groq free TPM = 8000, verified)."""

from __future__ import annotations

from saqr_team.agents.schemas import ContentBrief, PlanList
from saqr_team.llm.budget import (
    COMPLETION_RESERVE,
    GROQ_TPM_LIMIT,
    PROMPT_TOKEN_BUDGET,
    compact_schema,
    estimate_tokens,
    example_payload,
    request_tokens,
)


def test_estimate_tokens_is_conservative_for_arabic():
    arabic = "أنا أكتب محتوى بالعربية المصرية للعلامة" * 10
    assert estimate_tokens(arabic) >= len(arabic) / 3  # never underestimates badly
    assert request_tokens("abc", "def") == estimate_tokens("abc") + estimate_tokens("def")


def test_prompt_budget_keeps_a_safety_margin_under_the_confirmed_limit():
    total = PROMPT_TOKEN_BUDGET + COMPLETION_RESERVE
    assert total <= GROQ_TPM_LIMIT * 0.85  # >= 15% headroom below the hard 413 line
    assert PROMPT_TOKEN_BUDGET < GROQ_TPM_LIMIT


def test_compact_schema_drops_descriptions_but_keeps_nested_fields():
    compact = compact_schema(PlanList)
    assert "description" not in compact and "title" not in compact
    assert "properties" in compact          # structure preserved
    assert "topic" in compact and "priority" in compact  # nested item fields kept
    assert "\n" not in compact and "  " not in compact    # no pretty-printing waste

    brief = compact_schema(ContentBrief)
    assert "hook" in brief and "visual_spec" in brief
    assert len(brief) < len(
        __import__("json").dumps(ContentBrief.model_json_schema(), ensure_ascii=False, indent=1)
    )


def test_example_payload_is_an_answerable_object_not_a_schema_dump():
    """Cloudflare echoes anything shaped like "type":"object","properties":… -
    the prompt must carry an example instance instead (llm-smoke evidence)."""
    import json

    example = example_payload(ContentBrief)
    obj = json.loads(example)
    assert set(obj) == {"topic", "objective", "audience", "hook", "body",
                        "visual_spec", "cta", "references"}
    # placeholders shaped like the field types (strings, list of strings)
    assert isinstance(obj["topic"], str) and isinstance(obj["references"], list)
    assert "properties" not in example and "$defs" not in example  # not a schema

    nested = json.loads(example_payload(PlanList))
    assert isinstance(nested["items"], list) and nested["items"]  # one example item
    assert "topic" in nested["items"][0] and "priority" in nested["items"][0]
