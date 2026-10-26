"""Tools package for repository inspection and modification."""

from coder.tools.code_search import search_code
from coder.tools.file_reader import FileReadError, read_file
from coder.tools.file_search import find_files, list_project_files
from coder.tools.patch import edit_file, write_file
from coder.tools.registry import ToolDefinition, ToolRegistry
from coder.tools.test_runner import run_tests

__all__ = [
    "FileReadError",
    "ToolDefinition",
    "ToolRegistry",
    "edit_file",
    "find_files",
    "list_project_files",
    "read_file",
    "run_tests",
    "search_code",
    "write_file",
]
