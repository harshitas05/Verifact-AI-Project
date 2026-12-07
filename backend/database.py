# database.py
#
# Stores every verification so the History page and the stats can be built
# from REAL data. Uses SQLite (built into Python, nothing to install). The
# database file verifact.db is created automatically in the backend folder.
#
# Tables:
#   verifications - one row per verification (summary + the full result as JSON)
#   claims        - one row per claim (used for statistics)
#
# All queries use "?" placeholders, never string formatting, so user text can
# never change the SQL (protection against SQL injection).

import json
import os
import sqlite3
from contextlib import closing
from datetime import datetime, timezone

DB_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "verifact.db")

STATUSES = ["SUPPORTED", "CONTRADICTED", "INSUFFICIENT_EVIDENCE"]


def get_connection():

    conn = sqlite3.connect(DB_FILE)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")

    return conn


def init_db():
    """Create the tables if they do not exist yet (safe to call every start)."""

    with closing(get_connection()) as conn:
        with conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS verifications (
                    id                INTEGER PRIMARY KEY AUTOINCREMENT,
                    created_at        TEXT    NOT NULL,
                    input_text        TEXT    NOT NULL,
                    overall_result    TEXT    NOT NULL,
                    reliability_score REAL    NOT NULL,
                    reliability_label TEXT    NOT NULL,
                    claim_count       INTEGER NOT NULL,
                    sources_checked   INTEGER NOT NULL,
                    latency_ms        REAL    NOT NULL,
                    result_json       TEXT    NOT NULL
                );

                CREATE TABLE IF NOT EXISTS claims (
                    id                    INTEGER PRIMARY KEY AUTOINCREMENT,
                    verification_id       INTEGER NOT NULL
                        REFERENCES verifications(id) ON DELETE CASCADE,
                    claim_text            TEXT    NOT NULL,
                    status                TEXT    NOT NULL,
                    confidence            REAL,
                    sources_checked       INTEGER,
                    supporting_sources    INTEGER,
                    contradicting_sources INTEGER
                );

                CREATE INDEX IF NOT EXISTS idx_claims_verification
                    ON claims(verification_id);
                """
            )


def save_verification(input_text, result):
    """Save one finished verification. Returns its new id."""

    created_at = datetime.now(timezone.utc).isoformat(timespec="seconds")

    claims = result.get("claims", [])

    with closing(get_connection()) as conn:
        with conn:  # commits on success, rolls back on error

            cursor = conn.execute(
                """
                INSERT INTO verifications
                    (created_at, input_text, overall_result, reliability_score,
                     reliability_label, claim_count, sources_checked,
                     latency_ms, result_json)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    created_at,
                    input_text,
                    result.get("result", ""),
                    result.get("reliability_score", 0),
                    result.get("reliability_label", ""),
                    len(claims),
                    result.get("sources_checked", 0),
                    result.get("latency", 0),
                    json.dumps(result),
                ),
            )

            verification_id = cursor.lastrowid

            conn.executemany(
                """
                INSERT INTO claims
                    (verification_id, claim_text, status, confidence,
                     sources_checked, supporting_sources, contradicting_sources)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (
                        verification_id,
                        c.get("claim", ""),
                        c.get("status", ""),
                        c.get("confidence"),
                        c.get("sources_checked"),
                        c.get("supporting_sources"),
                        c.get("contradicting_sources"),
                    )
                    for c in claims
                ],
            )

    return verification_id


def list_verifications(limit=50, offset=0):
    """Newest first. Short summaries for the History table."""

    with closing(get_connection()) as conn:
        rows = conn.execute(
            """
            SELECT id, created_at, input_text, overall_result,
                   reliability_score, reliability_label, claim_count
            FROM verifications
            ORDER BY id DESC
            LIMIT ? OFFSET ?
            """,
            (limit, offset),
        ).fetchall()

    items = []

    for row in rows:
        text = row["input_text"]

        items.append(
            {
                "id": row["id"],
                "created_at": row["created_at"],
                "preview": text if len(text) <= 120 else text[:117] + "...",
                "overall_result": row["overall_result"],
                "reliability_score": row["reliability_score"],
                "reliability_label": row["reliability_label"],
                "claim_count": row["claim_count"],
            }
        )

    return items


def get_verification(verification_id):
    """The full saved result (same shape as /verify), or None if not found."""

    with closing(get_connection()) as conn:
        row = conn.execute(
            """
            SELECT id, created_at, input_text, result_json
            FROM verifications WHERE id = ?
            """,
            (verification_id,),
        ).fetchone()

    if row is None:
        return None

    result = json.loads(row["result_json"])
    result["id"] = row["id"]
    result["created_at"] = row["created_at"]
    result["input_text"] = row["input_text"]

    return result


def get_stats():
    """Totals computed from the stored data. Never invents numbers."""

    with closing(get_connection()) as conn:

        totals = conn.execute(
            "SELECT COUNT(*) AS n, AVG(reliability_score) AS avg_score "
            "FROM verifications"
        ).fetchone()

        status_rows = conn.execute(
            "SELECT status, COUNT(*) AS n FROM claims GROUP BY status"
        ).fetchall()

    counts = {status: 0 for status in STATUSES}

    for row in status_rows:
        counts[row["status"]] = row["n"]

    total_claims = sum(counts.values())

    if totals["n"] == 0:
        return {
            "has_data": False,
            "total_verifications": 0,
            "average_reliability": None,
            "total_claims": 0,
            "status_counts": counts,
            "status_percentages": None,
        }

    return {
        "has_data": True,
        "total_verifications": totals["n"],
        "average_reliability": round(totals["avg_score"], 1),
        "total_claims": total_claims,
        "status_counts": counts,
        "status_percentages": {
            status: round(100 * counts[status] / total_claims, 1)
            for status in STATUSES
        } if total_claims else None,
    }
