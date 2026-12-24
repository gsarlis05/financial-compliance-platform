"""Fixtures of the Invoicing & Payroll app: the shared sign-in helpers and a company set up."""

from collections.abc import Callable
from typing import Any

import pytest
from tests.conftest import api_client, make_user

__all__ = ["api_client", "make_user"]

IBAN = "CY17002001280000001200527600"


@pytest.fixture
def company(make_user: Callable[..., Any], api_client: Callable[..., Any]) -> dict[str, Any]:
    client = api_client(make_user("owner@example.test"))
    made = client.post_json("/api/companies", {
        "name": "Demo Bakery Ltd", "registration_no": "HE 000000", "vat_no": "CY00000000X",
        "address": "1 Demo Street, Nicosia", "bank_name": "Demo Bank", "iban": IBAN,
    })  # fmt: skip
    assert made.status_code == 201, made.content
    base = f"/api/w/{made.json()['slug']}/entities/{made.json()['entity_id']}"
    return {"client": client, "slug": made.json()["slug"], "base": base,
            "entity_id": made.json()["entity_id"],
            "bank": client.get(f"{base}/bank-accounts").json()[0],
            "accounts": {a["code"]: a for a in client.get(f"{base}/accounts").json()}}  # fmt: skip
