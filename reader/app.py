"""The HTTP app: the Shelf API, Book content, the web UI, and the routes the launcher and
the UI use to look after the server's life (ADR 0003)."""

import asyncio
import dataclasses
import threading
import time
from collections.abc import Callable
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath

from fastapi import FastAPI, HTTPException, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, ValidationError
from starlette.concurrency import run_in_threadpool

from reader import __version__, bookmarks, dictionary, duplicates, moves, positions, reader_tabs, settings
from reader.reading_status import ReadingStatus
from reader.book_facts import BookFacts, book_facts
from reader.inspection import UnreadablePdf
from reader.config import Config
from reader.heartbeat import Heartbeat
from reader.hosts import Hosts
from reader.identity import APP_ID, APP_NAME, READER_HEADER
from reader.library import CANT_OPEN, NOT_FOUND, STOPPING, Library, LibraryUnavailable
from reader.scans import Scans
from reader.shelf import category_counts, narrowed
from reader.store import MoveRecord, ReaderStateStore, ReaderTabs, StoredBook, StoredPosition
from reader.titles import book_name

WEB = Path(__file__).parent / "web"
PLACEHOLDER_COVER = WEB / "placeholder-cover.svg"
CONTINUE_READING_LIMIT = 12
# Only the reader's own pages may use the server: by the names they're addressed to, and
# the Origin of anything that changes something (reader.hosts, ADR 0007).
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}
UNAVAILABLE = {
    NOT_FOUND: "Library drive not found",
    CANT_OPEN: "Couldn't open the Library's reader data",
    STOPPING: "The reader is stopping",
}


def utc_now() -> datetime:
    return datetime.now(UTC)


