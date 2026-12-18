"""Structural code discovery and symbol extraction."""

from __future__ import annotations

import ast
import re
from dataclasses import dataclass
from pathlib import Path


@dataclass(slots=True)
class SymbolInfo:
    """Extracted code symbol metadata."""

    name: str
    kind: str  # function, async_function, class, method, import
    file_path: str
    line_number: int
    end_line: int
    docstring: str = ""
    signature: str = ""


# Generic regex patterns for non-Python languages
GENERIC_PATTERNS = [
    # JavaScript / TypeScript function or const arrow func
    (
        "function",
        re.compile(r"^\s*(?:export\s+)?(?:async\s+)?function\s+([\w$]+)\s*\(", re.MULTILINE),
    ),
    (
        "function",
        re.compile(
            r"^\s*(?:export\s+)?const\s+([\w$]+)\s*=\s*(?:async\s*)?\([^)]*\)\s*=>", re.MULTILINE
        ),
    ),
    # Classes in JS/TS/Java/C#
    (
        "class",
        re.compile(r"^\s*(?:export\s+)?(?:abstract\s+)?class\s+([\w$]+)", re.MULTILINE),
    ),
    # Go func
    (
        "function",
        re.compile(r"^\s*func\s+(?:\([^)]+\)\s+)?([\w]+)\s*\(", re.MULTILINE),
    ),
    # Rust fn or struct
    (
        "function",
        re.compile(r"^\s*(?:pub\s+)?(?:async\s+)?fn\s+([\w]+)\s*\(", re.MULTILINE),
    ),
    (
        "class",
        re.compile(r"^\s*(?:pub\s+)?struct\s+([\w]+)", re.MULTILINE),
    ),
]


class SymbolExtractor:
    """Extract code definitions, classes, functions, and imports."""

    def __init__(self, use_treesitter: bool = True) -> None:
        self.use_treesitter = use_treesitter
        self._treesitter_available = False
        if use_treesitter:
            try:
                import tree_sitter  # type: ignore # noqa: F401

                self._treesitter_available = True
            except ImportError:
                self._treesitter_available = False

    def extract_from_file(
        self,
        file_path: Path | str,
        content: str | None = None,
    ) -> list[SymbolInfo]:
        """Extract symbols from a file on disk or provided text content."""
        p = Path(file_path)
        if content is None:
            try:
                content = p.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                return []

        rel_path = str(file_path).replace("\\", "/")
        if p.suffix.lower() == ".py":
            return self._extract_python_ast(content, rel_path)

        # Fallback to generic patterns for other languages
        return self._extract_generic(content, rel_path)

    @staticmethod
    def _extract_python_ast(content: str, file_path: str) -> list[SymbolInfo]:
        """Extract symbols using Python's built-in AST parser."""
        symbols: list[SymbolInfo] = []
        try:
            tree = ast.parse(content)
        except SyntaxError:
            # Fallback to regex if file has invalid/partial syntax
            return SymbolExtractor._extract_python_regex(content, file_path)

        for node in ast.iter_child_nodes(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                kind = "async_function" if isinstance(node, ast.AsyncFunctionDef) else "function"
                doc = ast.get_docstring(node) or ""
                end_line = getattr(node, "end_lineno", node.lineno)
                symbols.append(
                    SymbolInfo(
                        name=node.name,
                        kind=kind,
                        file_path=file_path,
                        line_number=node.lineno,
                        end_line=end_line,
                        docstring=doc.strip(),
                    )
                )

            elif isinstance(node, ast.ClassDef):
                doc = ast.get_docstring(node) or ""
                end_line = getattr(node, "end_lineno", node.lineno)
                symbols.append(
                    SymbolInfo(
                        name=node.name,
                        kind="class",
                        file_path=file_path,
                        line_number=node.lineno,
                        end_line=end_line,
                        docstring=doc.strip(),
                    )
                )
                # Methods inside class
                for child in node.body:
                    if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        m_doc = ast.get_docstring(child) or ""
                        m_end = getattr(child, "end_lineno", child.lineno)
                        symbols.append(
                            SymbolInfo(
                                name=f"{node.name}.{child.name}",
                                kind="method",
                                file_path=file_path,
                                line_number=child.lineno,
                                end_line=m_end,
                                docstring=m_doc.strip(),
                            )
                        )

            elif isinstance(node, ast.Import):
                for alias in node.names:
                    symbols.append(
                        SymbolInfo(
                            name=alias.name,
                            kind="import",
                            file_path=file_path,
                            line_number=node.lineno,
                            end_line=node.lineno,
                        )
                    )

            elif isinstance(node, ast.ImportFrom):
                mod = node.module or ""
                for alias in node.names:
                    symbols.append(
                        SymbolInfo(
                            name=f"{mod}.{alias.name}" if mod else alias.name,
                            kind="import",
                            file_path=file_path,
                            line_number=node.lineno,
                            end_line=node.lineno,
                        )
                    )

        return symbols

    @staticmethod
    def _extract_python_regex(content: str, file_path: str) -> list[SymbolInfo]:
        """Regex-based fallback for partial or syntax-invalid Python files."""
        symbols: list[SymbolInfo] = []
        for i, line in enumerate(content.splitlines(), start=1):
            m_func = re.match(r"^\s*(?:async\s+)?def\s+([a-zA-Z_]\w*)", line)
            if m_func:
                symbols.append(
                    SymbolInfo(
                        name=m_func.group(1),
                        kind="function",
                        file_path=file_path,
                        line_number=i,
                        end_line=i,
                    )
                )
            m_cls = re.match(r"^\s*class\s+([a-zA-Z_]\w*)", line)
            if m_cls:
                symbols.append(
                    SymbolInfo(
                        name=m_cls.group(1),
                        kind="class",
                        file_path=file_path,
                        line_number=i,
                        end_line=i,
                    )
                )
        return symbols

    @staticmethod
    def _extract_generic(content: str, file_path: str) -> list[SymbolInfo]:
        """Extract symbols from non-Python files using common language patterns."""
        symbols: list[SymbolInfo] = []

        for kind, pattern in GENERIC_PATTERNS:
            for match in pattern.finditer(content):
                name = match.group(1)
                # Compute line number from character offset
                line_no = content[: match.start()].count("\n") + 1
                symbols.append(
                    SymbolInfo(
                        name=name,
                        kind=kind,
                        file_path=file_path,
                        line_number=line_no,
                        end_line=line_no,
                    )
                )

        return symbols
