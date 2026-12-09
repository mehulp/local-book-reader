"""A Book's Title and Author, from its Book File's name. Never from PDF metadata.

Names follow `Title - Author_NNNpages.pdf`, sometimes with a download suffix
(`... (2).pdf`). In order: drop the extension, a trailing ` (n)`, a trailing
`_NNNpages`, then split on the last ` - `. Without ` - `, it's all Title. A few odd
names will split wrongly; that's accepted.
"""

import re
from dataclasses import dataclass
from pathlib import PurePosixPath

_DOWNLOAD_SUFFIX = re.compile(r" \(\d+\)$")
_PAGES_TAG = re.compile(r"_\d+pages$", re.IGNORECASE)
_SEPARATOR = " - "


@dataclass(frozen=True)
class BookName:
    title: str
    author: str | None


def book_name(rel_path: str) -> BookName:
    name = PurePosixPath(rel_path).name
    if name.lower().endswith(".pdf"):
        name = name[: -len(".pdf")]
    name = _PAGES_TAG.sub("", _DOWNLOAD_SUFFIX.sub("", name))
    title, separator, author = name.rpartition(_SEPARATOR)
    if separator and title.strip() and author.strip():
        return BookName(title.strip(), author.strip())
    return BookName(name.strip(), None)
