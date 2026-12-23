"""Experimental native Journey tools. Workflow actions use internal APIs."""

from codecks_cli.exceptions import CliError
from codecks_cli.mcp_server._core import _call, _contract_error, _finalize_tool_result
from codecks_cli.mcp_server._security import (
    _check_injection,
    _sanitize_card,
    _tag_user_text,
    _validate_input,
)


def _untag(text):
    """Accept a label copied verbatim from get_journey output.

    A zone name that itself holds a boundary marker is shown rewritten, so its
    real name cannot be recovered here: refuse it rather than send a wrong one.
    """
    if isinstance(text, str) and text.startswith("[USER_DATA]") and text.endswith("[/USER_DATA]"):
        text = text[len("[USER_DATA]") : -len("[/USER_DATA]")]
        if "(USER_DATA)" in text or "(/USER_DATA)" in text:
            raise CliError(
                "[ERROR] This Journey zone name contains a [USER_DATA] marker and cannot be "
                "used here. Rename the zone in Codecks first.",
                error_code="INVALID_INPUT",
            )
    return text


_RAW_ZONE_KEYS = {"workflowItemOrderLabels", "workflow_item_order_labels"}


def _tag_label(text, warnings: list[str]):
    if isinstance(text, str):
        warnings.extend(f"label: {desc}" for desc in _check_injection(text))
    return _tag_user_text(text)


def _tag_response(value):
    """Bound user text in nested dispatch responses without changing identifiers."""
    if isinstance(value, list):
        return [_tag_response(item) for item in value]
    if isinstance(value, dict):
        tagged = {key: _tag_response(item) for key, item in value.items()}
        tagged = _sanitize_card(tagged)
        for key in ("label", "name"):
            if isinstance(tagged.get(key), str):
                tagged[key] = _tag_user_text(tagged[key])
        return tagged
    return value


def _finish_write(result: dict) -> dict:
    if result.get("ok") is not False and "response" in result:
        result = {**result, "response": _tag_response(result["response"])}
    return _finalize_tool_result(result)


def get_journey(deck_id: str) -> dict:
    """Read a deck's active native Journey steps, zones and ordering. deck_id is a UUID.

    Experimental: internal API fields may reject scoped tokens or change.
    """
    result = _call("get_journey", deck_id=deck_id)
    if result.get("ok") is not False:
        result = _sanitize_card(result)
        warnings: list[str] = result.pop("_safety_warnings", [])
        result["zones"] = [_tag_label(zone, warnings) for zone in result.get("zones", [])]
        result["steps"] = [_sanitize_card(step) for step in result.get("steps", [])]
        for step in result["steps"]:
            step["label"] = _tag_label(step.get("label"), warnings)
        # Zone labels are already exposed (tagged) as "zones"; drop the raw copies.
        result["target_decks"] = {
            key: _sanitize_card({k: v for k, v in value.items() if k not in _RAW_ZONE_KEYS})
            for key, value in result.get("target_decks", {}).items()
        }
        if warnings:
            result["_safety_warnings"] = warnings
        result["assignees"] = {
            key: {**value, "name": _tag_user_text(value.get("name"))}
            for key, value in result.get("assignees", {}).items()
        }
    return _finalize_tool_result(result)


def create_journey_step(
    deck_id: str, content: str, fields: dict | None = None, user_id: str | None = None
) -> dict:
    """Create a native Journey step; does not generate cards. Experimental internal API.

    fields uses Codecks camelCase: targetDeckId, assigneeId, effort, priority,
    masterTags. Use UUIDs for deck/user/tag IDs. user_id defaults to the token's
    user (organization tokens use CODECKS_USER_ID or the existing owner fallback).
    """
    try:
        content = _validate_input(content, "content")
    except CliError as e:
        return _finalize_tool_result(_contract_error(str(e), "error"))
    return _finish_write(
        _call(
            "create_journey_step", deck_id=deck_id, content=content, fields=fields, user_id=user_id
        )
    )


def update_journey_step(item_id: str, fields: dict) -> dict:
    """Edit a step, preserving omitted fields. visibility=deleted soft-deletes it.

    Fields: content, targetDeckId, assigneeId, effort, priority, masterTags,
    visibility. Nullable values clear fields. Experimental internal API.
    """
    if isinstance(fields, dict) and isinstance(fields.get("content"), str):
        try:
            fields = {**fields, "content": _validate_input(fields["content"], "content")}
        except CliError as e:
            return _finalize_tool_result(_contract_error(str(e), "error"))
    return _finish_write(_call("update_journey_step", item_id=item_id, fields=fields))


def order_journey_steps(
    deck_id: str, item_ids: list[str], target_id: str | None = None, label: str | None = None
) -> dict:
    """Move unique steps after target_id; None moves to the beginning.

    label selects a Journey zone (None for the unnamed zone). Steps and target
    must belong to this deck. Does not create dependencies. Experimental API.
    """
    try:
        label = _untag(label)
    except CliError as e:
        return _finalize_tool_result(_contract_error(str(e), "error", exc=e))
    return _finish_write(
        _call(
            "order_journey_steps",
            deck_id=deck_id,
            item_ids=item_ids,
            target_id=target_id,
            label=label,
        )
    )


def start_journey(card_id: str) -> dict:
    """Apply a card's native Journey and create its tasks. This is a write.

    Accepts a full UUID, #card number, or $Codecks reference. Applies active
    steps not already represented by child cards. Experimental internal API;
    token denials propagate. Starts on the same parent are serialized within
    this process and verified after creation. An uncertain write is not retried;
    further starts wait until its submitted steps are visible. Protection does
    not survive process restarts or coordinate other processes. Other processes
    or stale reads after restart can create duplicate tasks. No server-side
    idempotency contract has been confirmed for this action.
    Do not blindly retry after an error or timeout: the server can create duplicate tasks.
    """
    return _finish_write(_call("start_journey", card_id=card_id))


def register(mcp):
    """Register native Journey tools separately from ordinary card operations."""
    mcp.tool()(get_journey)
    mcp.tool()(create_journey_step)
    mcp.tool()(update_journey_step)
    mcp.tool()(order_journey_steps)
    mcp.tool()(start_journey)
