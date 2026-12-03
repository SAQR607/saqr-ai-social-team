"""Token budgeting: keep every request under the confirmed provider limit.

Groq free tier hard-rejects requests over 8000 tokens (HTTP 413, verified in
production: "TPM: Limit 8000, Requested 9655"). Characters are not tokens:
Arabic-heavy prompts tokenize at roughly 2 chars/token, so estimates use
ceil(len/2) - deliberately conservative. Actual usage reported by the provider
is recorded separately (router `llm.usage` event + the usage table).
"""

from __future__ import annotations

import json
import math
from typing import Any

GROQ_TPM_LIMIT = 8000  # verified from the 413 response body (openai/gpt-oss-120b)
SAFETY_MARGIN = 0.20  # stay below the hard limit under every condition
COMPLETION_RESERVE = 1600  # output tokens share the same TPM window
# hard prompt ceiling: 8000 * 0.8 - 1600 = 4800 estimated tokens
PROMPT_TOKEN_BUDGET = int(GROQ_TPM_LIMIT * (1 - SAFETY_MARGIN)) - COMPLETION_RESERVE


def estimate_tokens(text: str) -> int:
    """Conservative estimate (~2 chars/token for Arabic, ~4 for English)."""
    return math.ceil(len(text) / 2)


def request_tokens(system: str, user: str) -> int:
    return estimate_tokens(system) + estimate_tokens(user)


def compact_schema(schema: type[Any]) -> str:
    """Field names, types and nested structure only.

    Descriptions/titles are dropped on purpose: Cloudflare glm-4.7-flash was
    echoing the full schema (Arabic descriptions included) back as its answer,
    and the descriptions alone cost hundreds of tokens per request.
    """
    js = schema.model_json_schema()
    return json.dumps(
        _strip(js), ensure_ascii=False, separators=(",", ":")
    )


def example_payload(schema: type[Any]) -> str:
    """A filled example object of the schema - the format providers answer.

    Cloudflare echoes a bare JSON-schema dump ("type":"object","properties":…)
    back as its answer (3/3 attempts, production + smoke), but answered the
    same model an example object with placeholder values ("score": 0) in
    llm-smoke run 47159563877. So the prompt carries the example, not the schema.
    """
    js = schema.model_json_schema()
    return json.dumps(_example(js, js), ensure_ascii=False, separators=(",", ":"))


def _example(node: dict[str, Any], root: dict[str, Any]) -> Any:
    if "$ref" in node:  # nested model -> resolve from $defs
        name = node["$ref"].rsplit("/", 1)[-1]
        return _example(root.get("$defs", {}).get(name, {}), root)
    if "anyOf" in node:  # Optional[X] / Union - describe the non-null branch
        options = [o for o in node["anyOf"] if o.get("type") != "null"] or node["anyOf"]
        return _example(options[0], root)
    kind = node.get("type")
    if kind == "object":
        return {k: _example(v, root) for k, v in (node.get("properties") or {}).items()}
    if kind == "array":
        return [_example(node["items"], root)] if node.get("items") else []
    if kind in {"integer", "number"}:
        return 0
    if kind == "boolean":
        return False
    return "..."


def _strip(node: Any) -> Any:
    if isinstance(node, dict):
        return {
            k: _strip(v)
            for k, v in node.items()
            if k not in {"description", "title", "$schema"}
        }
    if isinstance(node, list):
        return [_strip(x) for x in node]
    return node
