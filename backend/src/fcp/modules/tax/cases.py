"""The VAT box rules' cases (M9-2, #315): where a line of a VAT category goes, under a version."""

from typing import Any

from .boxes import mapping


def run(version: str, inputs: dict[str, Any]) -> dict[str, Any]:
    """Inputs: ``category`` (a VAT code's category) and ``line`` (OUTPUT_VAT, INPUT_VAT,
    NET_SALE or NET_PURCHASE)."""
    found = mapping(inputs["category"], inputs["line"], version)
    return {"status": found.status, "boxes": list(found.boxes)}
