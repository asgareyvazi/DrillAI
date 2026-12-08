"""Local SQLite document library with page-level citation provenance."""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import math
import re
import sqlite3
import threading
import uuid
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

TOKEN_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_./-]*")
UTC = dt.timezone.utc


@dataclass(frozen=True)
class SearchHit:
    chunk_id: str
    document_id: str
    filename: str
    page: int
    text: str
    score: float

    def citation(self, index: int) -> dict[str, object]:
        return {
            "index": index,
            "document_id": self.document_id,
            "filename": self.filename,
            "page": self.page,
            "chunk_id": self.chunk_id,
            "quote": self.text[:360].strip(),
            "score": round(self.score, 6),
        }


def _tokens(text: str) -> list[str]:
    return [token.lower() for token in TOKEN_RE.findall(text)]


class AssistantStore:
    """Thread-safe local store. All user document content remains on the machine."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._initialise()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.path, timeout=30.0)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys=ON")
        connection.execute("PRAGMA journal_mode=WAL")
        return connection

    def _initialise(self) -> None:
        with self._lock, self._connect() as db:
            db.executescript(
                """
                CREATE TABLE IF NOT EXISTS documents (
                    id TEXT PRIMARY KEY,
                    filename TEXT NOT NULL,
                    media_type TEXT NOT NULL,
                    sha256 TEXT NOT NULL UNIQUE,
                    size_bytes INTEGER NOT NULL,
                    page_count INTEGER NOT NULL,
                    chunk_count INTEGER NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS chunks (
                    id TEXT PRIMARY KEY,
                    document_id TEXT NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
                    ordinal INTEGER NOT NULL,
                    page INTEGER NOT NULL,
                    text TEXT NOT NULL,
                    token_json TEXT NOT NULL,
                    UNIQUE(document_id, ordinal)
                );
                CREATE INDEX IF NOT EXISTS ix_chunks_document ON chunks(document_id);
                CREATE TABLE IF NOT EXISTS conversations (
                    id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS messages (
                    id TEXT PRIMARY KEY,
                    conversation_id TEXT NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
                    role TEXT NOT NULL CHECK(role IN ('user','assistant')),
                    content TEXT NOT NULL,
                    citations_json TEXT NOT NULL DEFAULT '[]',
                    metadata_json TEXT NOT NULL DEFAULT '{}',
                    created_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS ix_messages_conversation ON messages(conversation_id, created_at);
                """
            )

    def add_document(
        self,
        *,
        filename: str,
        media_type: str,
        raw: bytes,
        pages: list[str],
        chunk_chars: int,
        overlap: int,
    ) -> tuple[dict[str, object], bool]:
        digest = hashlib.sha256(raw).hexdigest()
        with self._lock, self._connect() as db:
            existing = db.execute("SELECT * FROM documents WHERE sha256=?", (digest,)).fetchone()
            if existing:
                return dict(existing), False

            document_id = f"doc_{uuid.uuid4().hex}"
            chunks: list[tuple[str, str, int, int, str, str]] = []
            ordinal = 0
            step = max(1, chunk_chars - overlap)
            for page_number, page_text in enumerate(pages, start=1):
                clean = re.sub(r"\s+", " ", page_text).strip()
                if not clean:
                    continue
                start = 0
                while start < len(clean):
                    end = min(len(clean), start + chunk_chars)
                    if end < len(clean):
                        boundary = clean.rfind(" ", start + chunk_chars // 2, end)
                        if boundary > start:
                            end = boundary
                    text = clean[start:end].strip()
                    if text:
                        token_counts = Counter(_tokens(text))
                        chunks.append(
                            (
                                f"chk_{uuid.uuid4().hex}",
                                document_id,
                                ordinal,
                                page_number,
                                text,
                                json.dumps(token_counts, separators=(",", ":")),
                            )
                        )
                        ordinal += 1
                    if end >= len(clean):
                        break
                    start = max(start + step, end - overlap)

            now = dt.datetime.now(UTC).isoformat()
            db.execute(
                "INSERT INTO documents VALUES (?,?,?,?,?,?,?,?)",
                (document_id, filename, media_type, digest, len(raw), len(pages), len(chunks), now),
            )
            db.executemany("INSERT INTO chunks VALUES (?,?,?,?,?,?)", chunks)
            row = db.execute("SELECT * FROM documents WHERE id=?", (document_id,)).fetchone()
            return dict(row), True

    def list_documents(self) -> list[dict[str, object]]:
        with self._lock, self._connect() as db:
            return [dict(row) for row in db.execute("SELECT * FROM documents ORDER BY created_at DESC")]

    def delete_document(self, document_id: str) -> bool:
        with self._lock, self._connect() as db:
            cursor = db.execute("DELETE FROM documents WHERE id=?", (document_id,))
            return cursor.rowcount > 0

    def search(self, query: str, *, top_k: int, document_ids: list[str] | None = None) -> list[SearchHit]:
        query_tokens = _tokens(query)
        if not query_tokens:
            return []
        with self._lock, self._connect() as db:
            sql = (
                "SELECT c.id AS chunk_id,c.document_id,c.page,c.text,c.token_json,d.filename "
                "FROM chunks c JOIN documents d ON d.id=c.document_id"
            )
            params: list[object] = []
            if document_ids:
                placeholders = ",".join("?" for _ in document_ids)
                sql += f" WHERE c.document_id IN ({placeholders})"
                params.extend(document_ids)
            rows = db.execute(sql, params).fetchall()

        if not rows:
            return []
        document_frequency: Counter[str] = Counter()
        decoded: list[tuple[sqlite3.Row, dict[str, int]]] = []
        for row in rows:
            counts = json.loads(row["token_json"])
            decoded.append((row, counts))
            document_frequency.update(counts.keys())
        total = len(decoded)
        average_length = sum(sum(counts.values()) for _, counts in decoded) / max(total, 1)
        scored: list[SearchHit] = []
        for row, counts in decoded:
            length = sum(counts.values())
            score = 0.0
            for token in query_tokens:
                frequency = counts.get(token, 0)
                if not frequency:
                    continue
                inverse = math.log(1.0 + (total - document_frequency[token] + 0.5) / (document_frequency[token] + 0.5))
                denominator = frequency + 1.5 * (1.0 - 0.75 + 0.75 * length / max(average_length, 1.0))
                score += inverse * frequency * 2.5 / denominator
            if score > 0:
                scored.append(
                    SearchHit(
                        chunk_id=row["chunk_id"], document_id=row["document_id"],
                        filename=row["filename"], page=row["page"], text=row["text"], score=score,
                    )
                )
        return sorted(scored, key=lambda hit: (-hit.score, hit.filename, hit.page))[:top_k]

    def conversation(self, conversation_id: str | None, question: str) -> str:
        now = dt.datetime.now(UTC).isoformat()
        with self._lock, self._connect() as db:
            if conversation_id:
                exists = db.execute("SELECT 1 FROM conversations WHERE id=?", (conversation_id,)).fetchone()
                if exists:
                    db.execute("UPDATE conversations SET updated_at=? WHERE id=?", (now, conversation_id))
                    return conversation_id
            new_id = f"conv_{uuid.uuid4().hex}"
            title = question.strip()[:80] or "New conversation"
            db.execute("INSERT INTO conversations VALUES (?,?,?,?)", (new_id, title, now, now))
            return new_id

    def add_message(self, conversation_id: str, role: str, content: str, *, citations=None, metadata=None) -> dict[str, object]:
        now = dt.datetime.now(UTC).isoformat()
        message_id = f"msg_{uuid.uuid4().hex}"
        with self._lock, self._connect() as db:
            db.execute(
                "INSERT INTO messages VALUES (?,?,?,?,?,?,?)",
                (message_id, conversation_id, role, content, json.dumps(citations or []), json.dumps(metadata or {}), now),
            )
            db.execute("UPDATE conversations SET updated_at=? WHERE id=?", (now, conversation_id))
        return {"id": message_id, "conversation_id": conversation_id, "role": role, "content": content, "citations": citations or [], "metadata": metadata or {}, "created_at": now}

    def list_conversations(self) -> list[dict[str, object]]:
        with self._lock, self._connect() as db:
            rows = db.execute(
                "SELECT c.*,COUNT(m.id) AS message_count FROM conversations c LEFT JOIN messages m ON m.conversation_id=c.id GROUP BY c.id ORDER BY c.updated_at DESC"
            ).fetchall()
            return [dict(row) for row in rows]

    def messages(self, conversation_id: str) -> list[dict[str, object]]:
        with self._lock, self._connect() as db:
            rows = db.execute("SELECT * FROM messages WHERE conversation_id=? ORDER BY created_at", (conversation_id,)).fetchall()
            return [
                {**dict(row), "citations": json.loads(row["citations_json"]), "metadata": json.loads(row["metadata_json"])}
                for row in rows
            ]

    def delete_conversation(self, conversation_id: str) -> bool:
        with self._lock, self._connect() as db:
            return db.execute("DELETE FROM conversations WHERE id=?", (conversation_id,)).rowcount > 0
