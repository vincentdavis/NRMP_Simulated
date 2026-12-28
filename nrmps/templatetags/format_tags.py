"""Formatting for the result pages: numbers, and dictionaries as pairs."""

from collections.abc import ItemsView, Mapping
from typing import Any

from django import template

register = template.Library()


@register.filter
def percent(value: Any, digits: int = 1) -> str:
    """Format a share (0 to 1) as a percentage with `digits` decimals, or "-" when there is none."""
    if value is None or value == "":
        return "-"
    try:
        return f"{float(value) * 100:.{int(digits)}f}%"
    except TypeError, ValueError:
        return "-"


@register.filter
def pairs(value: Mapping[str, Any] | None) -> ItemsView[str, Any] | tuple[()]:
    """Return a dictionary's (key, value) pairs, whatever its keys are.

    `{% for name, group in groups.items %}` looks up the key "items" before the method, so it breaks for a group (or
    a query parameter) of that name. Use this for dictionaries whose keys come from users.
    """
    return value.items() if value else ()
