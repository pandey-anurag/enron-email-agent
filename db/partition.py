"""
Adds a partition label to the three live data tables.

  observed        → data the agent already knows about
  to_be_observed  → data the agent will process/demo against

Split: 80% observed / 20% to_be_observed, fixed seed=42 for reproducibility.

Run once after seeding:
    python db/partition.py
"""
import random
from db.database import get_connection

SEED = 42
TO_BE_OBSERVED_RATIO = 0.20

TABLES = [
    ("email_index", "id"),
    ("orders",      "order_id"),
    ("shipments",   "shipment_id"),
]


def _ensure_column(conn, table: str) -> bool:
    """Add partition column if not present. Returns True if it was added."""
    cols = [r[1] for r in conn.execute(f"PRAGMA table_info({table})").fetchall()]
    if "partition" not in cols:
        conn.execute(
            f"ALTER TABLE {table} ADD COLUMN partition TEXT NOT NULL DEFAULT 'observed'"
        )
        return True
    return False


def _partition_table(conn, table: str, id_col: str) -> tuple[int, int]:
    """Assign partition labels. Returns (observed_count, to_be_observed_count)."""
    ids = [r[0] for r in conn.execute(f"SELECT {id_col} FROM {table}").fetchall()]
    rng = random.Random(SEED)
    rng.shuffle(ids)

    cutoff = len(ids) - int(len(ids) * TO_BE_OBSERVED_RATIO)
    observed_ids = set(ids[:cutoff])

    for id_ in ids:
        label = "observed" if id_ in observed_ids else "to_be_observed"
        conn.execute(
            f"UPDATE {table} SET partition = ? WHERE {id_col} = ?",
            (label, id_),
        )

    n_obs = len(observed_ids)
    n_tbo = len(ids) - n_obs
    return n_obs, n_tbo


def run():
    conn = get_connection()

    for table, id_col in TABLES:
        added = _ensure_column(conn, table)
        conn.commit()
        n_obs, n_tbo = _partition_table(conn, table, id_col)
        conn.commit()
        status = "(column added)" if added else "(column existed, re-partitioned)"
        print(f"  {table}: {n_obs} observed / {n_tbo} to_be_observed  {status}")

    conn.close()


if __name__ == "__main__":
    print("Partitioning data (80% observed / 20% to_be_observed, seed=42)...")
    run()
    print("Done.")
