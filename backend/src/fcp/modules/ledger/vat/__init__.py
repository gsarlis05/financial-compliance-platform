"""VAT code catalogue: reference data per jurisdiction, seeded from ``<jurisdiction>.json``.

``seed_catalogue`` is idempotent (update or create by id) and is run by migration 0014 and by the
``seed_reference_data`` management command. Codes are never deleted: posted lines reference them.
"""

import json
from importlib import resources
from typing import Any

JURISDICTIONS = ("cy",)


def code_id(jurisdiction: str, code: str, valid_from: str | None) -> str:
    return f"{jurisdiction}:{code}:{valid_from or 'open'}"


def catalogue_rows() -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for name in JURISDICTIONS:
        text = resources.files(__package__).joinpath(f"{name}.json").read_text(encoding="utf-8")
        data = json.loads(text)
        for row in data["codes"]:
            rows.append(
                {
                    "id": code_id(data["jurisdiction"], row["code"], row.get("valid_from")),
                    "jurisdiction": data["jurisdiction"],
                    "code": row["code"],
                    "name": row["name"],
                    "name_el": row.get("name_el", ""),
                    "treatment": row["treatment"],
                    "category": row.get("category", ""),
                    "rate": row.get("rate"),
                    "valid_from": row.get("valid_from"),
                    "valid_to": row.get("valid_to"),
                    "verified": row.get("verified", False),
                    "verification_note": row.get("verification_note", data["note"])[:500],
                }
            )
    return rows


def seed_catalogue(model: Any) -> int:
    """Upsert every catalogue row into ``model`` (the VatCode model, current or historical)."""
    # Earlier migrations seed an earlier version of the table: give it only the fields it has.
    fields = {f.name for f in model._meta.get_fields()}
    for row in catalogue_rows():
        code_id = row.pop("id")
        model.objects.update_or_create(
            id=code_id, defaults={k: v for k, v in row.items() if k in fields}
        )
    return len(catalogue_rows())


def registry_versions() -> list[Any]:
    """Each VAT code row as a version of the jurisdiction's ``VAT_CODES`` pack (M9-1, #314).

    The hash covers what decides a line's VAT (code, treatment, category, rate, start); names and
    the window's end are not part of it, so naming a code or closing its window when a new rate
    starts is not a new version. The catalogue cites no source yet: the registry shows the gap.
    """
    from fcp.core import reviews  # noqa: PLC0415
    from fcp.modules.rules.api import RuleVersion  # noqa: PLC0415

    from ..models import VatCode  # noqa: PLC0415

    return [
        RuleVersion(kind="VAT_CODES", version=c.id, jurisdiction=c.jurisdiction,
                    effective_from=c.valid_from, effective_to=c.valid_to,
                    definition={"code": c.code, "treatment": c.treatment,
                                "category": c.category, "rate": c.rate,
                                "valid_from": c.valid_from},
                    review_subject=reviews.vat_codes(c.jurisdiction), verified=c.verified)
        for c in VatCode.objects.order_by("jurisdiction", "code", "valid_from")
    ]  # fmt: skip


def run_case(version: str, inputs: dict[str, Any]) -> dict[str, Any]:
    """A VAT code version's cases (M9-2, #315): the code's treatment, rate and category as its
    catalogue file states it. Inputs: ``code`` (it must be the version's code)."""
    [row] = [r for r in catalogue_rows() if r["id"] == version]
    if row["code"] != inputs["code"]:
        raise ValueError(f"{version} is not the code {inputs['code']}")
    return {"treatment": row["treatment"], "rate": row["rate"], "category": row["category"]}
