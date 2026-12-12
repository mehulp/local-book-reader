"""Which requests the reader answers, and which of them come from another device (ADR 0007).

The server listens on 127.0.0.1 only. Requests reach it from its own window, at
`http://127.0.0.1:<port>`, and, for Remote Access, through `tailscale serve` on the same
PC, from a name listed in `allowed_hosts` (`https://pc.tailnet.ts.net`).

- **Names:** a request must be addressed to one of the reader's own names, or an allowed
  host. A page elsewhere that points its own name at 127.0.0.1 (DNS rebinding) still sends
  its own name, so it's refused.
- **Origins:** anything a browser sends that changes something carries its page's Origin,
  which must be one of the reader's own pages: its window's, or `https://` and an allowed
  host. These are listed outright rather than compared with the Host, so the check holds
  whether Serve passes the browser's Host through or rewrites it.
- **Remote:** a request that names an allowed host, in its Host, its X-Forwarded-Host (if
  Serve rewrites the Host) or its Origin, comes from another device. Being taken for one
  only takes something away (the folder picker), so none of these needs trusting further.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from urllib.parse import urlsplit

from reader.config import LOCAL_NAMES, Config

DEFAULT_PORTS = {"http": 80, "https": 443}


@dataclass(frozen=True)
class Hosts:
    port: int  # the reader's own
    allowed: tuple[str, ...]  # `allowed_hosts`, each a name with perhaps ":port"

    @classmethod
    def of(cls, config: Config) -> "Hosts":
        return cls(config.port, config.allowed_hosts)

    def names(self) -> list[str]:
        """The names a request may be addressed to, without ports."""
        return [*LOCAL_NAMES, *self._remote_names()]

    def is_own_origin(self, origin: str) -> bool:
        own = {("http", name, self.port) for name in LOCAL_NAMES}
        own |= {_address(f"https://{entry}") for entry in self.allowed}
        return _address(origin) in own

    def is_remote(self, headers: Mapping[str, str]) -> bool:
        """Whether the request came through an allowed host, from another device."""
        forwarded = headers.get("x-forwarded-host", "").split(",")[0]
        named = [_name(headers.get("host", "")), _name(forwarded.strip())]
        if (origin := _address(headers.get("origin", ""))) and origin[0] == "https":
            named.append(origin[1])
        return any(name in self._remote_names() for name in named)

    def _remote_names(self) -> list[str]:
        return [_name(entry) for entry in self.allowed]


def _address(origin: str) -> tuple[str, str, int] | None:
    """An origin's scheme, name and port, with the scheme's default port filled in; None
    for anything that isn't an http(s) origin (such as "null")."""
    parts = urlsplit(origin)
    try:
        port = parts.port
    except ValueError:
        return None
    if parts.scheme not in DEFAULT_PORTS or not parts.hostname or parts.path or parts.query or parts.fragment:
        return None
    return parts.scheme, parts.hostname, port or DEFAULT_PORTS[parts.scheme]


def _name(host: str) -> str:
    """A Host header's name, without its port."""
    return host.rsplit(":", 1)[0].lower() if host.count(":") == 1 else host.lower()
