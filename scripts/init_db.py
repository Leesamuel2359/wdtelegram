import sys
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.config import get_settings
from app.db.database import Database


def main() -> None:
    db = Database(get_settings().database_path)
    db.initialize()
    print(f"Initialized database at {db.path}")


if __name__ == "__main__":
    main()
