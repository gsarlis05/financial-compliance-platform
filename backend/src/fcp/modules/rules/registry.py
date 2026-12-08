"""One registry of every rule version and the sources it cites (M9-1, #314; brief 28).

The modules that own rules (``ledger``: VAT codes; ``tax``: VAT box rules; ``taxrules``: corporate
tax and payroll) register a provider in their ``AppConfig.ready()``; this module imports none of
them. ``sync`` (run by ``seed_reference_data`` after every other seeder) records each version with
the SHA-256 of its definition, and each source once in the library.

A version's hash never changes: if a definition changes under an id already registered, ``sync``
fails, because computations that pinned that id would no longer be reproducible (spec 06 §1). A
change is a new version. Nothing is filled in: a source with no retrieval date, a citation with no
locator, a version with no source are shown as gaps (spec 06 §5, AC-R2).
"""

import hashlib
import json
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from functools import cache
from importlib import resources
from typing import Any

from django.db import transaction

KINDS: dict[str, tuple[str, str]] = {}  # kind -> (English title, Greek title)
_PROVIDERS: dict[str, Callable[[], Iterable["Version"]]] = {}


@dataclass(frozen=True)
class Citation:
    title: str
    publisher: str = ""
    url: str = ""
    locator: str = ""  # article, section, page or paragraph; blank: a gap
    note: str = ""


@dataclass(frozen=True)
class Version:
    """A version of a pack as its owning module states it."""

    kind: str  # e.g. "VAT_CODES"
    version: str  # the owning module's id
    jurisdiction: str
    effective_from: date | None
    effective_to: date | None
    definition: dict[str, Any]  # JSON values only, amounts and rates as strings
    review_subject: str
    citations: tuple[Citation, ...] = ()
    verified: bool = False

    @property
    def pack(self) -> str:
        return f"{self.jurisdiction}.{self.kind}"


class RuleVersionChangedError(RuntimeError):
    """A registered version's definition changed in place."""


def register(kind: str, title: str, title_el: str,
             provider: Callable[[], Iterable[Version]]) -> None:  # fmt: skip
    KINDS[kind] = (title, title_el)
    _PROVIDERS[kind] = provider


def _plain(value: Any) -> Any:
    if isinstance(value, float):  # fcp-lint: allow-float (refuses floats)
        raise TypeError("a rule definition holds no floats: give amounts and rates as strings")
    if isinstance(value, Decimal):
        return f"{value.normalize():f}"
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, dict):
        return {str(k): _plain(v) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [_plain(v) for v in value]
    return value


def canonical(definition: dict[str, Any]) -> str:
    return json.dumps(_plain(definition), sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False)  # fmt: skip


def content_hash(definition: dict[str, Any]) -> str:
    """SHA-256 of the definition's canonical JSON (sorted keys, no spaces, UTF-8)."""
    return hashlib.sha256(canonical(definition).encode()).hexdigest()


def source_id(c: Citation) -> str:
    """The same document is one source, however many versions cite it."""
    identity = c.url.strip() or f"{c.publisher.strip()}|{c.title.strip()}"
    return "SRC-" + hashlib.sha256(identity.encode()).hexdigest()[:12]


@cache
def _library() -> dict[str, dict[str, Any]]:
    """What the library knows beyond a citation: retrieval date, language, a stored copy's
    hash. Entered only when a person retrieved the document; never guessed."""
    text = resources.files(__package__).joinpath("data", "sources.json").read_text("utf-8")
    return {s["id"]: s for s in json.loads(text)["sources"]}


@dataclass
class _Sync:
    sources: dict[str, dict[str, Any]] = field(default_factory=dict)
    versions: list[tuple[Version, str, list[dict[str, str]]]] = field(default_factory=list)


def collect() -> _Sync:
    found = _Sync()
    for kind in sorted(_PROVIDERS):
        for v in _PROVIDERS[kind]():
            cites = []
            for c in v.citations:
                sid = source_id(c)
                known = _library().get(sid, {})
                found.sources.setdefault(sid, {
                    "publisher": c.publisher, "title": c.title, "url": c.url,
                    "language": known.get("language", ""),
                    "retrieved_on": (date.fromisoformat(known["retrieved_on"])
                                     if known.get("retrieved_on") else None),
                    "document_sha256": known.get("document_sha256", ""),
                    "note": known.get("note", ""),
                })  # fmt: skip
                cites.append({"source": sid, "locator": c.locator, "note": c.note})
            found.versions.append((v, content_hash(v.definition), cites))
    return found


def sync() -> int:
    """Record every registered version and its sources; idempotent. Returns the version count."""
    from .models import RuleSource, RuleVersion  # noqa: PLC0415 (apps load first)

    found = collect()
    with transaction.atomic():
        for sid, values in found.sources.items():
            RuleSource.objects.update_or_create(id=sid, defaults=values)
        for v, digest, cites in found.versions:
            key = f"{v.pack}/{v.version}"
            old = RuleVersion.objects.filter(id=key).values_list("content_hash", flat=True).first()
            if old is not None and old != digest:
                raise RuleVersionChangedError(
                    f"{key}: its definition changed after it was registered (hash {old[:12]} "
                    f"became {digest[:12]}). Register the change as a new version."
                )
            RuleVersion.objects.update_or_create(id=key, defaults={
                "pack": v.pack, "version": v.version, "jurisdiction": v.jurisdiction,
                "effective_from": v.effective_from, "effective_to": v.effective_to,
                "content_hash": digest, "definition": _plain(v.definition), "citations": cites,
                "review_subject": v.review_subject, "verified": v.verified,
            })  # fmt: skip
    return len(found.versions)


def matches(pack: str, version: str, definition: dict[str, Any]) -> bool:
    """Whether ``definition`` (e.g. as a computation pinned it) is the registered version."""
    from .models import RuleVersion  # noqa: PLC0415

    stored = RuleVersion.objects.filter(pack=pack, version=version).first()
    return stored is not None and stored.content_hash == content_hash(definition)
