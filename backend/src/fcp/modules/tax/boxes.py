"""The VAT return's boxes and the rules that map each line to them (V1-2b, #213; brief 25).

The rules are versioned data (``data/cy_vat_boxes_v<n>.json``), each with its source; a released
version never changes, a correction is a new version. A line is one of four kinds:

- ``OUTPUT_VAT``: a line on an OUTPUT VAT account (credit positive);
- ``INPUT_VAT``: a line on an INPUT VAT account (debit positive, the deductible VAT);
- ``NET_SALE`` / ``NET_PURCHASE``: a taxable amount on another account carrying the VAT code
  (sales credit positive, purchases debit positive).

For a VAT code's category and a line kind, the rules give the boxes the amount adds to, or say
that the category is excluded (not a supply, a settlement), or that it is not supported (shown as
an exception, never guessed).
"""

import json
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Any, Literal

DATA = Path(__file__).parent / "data"
LineKind = Literal["OUTPUT_VAT", "INPUT_VAT", "NET_SALE", "NET_PURCHASE"]
VAT_BOXES = ("1", "2", "3", "4", "5")
ALL_BOXES = ("1", "2", "3", "4", "5", "6", "7", "8A", "8B", "9", "10", "11A", "11B")


@dataclass(frozen=True)
class Mapping:
    status: Literal["MAPPED", "EXCLUDED", "UNSUPPORTED"]
    boxes: tuple[str, ...]
    reason: str  # the rule's source when mapped; why otherwise


@cache
def ruleset(version: str = "CY-VAT-BOXES@1") -> dict[str, Any]:
    number = version.rsplit("@", 1)[1]
    data: dict[str, Any] = json.loads((DATA / f"cy_vat_boxes_v{number}.json").read_text())
    if data["id"] != version:
        raise ValueError(f"{version} not found")
    return data


RULE_KEYS = ("boxes", "rules", "excluded", "unsupported")


def definition(version: str = "CY-VAT-BOXES@1") -> dict[str, Any]:
    """What decides the boxes: hashed by the rule registry and pinned with each return."""
    data = ruleset(version)
    return {"jurisdiction": data["jurisdiction"], **{k: data[k] for k in RULE_KEYS}}


def registry_versions() -> list[Any]:
    """Each box rules file as a version of the ``VAT_BOXES`` pack (M9-1, #314)."""
    from datetime import date  # noqa: PLC0415

    from fcp.core import reviews  # noqa: PLC0415
    from fcp.modules.rules.api import RuleCitation, RuleVersion  # noqa: PLC0415

    found = []
    for path in sorted(DATA.glob("*_vat_boxes_v*.json")):
        data = json.loads(path.read_text())
        start = data.get("effective_from")
        found.append(RuleVersion(
            kind="VAT_BOXES", version=data["id"], jurisdiction=data["jurisdiction"],
            effective_from=date.fromisoformat(start) if start else None, effective_to=None,
            definition=definition(data["id"]), review_subject=reviews.vat_box_rules(
                data["jurisdiction"]),
            citations=tuple(RuleCitation(title=s["title"], publisher=s.get("publisher", ""),
                                         url=s.get("url", ""), locator=s.get("section", ""),
                                         note=s.get("note", ""))
                            for s in data["sources"]),
        ))  # fmt: skip
    return found


def key(category: str, kind: str) -> str:
    """How a box rule is named in a correction (brief 27, T-2): CATEGORY|LINE."""
    return f"{category}|{kind}"


def mapping(
    category: str,
    kind: LineKind,
    version: str = "CY-VAT-BOXES@1",
    fixes: dict[str, dict[str, Any]] | None = None,
) -> Mapping:
    """The boxes a line goes to; ``fixes``: the entity's box rule corrections in force for the
    return (brief 27, T-2), which replace the version's rule for their category and line."""
    fix = (fixes or {}).get(key(category, kind))
    if fix is not None:
        values = fix["values"]
        reason = (
            f"Corrected from {fix['effective_from']}: {fix['source']}"
            if values["status"] == "MAPPED"
            else f"Excluded by a correction from {fix['effective_from']}: {fix['source']}"
        )
        return Mapping(values["status"], tuple(values["boxes"]), reason)
    rules = ruleset(version)
    for rule in rules["rules"]:
        if (rule["category"], rule["line"]) == (category, kind):
            return Mapping("MAPPED", tuple(rule["boxes"]), rule["source"])
    for rule in rules["excluded"]:
        if rule["category"] == category:
            return Mapping("EXCLUDED", (), rule["reason"])
    for rule in rules["unsupported"]:
        if rule["category"] == category and rule.get("line", kind) == kind:
            return Mapping("UNSUPPORTED", (), rule["reason"])
    return Mapping("UNSUPPORTED", (), f"No rule maps a {kind.lower().replace('_', ' ')} line of "
                   f"category {category or 'none'}.")  # fmt: skip
