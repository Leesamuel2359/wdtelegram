from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path


def seed_cost_prices() -> None:
    destination = Path(os.getenv("COST_PRICE_CSV", "data/cost_prices.csv"))
    if not destination.is_absolute():
        destination = Path("/app") / destination

    source = Path("/app/seed-data/cost_prices.csv")
    if destination.exists() or not source.exists():
        return

    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, destination)


def main() -> None:
    seed_cost_prices()
    os.execvp(sys.executable, [sys.executable, "-m", "app"])


if __name__ == "__main__":
    main()
