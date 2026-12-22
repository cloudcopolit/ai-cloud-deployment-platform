"""Version constraints of the package managers the generator reads."""

from __future__ import annotations

import pytest
from cloudpilot_ai.deployment.dockerfile.catalog import load_catalog
from cloudpilot_ai.deployment.dockerfile.versions import UnreadableRange, satisfies


@pytest.mark.parametrize(
    ("version", "constraint", "expected"),
    [
        ("26.1.0", ">=20", True),
        ("26.1.0", "^24", False),
        ("24.9.1", "^24.2.0", True),
        ("24.9.1", "~24.2", False),
        ("22.5.0", "22.x || 24.x", True),
        ("26.0.0", "22.x || 24.x", False),
        ("22.5.0", ">=18 <23", True),
        ("22.5.0", ">=18, <22", False),
        ("22.5.0", "18 - 22", True),
        ("3.13.1", "~=3.12", True),
        ("4.0.0", "~=3.12", False),
        ("3.13.1", "==3.13.*", True),
        ("3.13.1", ">=3.12,!=3.13.1", False),
        ("3.4.2", "~> 3.3", True),
        ("4.0.0", "~> 3.3", False),
        ("3.4.2", ">= 3.3, < 4.1", True),
        ("26.1.0", "*", True),
        ("26.1.0", "v26", True),
        ("26.1.0", "node", True),
    ],
)
def test_satisfies(version: str, constraint: str, expected: bool) -> None:
    assert satisfies(version, constraint) is expected


@pytest.mark.parametrize("text", ["lts/iron", "$(id)"])
def test_names_are_not_ranges(text: str) -> None:
    with pytest.raises(UnreadableRange):
        satisfies("26.0.0", text)


def test_catalog_choice() -> None:
    catalog = load_catalog()
    default = catalog.default("node")
    assert catalog.choose("node", None).reason == "default"  # type: ignore[union-attr]
    assert catalog.choose("node", ">=18").cycle == default  # type: ignore[union-attr]
    oldest = catalog.cycles("node")[-1]
    assert catalog.choose("node", f"{oldest}.0.0").cycle == oldest  # type: ignore[union-attr]
    assert catalog.choose("node", "12") is None
    assert catalog.nearest("node", "12") == oldest
    assert catalog.nearest("node", "lts/iron") == default
