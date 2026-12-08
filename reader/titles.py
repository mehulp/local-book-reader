"""A Book's Title, from its Book File's name. Never from PDF metadata."""

from pathlib import PurePosixPath


def title_from_file_name(rel_path: str) -> str:
    return PurePosixPath(rel_path).stem
