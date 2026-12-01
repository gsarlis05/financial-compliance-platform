"""Command line: load the showcase company for a person who has signed in at least once.

    python -m fcp.devtools.showcase                      # the only person who has signed in
    python -m fcp.devtools.showcase --owner you@example.com

Creates a new workspace, "Olive Coast Roasters (showcase)", owned by that person: a fictional
Cypriot coffee roaster with its books from January 2025 to November 2026, VAT, bank, budget,
plan, scenarios and a management pack. Allowed in development and on the owner's own computer
(the local install), never in a deployed environment.
"""

import argparse
import os
import sys
import time


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m fcp.devtools.showcase", description=__doc__)
    parser.add_argument("--owner", metavar="EMAIL", help="who owns the workspace")
    parser.add_argument("--seed", type=int, default=7)
    args = parser.parse_args(argv)

    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "fcp.settings.dev")
    import django  # noqa: PLC0415 - Django must be configured first

    django.setup()
    from django.conf import settings  # noqa: PLC0415
    from django.db.models import F  # noqa: PLC0415

    from fcp.modules.identity.api import User  # noqa: PLC0415

    if not (settings.DEBUG or getattr(settings, "LOCAL_INSTALL", False)):
        sys.stderr.write("Refusing: the showcase loads only in development or the local install.\n")
        return 2
    people = User.objects.exclude(idp_subject__startswith="demo|")
    if args.owner:
        people = people.filter(email__iexact=args.owner)
    people = people.order_by(F("last_login").desc(nulls_last=True))
    found = list(people[:2])
    if not found:
        sys.stderr.write("Nobody to own the showcase: sign in to the app once, then run this "
                         "again.\n")  # fmt: skip
        return 1
    if len(found) > 1 and not args.owner:
        sys.stderr.write("More than one person has signed in: choose with --owner EMAIL.\n")
        return 1
    from .load import run  # noqa: PLC0415

    host = "localhost" if "localhost" in settings.ALLOWED_HOSTS else settings.ALLOWED_HOSTS[0]
    started = time.monotonic()
    result = run(found[0], seed=args.seed, host=host)
    minutes = (time.monotonic() - started) / 60
    sys.stdout.write(f"\nShowcase ready in {minutes:.0f} min: workspace '{result.slug}'. Choose "
                     "\"Olive Coast Roasters (showcase)\" at the top of the app.\n")  # fmt: skip
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
