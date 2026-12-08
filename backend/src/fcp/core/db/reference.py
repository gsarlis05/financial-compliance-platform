"""Registry of reference-data seeders (VAT catalogue, financial taxonomy, ...).

Modules register an idempotent seeder in their ``AppConfig.ready()``; the
``seed_reference_data`` command runs them all. Core never imports modules: the dependency points
from modules to core only.
"""

from collections.abc import Callable

_SEEDERS: dict[str, Callable[[], int]] = {}
_LAST: dict[str, Callable[[], int]] = {}


def register_seeder(name: str, seeder: Callable[[], int], *, last: bool = False) -> None:
    """``seeder()`` upserts the reference data and returns the number of rows now current.
    ``last``: run after every other seeder (the rule registry reads what they seed, M9-1)."""
    (_LAST if last else _SEEDERS)[name] = seeder


def run_seeders() -> dict[str, int]:
    done = {name: seeder() for name, seeder in sorted(_SEEDERS.items())}
    done |= {name: seeder() for name, seeder in sorted(_LAST.items())}
    return done