def create_app(
    config: Config,
    clock: Callable[[], datetime] = utc_now,
    stop: Callable[[], None] | None = None,
    heartbeat_clock: Callable[[], float] = time.monotonic,
    config_path: Path | None = None,
    folder_picker: settings.FolderPicker | None = None,
    background: bool = False,
    dictionary_path: Path = dictionary.DICTIONARY,
) -> FastAPI:
    """`clock` is the time of day, for what the Reader State records with a time (Reading
    Positions, Finished marks, moves). `stop` asks the server running
    the app to shut down cleanly; without it (in process, under tests) the shutdown route
    can't stop anything and no heartbeat is watched for. `heartbeat_clock` measures the
    silence, in seconds. `config_path` is the settings file `config` was read from, where
    Settings saves a new Library Root; without it, Settings can't save anything.
    `folder_picker` opens the system's own folder picker, if there is one. `background`
    starts it in Background Mode (ADR 0007): no heartbeat is watched for, so it runs until
    it's asked to stop. A server started otherwise can be switched into it, never back.
    `dictionary_path` is the Dictionary file (ADR 0008): the one deployed with the app,
    unless a test gives a sample one."""
    mode = {"background": background}  # kept across restarts of the app, as the server's mode

    def stop_unless_background() -> None:
        if not mode["background"]:  # switched while the watch was looking
            stop()

    # Made afresh each time the app starts, so an app can be started again once stopped.
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        library = app.state.library = Library(config, clock)
        heartbeat = app.state.heartbeat = (
            Heartbeat(on_silence=stop_unless_background, clock=heartbeat_clock)
            if stop and not mode["background"]
            else None
        )
        # If the drive is there (a slow one may take a while to answer); if not, a later
        # request tries again.
        await asyncio.to_thread(library.check)
        if heartbeat:
            heartbeat.start()
        yield
        if heartbeat:
            heartbeat.stop()
        await asyncio.to_thread(library.close)  # off the event loop: a Scan may take a moment

    app = FastAPI(title="Local Book Reader", lifespan=lifespan, docs_url=None, redoc_url=None)
    hosts = Hosts.of(config)

    @app.middleware("http")
    async def own_pages_only(request: Request, call_next):
        if not hosts.is_own_host(request.headers.get("host", "")):
            return PlainTextResponse("Invalid host header", status_code=400)
        origin = request.headers.get("origin")
        if request.method not in SAFE_METHODS and origin is not None:
            if not hosts.is_own_origin(origin):
                return JSONResponse({"detail": "Only the reader's own pages may do this"}, status_code=403)
        return await call_next(request)

    @app.exception_handler(LibraryUnavailable)
    def library_unavailable(request: Request, error: LibraryUnavailable) -> JSONResponse:
        return JSONResponse({"detail": UNAVAILABLE[error.reason], "reason": error.reason}, status_code=503)

    @app.exception_handler(dictionary.DictionaryMissing)
    def dictionary_missing(request: Request, error: dictionary.DictionaryMissing) -> JSONResponse:
        detail = "The Dictionary isn't installed. Deploy again to add it."
        return JSONResponse({"detail": detail, "reason": "dictionary_missing"}, status_code=503)

    @app.exception_handler(dictionary.NotAWord)
    def not_a_word(request: Request, error: dictionary.NotAWord) -> JSONResponse:
        detail = f"Type a word of up to {dictionary.LONGEST_WORD} characters to look it up."
        return JSONResponse({"detail": detail}, status_code=422)

    @app.exception_handler(moves.MoveRefused)
    def move_refused(request: Request, error: moves.MoveRefused) -> JSONResponse:
        return JSONResponse({"detail": str(error)}, status_code=409)

    def library_of(request: Request) -> Library:
        return request.app.state.library

    def store_of(request: Request) -> ReaderStateStore:
        return library_of(request).store

    # Never touches the Library or the Reader State, so it works while the drive is away.
    @app.get("/api/dictionary")
    def dictionary_lookup(word: str = "") -> dict:
        return dictionary.look_up(dictionary_path, word)

    @app.get("/api/health")
    def health() -> dict:
        return {"app": APP_ID, "name": APP_NAME, "version": __version__, "background": mode["background"]}

    # Checks again each time: opens the Library once it's there (Retry in the UI), or
    # closes it if its drive has gone.
    @app.get("/api/library")
    def library_status(request: Request) -> dict:
        reason = library_of(request).check()
        return {"available": reason is None, "reason": reason, "library_root": str(config.library_root)}

    # Answers whether the Library is still there, so the page notices a drive unplugged.
    @app.post("/api/heartbeat")
    def heartbeat_route(request: Request) -> dict:
        if request.app.state.heartbeat:
            request.app.state.heartbeat.beat()
        return {"library_available": library_of(request).check() is None}

    @app.post("/api/shutdown", status_code=202)
    def shutdown(request: Request) -> Response:
        only_with_our_header(request, "stop the server")
        if stop is None:
            raise HTTPException(status_code=503, detail="This server can't be stopped from here")
        stop()  # the server finishes this answer, then shuts down cleanly
        return Response(status_code=202)

    # Background Mode (ADR 0007): the launcher's background shortcut, finding the reader
    # already open, asks it to keep running once its windows have gone.
    @app.post("/api/background")
    def switch_to_background(request: Request) -> dict:
        only_with_our_header(request, "switch the server to Background Mode")
        mode["background"] = True
        if request.app.state.heartbeat:
            request.app.state.heartbeat.stop()
            request.app.state.heartbeat = None
        return {"background": True}

    # The Library Root in use, and the one saved for the next start if it's another.
    library_root_setting = settings.LibraryRootSetting(config_path, config.library_root) if config_path else None

    # The folder picker opens on the PC's screen, so it's never offered to another device.
    @app.get("/api/settings")
    def settings_now(request: Request) -> dict:
        saved = library_root_setting.saved() if library_root_setting else config.library_root
        return {
            "library_root": str(config.library_root),
            "saved_library_root": str(saved) if saved != config.library_root else None,
            "can_browse": folder_picker is not None and not hosts.is_remote(request.headers),
            "background": mode["background"],
        }

    @app.get("/api/settings/library-root/check")
    def check_library_root(path: str) -> dict:
        choice = setting().check(path)
        return {"path": str(choice.path), "problem": choice.problem, "warning": choice.warning}

    @app.post("/api/settings/library-root")
    def save_library_root(chosen: ChosenFolder, request: Request) -> dict:
        only_with_our_header(request, "change the settings")
        try:
            setting().save(chosen.path)
        except settings.SettingRefused as refused:
            raise HTTPException(status_code=400, detail=str(refused))
        return settings_now(request)

    # Waits while the picker is open.
    @app.post("/api/settings/browse")
    def browse(request: Request) -> dict:
        only_with_our_header(request, "open the folder picker")
        if folder_picker is None:
            raise HTTPException(status_code=404, detail="There's no folder picker here")
        if hosts.is_remote(request.headers):
            raise HTTPException(
                status_code=403,
                detail="The folder picker opens on the PC's screen, so it isn't offered on another device. "
                "Paste the folder's path instead.",
            )
        chosen = folder_picker.choose_folder()
        return {"path": str(chosen) if chosen else None}

    def setting() -> settings.LibraryRootSetting:
        if library_root_setting is None:
            raise HTTPException(status_code=503, detail="This reader doesn't know where its settings are")
        return library_root_setting

    # Optionally narrowed to one Category, and to Books matching a search term. The total
    # is the whole Shelf's, so the page can say "12 of 179 Books".
    @app.get("/api/books")
    def shelf(
        request: Request, category: str | None = None, search: str | None = None, status: ReadingStatus | None = None
    ) -> dict:
        everything = store_of(request).books_with_files()
        books = [shelf_entry(book) for book in narrowed(everything, category, search, status)]
        books.sort(key=lambda book: (book["title"].casefold(), book["book_id"]))
        return {"books": books, "total": len(everything)}

    @app.get("/api/categories")
    def shelf_categories(request: Request) -> dict:
        books = store_of(request).books_with_files()
        counted = [{"name": name, "count": count} for name, count in category_counts(books)]
        return {"categories": counted, "total": len(books)}

    @app.get("/api/scan-status")
    def scan_status(request: Request) -> dict:
        return library_of(request).scans.status()

    # Starts nothing if a scan is running already: that one's result is what to wait for.
    @app.post("/api/rescan", status_code=202)
    def rescan(request: Request) -> dict:
        scans: Scans = library_of(request).scans
        started = scans.start()
        return {"started": started, **scans.status()}

    @app.get("/api/books/{book_id}/cover")
    def cover(book_id: str, request: Request) -> FileResponse:
        book = store_of(request).book(book_id)
        if book is None:
            raise HTTPException(status_code=404, detail="No such Book")
        covers = library_of(request).covers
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

        store.save_current_position(book_id, stored, moved=position.moved)

    # Finished is set by hand only: PUT marks the Book Finished and DELETE clears the mark.
    # Each, and GET, says what the Book's Reading Status is now. All three act on the Book
    # that stands for this one now, as a Reader Tab may still show a Book whose file was
    # replaced in place.
    @app.get("/api/books/{book_id}/finished")
    def finished_mark(book_id: str, request: Request) -> dict:
        known_book(request, book_id)
        return {"reading_status": store_of(request).current_reading_status(book_id)}

    @app.api_route("/api/books/{book_id}/finished", methods=["PUT", "DELETE"])
    def mark_finished(book_id: str, request: Request) -> dict:
        known_book(request, book_id)
        finished = request.method == "PUT"
        status = store_of(request).mark_current_finished(book_id, finished, positions.timestamp(clock()))
        return {"reading_status": status}

    # A Reader Tab may still show a Book whose file was replaced in place: both act on the
    # Book that stands for this one now.
    @app.get("/api/books/{book_id}/bookmarks")
    def book_bookmarks(book_id: str, request: Request) -> dict:
        known_book(request, book_id)
        return {"bookmarks": [bookmarks.to_api(saved) for saved in store_of(request).bookmarks(book_id)]}

    @app.post("/api/books/{book_id}/bookmarks", status_code=201)
    def add_bookmark(book_id: str, new: bookmarks.NewBookmark, request: Request) -> dict:
        known_book(request, book_id)
        added = store_of(request).add_bookmark(book_id, new.to_stored(clock()))
        return {"bookmark": bookmarks.to_api(added)}

    @app.put("/api/books/{book_id}/bookmarks/{bookmark_id}")
    def edit_bookmark(book_id: str, bookmark_id: int, edit: bookmarks.BookmarkEdit, request: Request) -> dict:
        known_book(request, book_id)
        now = clock()
        edited = store_of(request).edit_bookmark(book_id, bookmark_id, lambda stored: edit.applied_to(stored, now))
        if edited is None:
            raise HTTPException(status_code=404, detail="No such Bookmark")
        return {"bookmark": bookmarks.to_api(edited)}

    @app.delete("/api/books/{book_id}/bookmarks/{bookmark_id}", status_code=204)
    def delete_bookmark(book_id: str, bookmark_id: int, request: Request) -> None:
        known_book(request, book_id)
        if not store_of(request).delete_bookmark(book_id, bookmark_id):
            raise HTTPException(status_code=404, detail="No such Bookmark")

    @app.get("/api/continue-reading")
    def continue_reading(request: Request) -> dict:
        store = store_of(request)
        entries = []
        for book_id in store.started_books(CONTINUE_READING_LIMIT):
            book, stored = store.book(book_id), store.position(book_id)
            if book and stored:  # both are there unless the Library changed in between
                entries.append(shelf_entry(book) | {"position": positions.to_api(stored)})
        return {"books": entries}

    # Books sharing a Title and Author, to compare and tidy up (#23).
    @app.get("/api/duplicates")
    def duplicate_sets(request: Request) -> dict:
        found = duplicates.duplicate_sets(store_of(request).books_with_files())
        return {
            "sets": [
                {"title": name.title, "author": name.author, "books": [shelf_entry(book) for book in members]}
                for name, members in found
            ]
        }

    # Worked out when asked for, then kept for as long as the server runs: a Book ID is
    # derived from content, so its facts never change.
    # A large Book's facts take a while: a second request for them waits for the first.
    known_facts: dict[str, BookFacts | None] = {}  # None: unreadable
    working_out: dict[str, threading.Lock] = {}
    working_out_lock = threading.Lock()

    def facts_of(request: Request, book_id: str) -> BookFacts | None:
        if book_id not in known_facts:
            with working_out_lock:
                lock = working_out.setdefault(book_id, threading.Lock())
            with lock:
                if book_id not in known_facts:
                    known_facts[book_id] = read_facts(store_of(request).rel_paths_of(book_id))
        return known_facts[book_id]

    def read_facts(rel_paths: list[str]) -> BookFacts | None:
        for rel_path in rel_paths:
            try:
                return book_facts(config.library_root / rel_path)
            except OSError:
                continue  # gone or locked just now: try another Book File
            except UnreadablePdf:
                return None
        raise HTTPException(status_code=404, detail="No such Book")

    @app.get("/api/duplicates/suggestion")
    def suggestion(request: Request, book_id: list[str] = Query()) -> dict:
        keep, reason = duplicates.suggest({each: facts_of(request, each) for each in book_id})
        return {"keep": keep, "reason": reason}

    @app.get("/api/books/{book_id}/facts")
    def facts(book_id: str, request: Request) -> dict:
        found = facts_of(request, book_id)
        if found is None:
            return {"unreadable": True} | {field: None for field in BookFacts.__dataclass_fields__}
        return {"unreadable": False} | dataclasses.asdict(found)

    # Moving the unwanted copy of a set to the Duplicates folder (ADR 0006). The page is
    # offered the kept copy's Reading Position to carry over, and only carries it if asked.
    def in_a_set(store: ReaderStateStore, book_id: str) -> None:
        if not duplicates.set_of(store.books_with_files(), book_id):
            raise moves.MoveRefused("That Book shares its Title and Author with no other Book, so nothing was moved.")

    @app.get("/api/books/{book_id}/set-aside")
    def set_aside_plan(book_id: str, request: Request) -> dict:
        store = store_of(request)
        in_a_set(store, book_id)
        planned = moves.plan(config, store, book_id, moves.DUPLICATES)
        kept = duplicates.carry_over_target(store, book_id)
        place = store.position(book_id)
        return {
            "moves": [{"from": move.source, "to": move.target} for move in planned],
            # A typed Locator, as Reading Positions are everywhere (ADR 0005).
            "carry_over": {"book_id": kept, "locator": positions.to_api(place)["locator"]} if kept and place else None,
        }

    @app.post("/api/books/{book_id}/set-aside")
    def set_aside(book_id: str, confirmed: ConfirmedSetAside, request: Request) -> dict:
        library = library_of(request)
        in_a_set(library.store, book_id)
        if confirmed.carry_over_to is not None and confirmed.carry_over_to != duplicates.carry_over_target(
            library.store, book_id
        ):
            raise moves.MoveRefused("Your place can't be carried over to that copy, so nothing was moved.")
        record = moves.move_out(
            config, library.store, library.scans, book_id, moves.DUPLICATES, confirmed.sources, positions.timestamp(clock())
        )
        carried = confirmed.carry_over_to is not None and duplicates.carry_place_over(
            library.store, book_id, confirmed.carry_over_to, f"carried-over-{record.action_id}"
        )
        return {"move": move_entry(record), "carried_over": carried}

    # Deleting a Book moves its Book Files to the Library Root's Deleted folder (ADR 0006).
    # The page asks where they would go, shows that, and confirms with the same files.
    @app.get("/api/books/{book_id}/deletion")
    def deletion(book_id: str, request: Request) -> dict:
        planned = moves.plan(config, store_of(request), book_id, moves.DELETED)
        return {"moves": [{"from": move.source, "to": move.target} for move in planned]}

    @app.post("/api/books/{book_id}/delete")
    def delete_book(book_id: str, confirmed: ConfirmedMove, request: Request) -> dict:
        library = library_of(request)
        record = moves.move_out(
            config, library.store, library.scans, book_id, moves.DELETED, confirmed.sources, positions.timestamp(clock())
        )
        return {"move": move_entry(record)}

    # Moves that can still be undone: their Book Files are where they were moved to.
    @app.get("/api/moves")
    def moved_books(request: Request) -> dict:
        return {"moves": [move_entry(record) for record in moves.undoable(config, store_of(request))]}

    @app.post("/api/moves/{action_id}/undo")
    def undo_move(action_id: int, request: Request) -> dict:
        library = library_of(request)
        now = positions.timestamp(clock())
        return {"move": move_entry(moves.undo(config, library.store, library.scans, action_id, now))}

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


class ChosenFolder(BaseModel):
    path: str  # as pasted or picked


class ConfirmedMove(BaseModel):
    sources: list[str] = Field(alias="from")  # the Book Files the page showed


class ConfirmedSetAside(ConfirmedMove):
    carry_over_to: str | None = None  # the kept Book, to carry the Reading Position over to


def only_with_our_header(request: Request, action: str) -> None:
    """A page elsewhere can't send this header without the browser asking the server
    first, which it never agrees to; the reader's own page and launcher send it."""
    if request.headers.get(READER_HEADER) is None:
        raise HTTPException(status_code=403, detail=f"Send the {READER_HEADER} header to {action}")


def move_entry(record: MoveRecord) -> dict:
    name = book_name(record.files[0].source)
    return {
        "action_id": record.action_id,
        "book_id": record.book_id,
        "title": name.title,
        "author": name.author,
        "folder": record.folder,
        "moved_at": record.moved_at,
        "moves": [{"from": file.source, "to": file.target} for file in record.files],
    }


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
        "reading_status": book.reading_status,
        "modified_at": positions.timestamp(datetime.fromtimestamp(book.modified_ns / 1e9, UTC)),
    }
