"""Keep the README's reduced-motion diagrams in sync with their animated originals."""

from pathlib import Path
from xml.etree import ElementTree as ET

import pytest

DIAGRAMS = Path(__file__).resolve().parents[1] / "docs/assets/diagrams"
SVG = "{http://www.w3.org/2000/svg}"


@pytest.mark.parametrize("name", ["midday", "evening", "pipeline"])
def test_still_diagram_matches_original(name: str) -> None:
    original = ET.parse(DIAGRAMS / f"{name}.svg").getroot()
    still = ET.parse(DIAGRAMS / f"{name}-still.svg").getroot()

    # Only the moving highlights and their stylesheet may differ.
    motion = original.find(f"{SVG}style[@id='motion']")
    assert motion is not None
    original.remove(motion)
    overlay = f"{SVG}path[@class='pulse']"
    parents = original.findall(f".//{overlay}/..")
    assert parents
    for parent in parents:
        for path in parent.findall(overlay):
            parent.remove(path)

    # Normalize indentation after removing overlay elements.
    ET.indent(original)
    ET.indent(still)
    assert ET.tostring(still, encoding="unicode") == ET.tostring(
        original, encoding="unicode"
    )
