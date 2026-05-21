CREATE TABLE IF NOT EXISTS search_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    reference TEXT NOT NULL,
    user_id INTEGER,
    result_count INTEGER NOT NULL,
    searched_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS listings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    reference_query TEXT NOT NULL,
    title TEXT NOT NULL,
    price REAL NOT NULL,
    currency TEXT NOT NULL,
    price_usd REAL NOT NULL,
    detected_reference TEXT NOT NULL,
    url TEXT NOT NULL UNIQUE,
    seller_username TEXT,
    seller_location TEXT,
    posted_date TEXT,
    source TEXT NOT NULL,
    scraped_at TEXT NOT NULL,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS price_snapshots (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    reference TEXT NOT NULL,
    listings_found INTEGER NOT NULL,
    lowest_price REAL,
    average_price REAL,
    median_price REAL,
    currency TEXT NOT NULL,
    captured_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_search_history_reference ON search_history(reference);
CREATE INDEX IF NOT EXISTS idx_listings_reference_query ON listings(reference_query);
CREATE INDEX IF NOT EXISTS idx_listings_updated_at ON listings(updated_at);
CREATE INDEX IF NOT EXISTS idx_price_snapshots_reference ON price_snapshots(reference);
