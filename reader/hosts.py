"""Which requests the reader answers, and which of them come from another device (ADR 0007).

The server listens on 127.0.0.1 only. Requests reach it from its own window, at
`http://127.0.0.1:<port>`, and, for Remote Access, through `tailscale serve` on the same
PC, from a name listed in `allowed_hosts` (`https://pc.tailnet.ts.net`).

- **Hosts:** a request must be addressed to one of the reader's own names at its port, or
  to an allowed host at that host's port. A page elsewhere that points its own name at
  127.0.0.1 (DNS rebinding) still sends its own name, so it's refused.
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

from reader.config import LOCAL_NAMES, AllowedHost, Config

DEFAULT_PORTS = {"http": 80, "https": 443}
Address = tuple[str, str, int]  # scheme, name, port


@dataclass(frozen=True)
class Hosts:
    port: int  # the reader's own
    allowed: tuple[AllowedHost, ...]

    @classmethod
    def of(cls, config: Config) -> "Hosts":
        return cls(config.port, config.allowed_hosts)

    def is_own_host(self, host: str) -> bool:
        """Whether a Host header addresses the reader: over HTTP at one of its own names,
        or over HTTPS (through Serve) at an allowed host. A Host without a port is at the
        default one for that scheme."""
        own = self._own()
        return any(_address(f"{scheme}://{host}") in own for scheme in DEFAULT_PORTS)

    def is_own_origin(self, origin: str) -> bool:
        return _address(origin) in self._own()

    def is_remote(self, headers: Mapping[str, str]) -> bool:
        """Whether the request came through an allowed host, from another device."""
        forwarded = headers.get("x-forwarded-host", "").split(",")[0].strip()
        named = [_address(f"https://{host}") for host in (headers.get("host", ""), forwarded)]
        if (origin := _address(headers.get("origin", ""))) and origin[0] == "https":
            named.append(origin)
        remote_names = {allowed.name for allowed in self.allowed}
        return any(address and address[1] in remote_names for address in named)

    def _own(self) -> set[Address]:
        own = {("http", name, self.port) for name in LOCAL_NAMES}
        return own | {("https", allowed.name, allowed.port) for allowed in self.allowed}


def _address(origin: str) -> Address | None:
    """An origin's scheme, name and port, with the scheme's default port filled in; None
    for anything that isn't an http(s) origin (such as "null")."""
    parts = urlsplit(origin)
    try:
        port = parts.port
    except ValueError:
        return None
    if parts.scheme not in DEFAULT_PORTS or not parts.hostname or parts.path or parts.query or parts.fragment:
        return None
    if parts.username is not None or parts.password is not None:
        return None
    return parts.scheme, parts.hostname, port or DEFAULT_PORTS[parts.scheme]
