"""Template filter writing numbers the same way on every page."""

import re

from django import template

register = template.Library()

NUMBER = re.compile(r"(-?)(\d+)(\.\d+)?")


@register.filter
def thousands(value):
    """
    342180 -> "342 180": thousands separated by a non-breaking space (never
    cut at the end of a line), decimal point kept (45.5). Same writing as
    formatNumber() in common.js. Anything that is not a number is returned
    unchanged, so that |default:"—" still applies to empty values.
    """
    if value is None or isinstance(value, bool):
        return value
    match = NUMBER.fullmatch(str(value))
    if not match:
        return value
    sign, integer, decimals = match.groups()
    integer = re.sub(r"\B(?=(\d{3})+$)", " ", integer)
    return sign + integer + (decimals or "")
