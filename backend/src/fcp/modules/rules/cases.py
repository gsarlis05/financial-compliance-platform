"""Test cases attached to rule versions (M9-2, #315; brief 28, AC-R3).

A case names a pack and a version, gives inputs and the outputs expected, and says where it comes
from: ``OFFICIAL_EXAMPLE`` (a worked example in an official document, with its locator),
``CURATOR`` (checked by hand by whoever entered the rules) or ``REGRESSION`` (a figure the
platform produced and a person checked). Case files live next to the rule data they test and
follow ``data/case.schema.json``.

The module that owns the data registers the directory of its case files; the module that computes
with the rules registers a runner. Runners use the rule data as its files state it, without the
database, so the cases run in CI and in the gate that proves a changed rule value fails them:

    DJANGO_SETTINGS_MODULE=fcp.settings.test python manage.py run_rule_cases

A case marked ``known_disagreement`` (an official example the current rules do not reproduce,
M9-3) is reported, never hidden: it must still fail, and the reason is shown.
"""

from collections.abc import Callable
from dataclasses import dataclass, field
from importlib.resources.abc import Traversable
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

Tag = Literal["OFFICIAL_EXAMPLE", "CURATOR", "REGRESSION"]
Outcome = Literal["PASSED", "FAILED", "KNOWN_DISAGREEMENT", "ERROR"]
SCHEMA = Path(__file__).parent / "data" / "case.schema.json"
_DIRS: dict[str, list[Traversable]] = {}
_RUNNERS: dict[str, Callable[[str, dict[str, Any]], dict[str, Any]]] = {}


class CaseSource(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str = Field(min_length=1)
    url: str = ""
    locator: str = Field(default="", description="Article, section, page or paragraph")


class Case(BaseModel):
    """One case. ``expected`` lists only the outputs it checks; amounts are strings."""

    model_config = ConfigDict(extra="forbid")
    id: str = Field(pattern=r"^[A-Z0-9][A-Z0-9.:_-]{2,79}$")
    pack: str = Field(pattern=r"^[A-Z]{2}\.[A-Z_]+$")
    version: str = Field(min_length=1)
    tag: Tag
    title: str = Field(min_length=1)
    source: CaseSource
    inputs: dict[str, Any]
    expected: dict[str, Any] = Field(min_length=1)
    known_disagreement: str = Field(
        default="", description="Why the current rules do not reproduce it (shown to the owner)"
    )

    @model_validator(mode="after")
    def _official_has_locator(self) -> "Case":
        if self.tag == "OFFICIAL_EXAMPLE" and not self.source.locator:
            raise ValueError("an official example names its page or paragraph")
        if self.known_disagreement and self.tag != "OFFICIAL_EXAMPLE":
            raise ValueError("only an official example can be a known disagreement")
        return self

    @property
    def kind(self) -> str:
        return self.pack.split(".", 1)[1]


class CaseFile(BaseModel):
    model_config = ConfigDict(extra="forbid")
    note: str = ""
    cases: list[Case]


@dataclass(frozen=True)
class Result:
    case: Case
    outcome: Outcome
    differences: dict[str, dict[str, Any]] = field(default_factory=dict)  # key: expected, got
    error: str = ""


def register_cases(kind: str, directory: Traversable) -> None:
    """``directory``: the case files (``*.json``) of the pack's kind, next to its rule data."""
    _DIRS.setdefault(kind, [])
    if directory not in _DIRS[kind]:
        _DIRS[kind].append(directory)


def register_case_runner(kind: str, run: Callable[[str, dict[str, Any]], dict[str, Any]]) -> None:
    """``run(version, inputs)`` computes with that version and returns JSON values."""
    _RUNNERS[kind] = run


def load() -> list[Case]:
    found: list[Case] = []
    for kind in sorted(_DIRS):
        for directory in _DIRS[kind]:
            for item in sorted(directory.iterdir(), key=lambda p: p.name):
                if not item.name.endswith(".json"):
                    continue
                parsed = CaseFile.model_validate_json(item.read_text("utf-8"))
                for case in parsed.cases:
                    if case.kind != kind:
                        raise ValueError(f"{item.name}: case {case.id} is not a {kind} case")
                found.extend(parsed.cases)
    ids = [c.id for c in found]
    if len(ids) != len(set(ids)):
        raise ValueError(f"duplicate case ids: {sorted({i for i in ids if ids.count(i) > 1})}")
    return found


def run(case: Case) -> Result:
    runner = _RUNNERS.get(case.kind)
    if runner is None:
        return Result(case, "ERROR", error=f"no runner for {case.kind}")
    try:
        got = runner(case.version, case.inputs)
    except Exception as exc:  # noqa: BLE001 (a case that cannot run is reported, not raised)
        return Result(case, "ERROR", error=f"{type(exc).__name__}: {exc}")
    differences = {key: {"expected": want, "got": got.get(key)}
                   for key, want in case.expected.items() if got.get(key) != want}  # fmt: skip
    if case.known_disagreement:
        # Still disagreeing: as recorded. Agreeing now: the record is stale, which is a failure.
        if differences:
            return Result(case, "KNOWN_DISAGREEMENT", differences)
        return Result(case, "FAILED", error="marked a known disagreement, but now agrees")
    return Result(case, "FAILED" if differences else "PASSED", differences)


def run_all(pack_prefix: str = "") -> list[Result]:
    return [run(c) for c in load() if c.pack.startswith(pack_prefix)]


def schema() -> dict[str, Any]:
    return CaseFile.model_json_schema()
