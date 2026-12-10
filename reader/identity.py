"""Who the reader is, as the launcher and the deploy step know it. Free of dependencies,
so both can use it before anything is installed."""

APP_ID = "local-book-reader"  # what /api/health answers, so the launcher can tell it's us
APP_NAME = "Local Book Reader"  # also the page's <title>, and so its window's
READER_HEADER = "X-Local-Book-Reader"  # stopping the server or changing its settings needs it
