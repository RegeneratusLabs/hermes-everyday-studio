"""WCAG contrast, shared by the store's save gate and the page's live badges.

Only the normal-text threshold is defined: the studio designs pages and slides,
where body copy is the text that matters. Large-text AA (3:1) is a looser rule
and deliberately not offered.
"""

from __future__ import annotations

from typing import Optional

AA_NORMAL = 4.5

_HEX = r"^#([0-9a-fA-F]{6})$"


def hex_channels(hex_value: object) -> Optional[tuple[int, int, int]]:
    """The three sRGB channels of a ``#rrggbb`` string, or None."""
    import re

    if not isinstance(hex_value, str):
        return None
    match = re.match(_HEX, hex_value.strip())
    if not match:
        return None
    digits = match.group(1)
    return (
        int(digits[0:2], 16),
        int(digits[2:4], 16),
        int(digits[4:6], 16),
    )


def _linear(value: int) -> float:
    channel = value / 255
    return channel / 12.92 if channel <= 0.03928 else ((channel + 0.055) / 1.055) ** 2.4


def luminance(hex_value: object) -> Optional[float]:
    """WCAG relative luminance of a colour, 0..1, or None."""
    channels = hex_channels(hex_value)
    if not channels:
        return None
    r, g, b = (_linear(channel) for channel in channels)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast_ratio(first: object, second: object) -> Optional[float]:
    """The contrast ratio of two colours, lighter over darker, or None."""
    a = luminance(first)
    b = luminance(second)
    if a is None or b is None:
        return None
    return (max(a, b) + 0.05) / (min(a, b) + 0.05)
