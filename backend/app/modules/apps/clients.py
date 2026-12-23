"""Which program asks to be let in (ADR-078). Nobody registers with us beforehand: a program names
the address of a page about itself, or, the older way, tells us its name and where it lives. In
both cases a name proves nothing, so the page of consent shows where the key will go."""

from __future__ import annotations

import base64
import binascii
import json
import re
from dataclasses import dataclass
from urllib.parse import urlsplit

import httpx
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.core.errors import BadRequest
from app.servers.names import PublicOnly

REGISTERED = "cpc_"  # how the number of a program starts that registered itself
MOST_BYTES, TIMEOUT_S = 32_000, 5.0
LOOPBACK = frozenset({"localhost", "127.0.0.1", "::1"})
# what a browser would run or open by itself instead of handing it to a program
_NEVER = frozenset(
    {"http", "javascript", "data", "vbscript", "file", "blob", "about", "view-source"}
)
_SCHEME = re.compile(r"[a-z][a-z0-9+.-]{1,40}")


class About(BaseModel):
    """What a program says about itself. Whatever else it says is of no use to us."""

    model_config = ConfigDict(extra="ignore")

    client_name: str = Field("An app without a name", min_length=1, max_length=200)
    redirect_uris: list[str] = Field(min_length=1, max_length=20)
    client_id: str | None = None


@dataclass(frozen=True)
class Client:
    id: str
    name: str
    host: str | None  # whose page says so; None: the program itself, and nobody else
    redirect_uris: tuple[str, ...]


# ───────────────────────── where a person may be sent back to ─────────────────────────
def is_place(uri: str) -> bool:
    """A page over HTTPS, a program on the same computer, or one a phone or computer knows by a
    scheme of its own."""
    if len(uri) > 1000 or not uri.isprintable() or " " in uri:
        return False
    try:
        parts = urlsplit(uri)
        port = parts.port
    except ValueError:
        return False
    if parts.fragment or parts.username or parts.password or port == 0:
        return False
    if parts.scheme == "https":
        return bool(parts.hostname)
    if parts.scheme == "http":
        return parts.hostname in LOOPBACK
    return bool(_SCHEME.fullmatch(parts.scheme)) and parts.scheme not in _NEVER


def _same_place(wanted: str, known: str) -> bool:
    """Exactly, but for the port of a program on the same computer: it takes a free one each time
    (RFC 8252, 7.3)."""
    if wanted == known:
        return True
    a, b = urlsplit(wanted), urlsplit(known)
    return (
        a.scheme == b.scheme == "http"
        and a.hostname == b.hostname
        and a.hostname in LOOPBACK
        and (a.path, a.query) == (b.path, b.query)
    )


def goes_to(uri: str) -> str:
    """Where the key goes, for a person to judge."""
    parts = urlsplit(uri)
    if parts.scheme == "https":
        return parts.hostname or ""
    return "this computer"


# ───────────────────────── who it is ─────────────────────────
def register(about: About) -> Client:
    """What a program says goes into its number, so there is nothing to store and nothing that
    anybody could fill up. Somebody who makes up a number has registered, no more."""
    if not all(map(is_place, about.redirect_uris)):
        raise BadRequest("An address to return to has to be HTTPS or on the same computer.")
    name = _clean(about.client_name)
    said = json.dumps([name, about.redirect_uris], ensure_ascii=False, separators=(",", ":"))
    number = REGISTERED + base64.urlsafe_b64encode(said.encode()).decode().rstrip("=")
    if len(number) > 2000:
        raise BadRequest("That is too many addresses to return to.")
    return Client(number, name, None, tuple(about.redirect_uris))


def find(client_id: str, transport: httpx.BaseTransport | None = None) -> Client:
    if client_id.startswith(REGISTERED):
        return _registered(client_id)
    return _by_its_page(client_id, transport)


def _registered(client_id: str) -> Client:
    text = client_id.removeprefix(REGISTERED)
    try:
        name, uris = json.loads(base64.urlsafe_b64decode(text + "=" * (-len(text) % 4)))
        about = About(client_name=name, redirect_uris=uris)
    except (ValueError, TypeError, binascii.Error, ValidationError):
        raise BadRequest("This app is not known. Connect it again from the app.") from None
    client = register(about)
    return Client(client_id, client.name, None, client.redirect_uris)


def _by_its_page(client_id: str, transport: httpx.BaseTransport | None) -> Client:
    """The app's page about itself (OAuth Client ID Metadata Document). It is opened like every
    address a stranger gives us: public ones only, no other place it might lead to, not much."""
    parts = urlsplit(client_id) if len(client_id) <= 500 and client_id.isprintable() else None
    dots = {".", ".."} & set(parts.path.split("/")) if parts else True
    if (
        parts is None
        or parts.scheme != "https"
        or not parts.hostname
        or parts.path in ("", "/")
        or parts.fragment
        or parts.username
        or dots
    ):
        raise BadRequest("This app is not known. Connect it again from the app.")
    unread = BadRequest(f"The page of the app at {parts.hostname} could not be read.")
    try:
        with (
            httpx.Client(timeout=TIMEOUT_S, transport=transport or PublicOnly()) as http,
            http.stream("GET", client_id, headers={"Accept": "application/json"}) as answer,
        ):
            if answer.status_code != 200:
                raise unread
            body = b""
            for chunk in answer.iter_bytes():
                body += chunk
                if len(body) > MOST_BYTES:
                    raise unread
        about = About.model_validate_json(body)
    except (httpx.HTTPError, ValidationError) as exc:
        raise unread from exc
    if about.client_id != client_id:
        raise BadRequest(f"The page of the app at {parts.hostname} is about another app.")
    places = tuple(uri for uri in about.redirect_uris if is_place(uri))
    return Client(client_id, _clean(about.client_name), parts.hostname, places)


def _clean(name: str) -> str:
    """One line of ordinary characters: it stands on our page."""
    text = " ".join("".join(c if c.isprintable() else " " for c in name).split())
    return text[:60] or "An app without a name"


def place_of(client: Client, redirect_uri: str) -> str:
    """The address to return to, only if the app named it before."""
    if is_place(redirect_uri) and any(_same_place(redirect_uri, k) for k in client.redirect_uris):
        return redirect_uri
    raise BadRequest("The app wants to return to an address it did not name before.")
