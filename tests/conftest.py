from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from reader.app import create_app
from reader.config import Config
from tests.library import SampleLibrary


@pytest.fixture
def library(tmp_path: Path) -> SampleLibrary:
    return SampleLibrary(tmp_path / "Pdf books")


@pytest.fixture
def config(library: SampleLibrary) -> Config:
    return Config(library_root=library.root)


@pytest.fixture
def start_app(config: Config) -> Iterator[Callable[[], TestClient]]:
    """Start the app in process against the sample Library. Build the Library first:
    the scan runs when the app starts."""
    clients: list[TestClient] = []

    def start() -> TestClient:
        client = TestClient(create_app(config))
        client.__enter__()
        clients.append(client)
        return client

    yield start
    for client in clients:
        client.__exit__(None, None, None)
