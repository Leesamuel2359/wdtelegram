import sqlite3
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]


def _database_path() -> Path:
    env_path = PROJECT_ROOT / ".env"
    if env_path.exists():
        for line in env_path.read_text(encoding="utf-8").splitlines():
            if line.strip().startswith("DATABASE_PATH="):
                value = line.split("=", 1)[1].strip().strip('"').strip("'")
                path = Path(value)
                return path if path.is_absolute() else PROJECT_ROOT / path
    return PROJECT_ROOT / "data" / "carousell_prices.db"


def main() -> None:
    db_path = _database_path()
    if not db_path.exists():
        print(f"No database found at {db_path}")
        return
    with sqlite3.connect(db_path) as conn:
        conn.execute("DELETE FROM listings")
        conn.execute("DELETE FROM price_snapshots")
    print(f"Cleared cached listings and price snapshots from {db_path}")


if __name__ == "__main__":
    main()
