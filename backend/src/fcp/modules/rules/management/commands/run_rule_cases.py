"""Run every rule case against the version it names (M9-2, #315); exit 1 if any fails.

Needs no database: the runners use the rule data as its files state it. ``--schema`` rewrites
``rules/data/case.schema.json`` from the case model.
"""

import json
from typing import Any

from django.core.management.base import BaseCommand, CommandError, CommandParser

from fcp.modules.rules.cases import SCHEMA, run_all, schema


class Command(BaseCommand):
    help = "Run every rule test case against its rule version."

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument("--schema", action="store_true", help="Rewrite the case schema")

    def handle(self, *args: Any, **options: Any) -> None:
        if options["schema"]:
            SCHEMA.write_text(json.dumps(schema(), indent=2, ensure_ascii=False) + "\n", "utf-8")
            self.stdout.write(f"Wrote {SCHEMA}")
            return
        results = run_all()
        bad = [r for r in results if r.outcome in ("FAILED", "ERROR")]
        for r in results:
            detail = r.error or "; ".join(f"{k}: expected {v['expected']!r}, got {v['got']!r}"
                                          for k, v in r.differences.items())  # fmt: skip
            suffix = f": {detail}" if r.outcome != "PASSED" else ""
            self.stdout.write(f"{r.outcome:<18} {r.case.id} ({r.case.pack} {r.case.version})"
                              f"{suffix}")  # fmt: skip
        if not results:
            raise CommandError("No rule cases found.")
        if bad:
            raise CommandError(f"{len(bad)} of {len(results)} rule cases failing.")
        self.stdout.write(f"{len(results)} rule cases, all as expected.")
