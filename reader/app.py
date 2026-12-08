"""The HTTP app: the Shelf API, Book content, and the web UI (ADR 0003)."""

from contextlib import asynccontextmanager
from pathlib import Path, PurePosixPath

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from reader.config import Config
from reader.covers import Covers
from reader.scanner import scan
from reader.store import ReaderStateStore, StoredBook
from reader.titles import book_name

WEB = Path(__file__).parent / "web"
PLACEHOLDER_COVER = WEB / "placeholder-cover.svg"


def create_app(config: Config) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if not config.library_root.is_dir():
            raise RuntimeError(f"Library Root not found: {config.library_root}")
        store = ReaderStateStore(config.reader_state_dir / "reader.db")
        covers = Covers(config.reader_state_dir / "covers")
        scan(config, store, covers)  # at startup, before serving; background scanning comes later
        app.state.store = store
        app.state.covers = covers
        yield
        store.close()

    app = FastAPI(title="Local Book Reader", lifespan=lifespan, docs_url=None, redoc_url=None)

    def store_of(request: Request) -> ReaderStateStore:
        return request.app.state.store

    @app.get("/api/books")
    def shelf(request: Request) -> dict:
        books = [shelf_entry(book) for book in store_of(request).books_with_files()]
        books.sort(key=lambda book: (book["title"].casefold(), book["book_id"]))
        return {"books": books}

    @app.get("/api/books/{book_id}/cover")
    def cover(book_id: str, request: Request) -> FileResponse:
        book = store_of(request).book(book_id)
        if book is None:
            raise HTTPException(status_code=404, detail="No such Book")
        covers: Covers = request.app.state.covers
        if book.unreadable or not covers.has(book_id):
            return FileResponse(PLACEHOLDER_COVER, media_type="image/svg+xml")
        # A Book ID is derived from content, so its Cover never changes.
        return FileResponse(
            covers.path(book_id),
            media_type="image/jpeg",
            headers={"Cache-Control": "max-age=31536000, immutable"},
        )

    @app.get("/api/books/{book_id}/content")
    def book_content(book_id: str, request: Request) -> FileResponse:
        # Served from the Book's first Book File that still exists. FileResponse opens
        # the file per request and closes it when done, and answers Range requests.
        for rel_path in store_of(request).rel_paths_of(book_id):
            path = config.library_root / rel_path
            if path.is_file():
                return FileResponse(
                    path,
                    media_type="application/pdf",
                    filename=PurePosixPath(rel_path).name,
                    content_disposition_type="inline",
                )
        raise HTTPException(status_code=404, detail="No such Book")

    @app.get("/", include_in_schema=False)
    def index() -> FileResponse:
        return FileResponse(WEB / "index.html")

    app.mount("/static", StaticFiles(directory=WEB), name="static")
    return app


def shelf_entry(book: StoredBook) -> dict:
    name = book_name(book.rel_paths[0])
    return {
        "book_id": book.book_id,
        "title": name.title,
        "author": name.author,
        "page_count": book.page_count,
        "unreadable": book.unreadable,
        "categories": list(book.categories),
        "cover_url": f"/api/books/{book.book_id}/cover",
        "content_url": f"/api/books/{book.book_id}/content",
    }
