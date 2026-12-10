"""The HTTP app: the Shelf API, Book content, the web UI, and the routes the launcher and
the UI use to look after the server's life (ADR 0003)."""

import asyncio
import time
from collections.abc import Callable
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import ValidationError
from starlette.concurrency import run_in_threadpool

from reader import __version__, positions, reader_tabs
from reader.config import Config
from reader.heartbeat import Heartbeat
from reader.library import Library, LibraryUnavailable
from reader.scans import Scans
from reader.shelf import categories, narrowed
from reader.store import ReaderStateStore, ReaderTabs, StoredBook, StoredPosition
from reader.titles import book_name

WEB = Path(__file__).parent / "web"
PLACEHOLDER_COVER = WEB / "placeholder-cover.svg"
CONTINUE_READING_LIMIT = 12
APP_ID = "local-book-reader"  # what the launcher looks for in /api/health
# Asking the server to stop needs this header. A web page elsewhere can't send it to us
# without CORS allowing it, which we never do, so it can't stop the reader behind your back.
SHUTDOWN_HEADER = "X-Local-Book-Reader"


def utc_now() -> datetime:
    return datetime.now(UTC)


def create_app(
    config: Config,
    clock: Callable[[], datetime] = utc_now,
    stop: Callable[[], None] | None = None,
    heartbeat_clock: Callable[[], float] = time.monotonic,
) -> FastAPI:
    """`clock` is the time of day, for Reading Positions. `stop` asks the server running
    the app to shut down cleanly; without it (in process, under tests) the shutdown route
    can't stop anything and no heartbeat is watched for. `heartbeat_clock` measures the
    silence, in seconds."""
    library = Library(config, clock)
    heartbeat = Heartbeat(on_silence=stop, clock=heartbeat_clock) if stop else None

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        library.open()  # if the drive is there; if not, a later request tries again
        if heartbeat:
            heartbeat.start()
        yield
        if heartbeat:
            heartbeat.stop()
        await asyncio.to_thread(library.close)  # off the event loop: a Scan may take a moment

    app = FastAPI(title="Local Book Reader", lifespan=lifespan, docs_url=None, redoc_url=None)

    @app.exception_handler(LibraryUnavailable)
    def library_unavailable(request: Request, error: LibraryUnavailable) -> JSONResponse:
        return JSONResponse({"detail": "Library drive not found"}, status_code=503)

    def store_of(request: Request) -> ReaderStateStore:
        return library.store

    @app.get("/api/health")
    def health() -> dict:
        return {"app": APP_ID, "name": "Local Book Reader", "version": __version__}

    # Checks again each time, and opens the Library once it's there: Retry in the UI.
    @app.get("/api/library")
    def library_status() -> dict:
        return {"available": library.open(), "library_root": str(config.library_root)}

    @app.post("/api/heartbeat", status_code=204)
    def heartbeat_route() -> Response:
        if heartbeat:
            heartbeat.beat()
        return Response(status_code=204)

    @app.post("/api/shutdown", status_code=202)
    def shutdown(request: Request) -> Response:
        if request.headers.get(SHUTDOWN_HEADER) is None:
            raise HTTPException(status_code=403, detail=f"Send the {SHUTDOWN_HEADER} header to stop the server")
        if stop is None:
            raise HTTPException(status_code=503, detail="This server can't be stopped from here")
        stop()  # the server finishes this answer, then shuts down cleanly
        return Response(status_code=202)

    # Optionally narrowed to one Category, and to Books matching a search term.
    @app.get("/api/books")
    def shelf(request: Request, category: str | None = None, search: str | None = None) -> dict:
        found = narrowed(store_of(request).books_with_files(), category, search)
        books = [shelf_entry(book) for book in found]
        books.sort(key=lambda book: (book["title"].casefold(), book["book_id"]))
        return {"books": books}

    @app.get("/api/categories")
    def shelf_categories(request: Request) -> dict:
        return {"categories": categories(store_of(request).books_with_files())}

    @app.get("/api/scan-status")
    def scan_status(request: Request) -> dict:
        return library.scans.status()

    # Starts nothing if a scan is running already: that one's result is what to wait for.
    @app.post("/api/rescan", status_code=202)
    def rescan(request: Request) -> dict:
        scans: Scans = library.scans
        started = scans.start()
        return {"started": started, **scans.status()}

    @app.get("/api/books/{book_id}/cover")
    def cover(book_id: str, request: Request) -> FileResponse:
        book = store_of(request).book(book_id)
        if book is None:
            raise HTTPException(status_code=404, detail="No such Book")
        covers = library.covers
        if book.unreadable or not covers.has(book_id):
            # Never kept: the Book's real Cover may come along at this same URL.
            return FileResponse(PLACEHOLDER_COVER, media_type="image/svg+xml", headers={"Cache-Control": "no-store"})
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

    # A Missing Book's Reading Position is kept, and can still be read and saved (a
    # save sent just before its files went away may arrive after the scan).
    def known_book(request: Request, book_id: str) -> None:
        if not store_of(request).is_known(book_id):
            raise HTTPException(status_code=404, detail="No such Book")

    @app.get("/api/books/{book_id}/position")
    def reading_position(book_id: str, request: Request) -> dict:
        known_book(request, book_id)
        stored = store_of(request).position(book_id)
        return {"position": positions.to_api(stored) if stored else None}

    # POST as well as PUT, so navigator.sendBeacon and fetch(..., {keepalive: true}) can
    # save while the window closes. The body is read as JSON whatever its content type:
    # sendBeacon with a string sends text/plain.
    @app.api_route("/api/books/{book_id}/position", methods=["PUT", "POST"], status_code=204)
    async def save_reading_position(book_id: str, request: Request) -> Response:
        position = parse_position(await request.body())
        # The store blocks on SQLite, so keep it off the event loop, as plain-def routes are.
        await run_in_threadpool(known_book, request, book_id)
        await run_in_threadpool(save_position, store_of(request), book_id, position)
        return Response(status_code=204)

    def save_position(store: ReaderStateStore, book_id: str, position: positions.PdfPosition) -> None:
        def stored(joined_at: str | None) -> StoredPosition:
            return position.to_stored(clock(), datetime.fromisoformat(joined_at) if joined_at else None)

        store.save_current_position(book_id, stored)

    @app.get("/api/continue-reading")
    def continue_reading(request: Request) -> dict:
        store = store_of(request)
        entries = []
        for book_id in store.started_books(CONTINUE_READING_LIMIT):
            book, stored = store.book(book_id), store.position(book_id)
            if book and stored:  # both are there unless the Library changed in between
                entries.append(shelf_entry(book) | {"position": positions.to_api(stored)})
        return {"books": entries}

    @app.get("/api/reader-tabs")
    def tab_set(request: Request) -> dict:
        return reader_tabs.to_api(store_of(request).reader_tabs())

    # The whole set at once: the UI saves it on every change. No per-tab route.
    @app.put("/api/reader-tabs", status_code=204)
    def replace_tab_set(tab_set: reader_tabs.TabSet, request: Request) -> Response:
        store = store_of(request)
        unknown = set(tab_set.book_ids) - store.known_book_ids(tab_set.book_ids)
        if unknown:
            raise HTTPException(status_code=422, detail=f"No such Books: {sorted(unknown)}")
        tabs = ReaderTabs(tuple(tab_set.book_ids), tab_set.active)
        store.replace_reader_tabs(tabs, tab_set.writer, tab_set.sequence, positions.timestamp(clock()))
        return Response(status_code=204)

    def parse_position(body: bytes) -> positions.PdfPosition:
        try:
            return positions.PdfPosition.model_validate_json(body.decode("utf-8"))
        except UnicodeDecodeError as error:
            raise HTTPException(status_code=422, detail="The body is not UTF-8 text") from error
        except ValidationError as error:
            raise RequestValidationError(error.errors(include_input=False)) from error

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
        # A new URL once the Book is read, so a placeholder the browser already shows
        # for it gives way to the real Cover.
        "cover_url": f"/api/books/{book.book_id}/cover" + ("" if book.inspected else "?pending"),
        "content_url": f"/api/books/{book.book_id}/content",
        "position_url": f"/api/books/{book.book_id}/position",
    }
