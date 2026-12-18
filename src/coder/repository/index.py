"""Persistent SQLite FTS5 code search index with schema versioning and incremental updates."""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any

from coder.config import settings
from coder.exceptions import CodeIndexError
from coder.repository.scanner import FileInfo, RepositoryScanner
from coder.repository.symbols import SymbolExtractor

CURRENT_SCHEMA_VERSION = 1


class CodeSearchIndex:
    """Manage a local SQLite FTS5 full-text search index for repository code."""

    def __init__(
        self,
        project_root: str | Path = ".",
        db_path: str | Path | None = None,
        *,
        scanner: RepositoryScanner | None = None,
        symbol_extractor: SymbolExtractor | None = None,
    ) -> None:
        self.project_root = Path(project_root).resolve()
        raw_db_path = db_path or settings.index_db_path

        p = Path(raw_db_path)
        if p.is_absolute():
            self.db_path = p
        else:
            self.db_path = (self.project_root / p).resolve()

        self.scanner = scanner or RepositoryScanner(self.project_root)
        self.symbol_extractor = symbol_extractor or SymbolExtractor()
        self._conn: sqlite3.Connection | None = None

        self._init_db()

    def _get_connection(self) -> sqlite3.Connection:
        """Get or establish thread-safe SQLite connection."""
        if self._conn is None:
            self.db_path.parent.mkdir(parents=True, exist_ok=True)
            self._conn = sqlite3.connect(
                str(self.db_path),
                timeout=10.0,
                check_same_thread=False,
            )
            self._conn.row_factory = sqlite3.Row
            # Enable WAL mode for high-concurrency reading
            try:
                self._conn.execute("PRAGMA journal_mode = WAL")
                self._conn.execute("PRAGMA synchronous = NORMAL")
            except sqlite3.Error:
                pass
        return self._conn

    def _init_db(self) -> None:
        """Initialize database tables with schema versioning and automatic corruption recovery."""
        try:
            conn = self._get_connection()
            with conn:
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS schema_meta (
                        key TEXT PRIMARY KEY,
                        value TEXT NOT NULL
                    )
                    """
                )
                cur = conn.execute("SELECT value FROM schema_meta WHERE key = 'version'")
                row = cur.fetchone()
                version = int(row["value"]) if row else 0

                if version != CURRENT_SCHEMA_VERSION:
                    self._create_schema(conn)
        except sqlite3.DatabaseError:
            # Recovery from corrupt or invalid database file
            self.close()
            try:
                if self.db_path.is_file():
                    self.db_path.unlink()
                conn = self._get_connection()
                with conn:
                    conn.execute(
                        """
                        CREATE TABLE IF NOT EXISTS schema_meta (
                            key TEXT PRIMARY KEY,
                            value TEXT NOT NULL
                        )
                        """
                    )
                    self._create_schema(conn)
            except Exception as exc:
                raise CodeIndexError(
                    f"Failed to recover and initialize SQLite index at {self.db_path}: {exc}"
                ) from exc
        except sqlite3.Error as exc:
            raise CodeIndexError(
                f"Failed to initialize SQLite index at {self.db_path}: {exc}"
            ) from exc

    def _create_schema(self, conn: sqlite3.Connection) -> None:
        """Drop existing tables and create fresh schema."""
        conn.execute("DROP TABLE IF EXISTS fts_code")
        conn.execute("DROP TABLE IF EXISTS fts_symbols")
        conn.execute("DROP TABLE IF EXISTS symbols")
        conn.execute("DROP TABLE IF EXISTS files")

        conn.execute(
            """
            CREATE TABLE files (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                path TEXT UNIQUE NOT NULL,
                size INTEGER NOT NULL,
                mtime REAL NOT NULL,
                content_hash TEXT NOT NULL
            )
            """
        )

        conn.execute(
            """
            CREATE TABLE symbols (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                file_path TEXT NOT NULL,
                name TEXT NOT NULL,
                kind TEXT NOT NULL,
                line INTEGER NOT NULL,
                end_line INTEGER NOT NULL,
                docstring TEXT NOT NULL
            )
            """
        )

        conn.execute(
            """
            CREATE VIRTUAL TABLE fts_code USING fts5(
                path UNINDEXED,
                content,
                tokenize = 'porter unicode61'
            )
            """
        )

        conn.execute(
            """
            CREATE VIRTUAL TABLE fts_symbols USING fts5(
                name,
                kind,
                path UNINDEXED,
                docstring,
                tokenize = 'porter unicode61'
            )
            """
        )

        conn.execute(
            "INSERT OR REPLACE INTO schema_meta (key, value) VALUES ('version', ?)",
            (str(CURRENT_SCHEMA_VERSION),),
        )

    def index_repository(self, force_rebuild: bool = False) -> dict[str, int]:
        """Perform full or incremental index update on project repository."""
        conn = self._get_connection()

        if force_rebuild:
            with conn:
                self._create_schema(conn)

        current_files = self.scanner.scan()

        # Load indexed state from DB
        cur = conn.execute("SELECT path, size, mtime, content_hash FROM files")
        indexed_files = {row["path"]: row for row in cur.fetchall()}

        added, modified, deleted = [], [], []

        for path, info in current_files.items():
            if path not in indexed_files:
                added.append(info)
            else:
                old = indexed_files[path]
                if old["size"] != info.size or old["content_hash"] != info.content_hash:
                    modified.append(info)

        for path in indexed_files:
            if path not in current_files:
                deleted.append(path)

        with conn:
            # 1. Remove deleted files
            for del_path in deleted:
                self._remove_file(conn, del_path)

            # 2. Update modified files
            for mod_info in modified:
                self._remove_file(conn, mod_info.rel_path)
                self._index_file(conn, mod_info)

            # 3. Add new files
            for add_info in added:
                self._index_file(conn, add_info)

        return {
            "total_files": len(current_files),
            "added": len(added),
            "modified": len(modified),
            "deleted": len(deleted),
        }

    def _remove_file(self, conn: sqlite3.Connection, rel_path: str) -> None:
        """Remove a file and its symbols/FTS records from the index."""
        conn.execute("DELETE FROM files WHERE path = ?", (rel_path,))
        conn.execute("DELETE FROM symbols WHERE file_path = ?", (rel_path,))
        conn.execute("DELETE FROM fts_code WHERE path = ?", (rel_path,))
        conn.execute("DELETE FROM fts_symbols WHERE path = ?", (rel_path,))

    def _index_file(self, conn: sqlite3.Connection, file_info: FileInfo) -> None:
        """Parse, record symbols, and index a single file in FTS5."""
        try:
            content = file_info.abs_path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            return

        conn.execute(
            """
            INSERT INTO files (path, size, mtime, content_hash)
            VALUES (?, ?, ?, ?)
            """,
            (file_info.rel_path, file_info.size, file_info.mtime, file_info.content_hash),
        )

        conn.execute(
            "INSERT INTO fts_code (path, content) VALUES (?, ?)",
            (file_info.rel_path, content),
        )

        symbols = self.symbol_extractor.extract_from_file(file_info.abs_path, content=content)
        for sym in symbols:
            conn.execute(
                """
                INSERT INTO symbols (file_path, name, kind, line, end_line, docstring)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    file_info.rel_path,
                    sym.name,
                    sym.kind,
                    sym.line_number,
                    sym.end_line,
                    sym.docstring,
                ),
            )
            conn.execute(
                """
                INSERT INTO fts_symbols (name, kind, path, docstring)
                VALUES (?, ?, ?, ?)
                """,
                (sym.name, sym.kind, file_info.rel_path, sym.docstring),
            )

    def search_code(self, query: str, limit: int = 15) -> list[dict[str, Any]]:
        """Search code snippets using FTS5 ranking (BM25)."""
        clean_q = self._sanitize_fts_query(query)
        if not clean_q:
            return []

        conn = self._get_connection()
        try:
            cur = conn.execute(
                """
                SELECT path, snippet(fts_code, 1, '>>>', '<<<', '...', 12) as match_snippet, rank
                FROM fts_code
                WHERE fts_code MATCH ?
                ORDER BY rank
                LIMIT ?
                """,
                (clean_q, limit),
            )
            results = []
            for row in cur.fetchall():
                results.append(
                    {
                        "file": row["path"],
                        "snippet": row["match_snippet"],
                        "score": round(float(row["rank"]), 3),
                    }
                )
            return results
        except sqlite3.OperationalError:
            return []

    def search_symbols(self, query: str, limit: int = 15) -> list[dict[str, Any]]:
        """Search symbol names, methods, and classes using FTS5."""
        clean_q = self._sanitize_fts_query(query)
        if not clean_q:
            return []

        conn = self._get_connection()
        try:
            cur = conn.execute(
                """
                SELECT s.name, s.kind, s.file_path, s.line, s.end_line, s.docstring, fts.rank
                FROM fts_symbols fts
                JOIN symbols s ON s.file_path = fts.path AND s.name = fts.name
                WHERE fts_symbols MATCH ?
                ORDER BY fts.rank
                LIMIT ?
                """,
                (clean_q, limit),
            )
            results = []
            for row in cur.fetchall():
                results.append(
                    {
                        "name": row["name"],
                        "kind": row["kind"],
                        "file": row["file_path"],
                        "line": row["line"],
                        "end_line": row["end_line"],
                        "docstring": row["docstring"],
                        "score": round(float(row["rank"]), 3),
                    }
                )
            return results
        except sqlite3.OperationalError:
            return []

    def get_file_symbols(self, file_path: str) -> list[dict[str, Any]]:
        """Retrieve all extracted symbols for a given project file."""
        conn = self._get_connection()
        norm_path = file_path.replace("\\", "/")
        cur = conn.execute(
            """
            SELECT name, kind, line, end_line, docstring
            FROM symbols
            WHERE file_path = ?
            ORDER BY line ASC
            """,
            (norm_path,),
        )
        return [dict(row) for row in cur.fetchall()]

    @staticmethod
    def _sanitize_fts_query(query: str) -> str:
        """Sanitize query string for safe FTS5 MATCH syntax."""
        tokens = [token for token in query.replace('"', " ").replace("'", " ").split() if token]
        if not tokens:
            return ""
        # Quote individual tokens to prevent syntax errors with punctuation
        return " ".join(f'"{t}"' for t in tokens)

    def update(self, *, rebuild: bool = False) -> dict[str, int]:
        """Perform full or incremental index update on project repository."""
        stats = self.index_repository(force_rebuild=rebuild)
        return {
            "total": stats["total_files"],
            "added": stats["added"],
            "updated": stats["modified"],
            "deleted": stats["deleted"],
        }

    def search(self, query: str, limit: int = 15) -> list[dict[str, Any]]:
        """Search code and symbols across repository files."""
        symbol_matches = self.search_symbols(query, limit=limit)
        code_matches = self.search_code(query, limit=limit)

        combined: list[dict[str, Any]] = []
        seen_keys: set[tuple[str, int]] = set()

        for s in symbol_matches:
            key = (s["file"], s["line"])
            if key not in seen_keys:
                seen_keys.add(key)
                combined.append(
                    {
                        "path": s["file"],
                        "line": s["line"],
                        "kind": f"symbol ({s['kind']}: {s['name']})",
                        "snippet": s.get("docstring") or s["name"],
                    }
                )

        for c in code_matches:
            key = (c["file"], 1)
            if key not in seen_keys:
                seen_keys.add(key)
                combined.append(
                    {
                        "path": c["file"],
                        "line": 1,
                        "kind": "code",
                        "snippet": c["snippet"],
                    }
                )

        return combined[:limit]

    def close(self) -> None:
        """Close database connection."""
        if self._conn:
            self._conn.close()
            self._conn = None
