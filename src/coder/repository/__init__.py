"""Repository discovery, ignore rules, scanning, and indexing."""

from __future__ import annotations

from coder.repository.ignore import IgnoreRuleManager
from coder.repository.index import CodeSearchIndex
from coder.repository.scanner import FileInfo, RepositoryScanner
from coder.repository.symbols import SymbolExtractor, SymbolInfo

__all__ = [
    "CodeSearchIndex",
    "FileInfo",
    "IgnoreRuleManager",
    "RepositoryScanner",
    "SymbolExtractor",
    "SymbolInfo",
]
