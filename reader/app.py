"""The HTTP app: the Shelf API, Book content, and the web UI (ADR 0003)."""

from contextlib import asynccontextmanager
from pathlib import Path, PurePosixPath

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from reader.config import Config
from reader.scanner import scan
from reader.store import ReaderStateStore
from reader.titles import title_from_file_name

WEB = Path(__file__).parent / "web"


def create_app(config: Config) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if not config.library_root.is_dir():
            raise RuntimeError(f"Library Root not found: {config.library_root}")
        store = ReaderStateStore(config.reader_state_dir / "reader.db")
        scan(config, store)  # at startup, before serving; background scanning comes later
        app.state.store = store
        yield
        store.close()

    app = FastAPI(title="Local Book Reader", lifespan=lifespan, docs_url=None, redoc_url=None)

    def store_of(request: Request) -> ReaderStateStore:
        return request.app.state.store

    @app.get("/api/books")
    def shelf(request: Request) -> dict:
        books = [
            {
                "book_id": book.book_id,
                "title": title_from_file_name(book.rel_paths[0]),
                "categories": list(book.categories),
                "content_url": f"/api/books/{book.book_id}/content",
            }
            for book in store_of(request).books_with_files()
        ]
        books.sort(key=lambda book: (book["title"].casefold(), book["book_id"]))
        return {"books": books}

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
