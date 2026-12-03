"""Durable claims, observations and source-report receipts for a comparison."""

import json
import sqlite3
from pathlib import Path
from typing import Any


def encode(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False)


class Journal:
    def __init__(self, root: Path, *, read_only: bool = False) -> None:
        self.root = root.resolve()
        mode = "ro" if read_only else "rw"
        self.db = sqlite3.connect(
            f"{(self.root / 'journal.sqlite').as_uri()}?mode={mode}", uri=True
        )
        self.db.row_factory = sqlite3.Row

    @classmethod
    def create(cls, root: Path, identity: dict[str, Any]) -> None:
        root.mkdir(parents=True, exist_ok=False)
        db = sqlite3.connect(root / "journal.sqlite")
        try:
            db.executescript("""
                CREATE TABLE identity (data TEXT NOT NULL);
                CREATE TABLE windows (
                    id INTEGER PRIMARY KEY, selection TEXT NOT NULL, receipt TEXT
                );
                CREATE TABLE cells (
                    key TEXT PRIMARY KEY, window INTEGER NOT NULL, state TEXT NOT NULL, evidence TEXT
                );
                CREATE TABLE attempts (window INTEGER NOT NULL, data TEXT NOT NULL);
            """)
            with db:
                db.execute("INSERT INTO identity VALUES (?)", (encode(identity),))
        finally:
            db.close()

    def close(self) -> None:
        self.db.close()

    def identity(self) -> dict[str, Any]:
        row = self.db.execute("SELECT data FROM identity").fetchone()
        if row is None:
            raise ValueError("Campaign initialization was interrupted")
        document: dict[str, Any] = json.loads(row["data"])
        return document

    def cells(self, *, window: int | None = None) -> list[dict[str, Any]]:
        query = "SELECT key, window, state, evidence FROM cells"
        rows = (
            self.db.execute(query + " ORDER BY rowid")
            if window is None
            else self.db.execute(query + " WHERE window = ? ORDER BY rowid", (window,))
        )
        return [
            {**dict(row), "evidence": json.loads(row["evidence"]) if row["evidence"] else None}
            for row in rows
        ]

    def windows(self) -> list[dict[str, Any]]:
        return [
            {
                "id": row["id"],
                "selection": json.loads(row["selection"]),
                "receipt": json.loads(row["receipt"]) if row["receipt"] else None,
            }
            for row in self.db.execute("SELECT id, selection, receipt FROM windows ORDER BY id")
        ]

    def begin(
        self, selection: dict[str, Any], keys: list[str], *, resume: bool
    ) -> tuple[int, list[str]]:
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            if self.db.execute("SELECT 1 FROM windows WHERE receipt IS NULL").fetchone():
                raise ValueError("An unsealed window requires owner review. Inspect the journal.")
            existing = {row["key"]: row["state"] for row in self.cells() if row["key"] in keys}
            if any(state != "complete" for state in existing.values()):
                raise ValueError(
                    "An interrupted cell requires owner review. Its claim is preserved."
                )
            if existing and not resume:
                raise ValueError(
                    "Completed cells already exist. Explicit resume selects unstarted cells."
                )
            pending = [key for key in keys if key not in existing]
            if not pending:
                raise ValueError("The selected segment has no unstarted cells")
            cursor = self.db.execute(
                "INSERT INTO windows(selection) VALUES (?)",
                (encode({**selection, "cells": keys, "pending": pending}),),
            )
            assert cursor.lastrowid is not None
            return cursor.lastrowid, pending

    def claim(self, window: int, key: str) -> Path:
        path = self.root / "cells" / key
        if path.exists() or path.is_symlink():
            raise ValueError("Observation storage already exists. Inspect it before continuing.")
        with self.db:
            self.db.execute("INSERT INTO cells VALUES (?, ?, 'started', NULL)", (key, window))
        path.mkdir(parents=True, exist_ok=False)
        return path

    def finish(self, window: int, key: str, evidence: dict[str, Any], *, complete: bool) -> None:
        with self.db:
            cursor = self.db.execute(
                "UPDATE cells SET state = ?, evidence = ? WHERE key = ? AND window = ? AND state = 'started'",
                (
                    "complete" if complete else "interrupted",
                    # Preserve the nested JSON order used by comparison requests.
                    json.dumps(evidence, ensure_ascii=False, allow_nan=False),
                    key,
                    window,
                ),
            )
            if cursor.rowcount != 1:
                raise ValueError("Observation is already sealed or belongs to a different window")

    def attempt(self, window: int, event: dict[str, Any]) -> None:
        with self.db:
            self.db.execute("INSERT INTO attempts VALUES (?, ?)", (window, encode(event)))

    def attempts(self, window: int) -> list[dict[str, Any]]:
        return [
            json.loads(row["data"])
            for row in self.db.execute(
                "SELECT data FROM attempts WHERE window = ? ORDER BY rowid", (window,)
            )
        ]

    def seal(self, window: int, receipt: dict[str, Any]) -> None:
        with self.db:
            cursor = self.db.execute(
                "UPDATE windows SET receipt = ? WHERE id = ? AND receipt IS NULL",
                (encode(receipt), window),
            )
            if cursor.rowcount != 1:
                raise ValueError("Window is already sealed")
