from __future__ import annotations

import copy
from typing import Any

from google.genai import types

from backend.app.core.constants import CANONICAL_ALLERGENS

ALLOWED_MCP_TOOLS: frozenset[str] = frozenset(
    {
        "search_restaurants",
        "plan_group_order",
        "get_menu",
        "add_to_cart",
        "view_cart",
        "update_cart_item",
        "remove_from_cart",
        "swap_cart_item",
        "clear_cart",
        "preview_order",
        "place_order",
        "track_order",
        "cancel_order",
    }
)

# Model-callable tools intentionally EXCLUDE place_order so the LLM can never self-authorize ordering.
MODEL_CALLABLE_MCP_TOOLS: frozenset[str] = ALLOWED_MCP_TOOLS - {"place_order"}

# Canonical allergen enum exposed to Gemini function calling (backend still normalizes aliases).
CANONICAL_ALLERGEN_LIST: list[str] = list(CANONICAL_ALLERGENS)


def _normalize_schema_node(node: Any) -> dict[str, Any]:
    """Convert an MCP JSON Schema node into a Gemini-compatible JSON Schema dict.

    Preserves required parameters, data types, enumerations, numeric constraints,
    optional fields, items, and descriptions while resolving nullable anyOf unions.
    """
    if not isinstance(node, dict):
        return {"type": "object", "properties": {}}

    schema = copy.deepcopy(node)

    # Resolve Pydantic v2 Optional[T] represented as {"anyOf": [T, {"type": "null"}]}
    any_of = schema.get("anyOf")
    if isinstance(any_of, list):
        non_null = [branch for branch in any_of if isinstance(branch, dict) and branch.get("type") != "null"]
        has_null = any(isinstance(branch, dict) and branch.get("type") == "null" for branch in any_of)
        if len(non_null) == 1:
            merged = _normalize_schema_node(non_null[0])
            for key in ("description", "default", "title"):
                if key in schema and key not in merged:
                    merged[key] = schema[key]
            if has_null:
                merged["nullable"] = True
            return merged
        elif non_null:
            schema["anyOf"] = [_normalize_schema_node(b) for b in non_null]
            if has_null:
                schema["nullable"] = True

    if "properties" in schema and isinstance(schema["properties"], dict):
        schema["properties"] = {
            prop_name: _normalize_schema_node(prop_schema)
            for prop_name, prop_schema in schema["properties"].items()
            if prop_name != "user_id"  # Never expose user_id to the model.
        }
        if "required" in schema and isinstance(schema["required"], list):
            schema["required"] = [r for r in schema["required"] if r in schema["properties"]]

    if "items" in schema and isinstance(schema["items"], dict):
        schema["items"] = _normalize_schema_node(schema["items"])

    return schema


def mcp_schema_to_gemini_json_schema(tool_name: str, input_schema: dict[str, Any] | None) -> dict[str, Any]:
    """Convert an MCP tool's inputSchema into a sanitized Gemini parameters_json_schema."""
    base = _normalize_schema_node(input_schema or {"type": "object", "properties": {}})
    base.setdefault("type", "object")
    props = base.setdefault("properties", {})

    # Explicitly enforce canonical allergen identifiers on exclude_allergens.
    if tool_name == "search_restaurants" and "exclude_allergens" in props:
        alg_prop = props["exclude_allergens"]
        alg_prop["type"] = "array"
        alg_prop["items"] = {
            "type": "string",
            "enum": CANONICAL_ALLERGEN_LIST,
            "description": (
                "Canonical allergen key. Supported values: "
                + ", ".join(CANONICAL_ALLERGEN_LIST)
                + "."
            ),
        }
        if "description" in alg_prop:
            alg_prop["description"] = (
                alg_prop["description"]
                + " Canonical values: "
                + ", ".join(CANONICAL_ALLERGEN_LIST)
                + "."
            )

    return base


def convert_mcp_tools_to_gemini_declarations(
    mcp_tools: list[Any],
    *,
    allowlist: frozenset[str] = MODEL_CALLABLE_MCP_TOOLS,
) -> list[types.FunctionDeclaration]:
    """Build Gemini FunctionDeclarations exclusively from allowlisted MCP tool schemas."""
    declarations: list[types.FunctionDeclaration] = []
    for tool in mcp_tools:
        name = getattr(tool, "name", None)
        if not name or name not in allowlist:
            continue
        description = getattr(tool, "description", "") or ""
        input_schema = getattr(tool, "input_schema", None)
        if input_schema is None:
            input_schema = getattr(tool, "inputSchema", None)
        params_schema = mcp_schema_to_gemini_json_schema(name, input_schema)
        declarations.append(
            types.FunctionDeclaration(
                name=name,
                description=description,
                parameters_json_schema=params_schema,
            )
        )
    return declarations
