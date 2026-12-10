"""Client asyncio pour l'API Satellite de Bitfocus Companion (abonnements de boutons).

Aucune dépendance Home Assistant ici : le client est testable seul.
Protocole : https://companion.free/for-developers/Satellite-API
Abonnements (ADD-SUB / SUB-STATE / SUB-PRESS) : API >= 1.10 (Companion >= 4.3).
"""

from __future__ import annotations

import asyncio
import base64
import io
import logging
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timezone

_LOGGER = logging.getLogger(__name__)

MIN_API = (1, 10, 0)
PING_INTERVAL = 2.0
READ_TIMEOUT = 15.0
STREAM_LIMIT = 4 * 1024 * 1024  # les lignes KEY/SUB-STATE contiennent un bitmap base64

_ARG_RE = re.compile(r'([A-Za-z_]+)=("(?:[^"\\]|\\.)*"|\S*)')


def parse_line(line: str) -> tuple[str, list[str], dict[str, str]]:
    """Découpe une ligne en (commande, mots isolés, arguments clé=valeur)."""
    cmd, _, rest = line.partition(" ")
    args: dict[str, str] = {}
    for m in _ARG_RE.finditer(rest):
        val = m.group(2)
        if len(val) >= 2 and val[0] == '"' and val[-1] == '"':
            val = val[1:-1].replace('\\"', '"').replace("\\\\", "\\")
        args[m.group(1).upper()] = val
    words = [w for w in _ARG_RE.sub("", rest).split() if w]
    return cmd.upper(), words, args


def parse_version(value: str | None) -> tuple[int, ...]:
    if not value:
        return (0,)
    core = value.split("-")[0].split("+")[0]
    try:
        return tuple(int(p) for p in core.split("."))
    except ValueError:
        return (0,)


def _bool(value: str | None) -> bool:
    return (value or "").lower() in ("1", "true")


@dataclass
class KeyState:
    """Dernier état connu d'un bouton Companion."""

    bitmap: bytes | None = None
    bitmap_format: str = "png"  # "png" ou "rgb"
    color: str | None = None
    text_color: str | None = None
    text: str | None = None
    font_size: str | None = None
    pressed: bool = False
    updated: datetime | None = None
    _png_cache: bytes | None = field(default=None, repr=False)

    def png(self) -> bytes | None:
        """Renvoie le bitmap en PNG (conversion depuis RGB brut si besoin)."""
        if self.bitmap is None:
            return None
        if self.bitmap_format == "png":
            return self.bitmap
        if self._png_cache is None:
            from PIL import Image  # import tardif : seulement en repli RGB

            side = int(round((len(self.bitmap) / 3) ** 0.5))
            img = Image.frombytes("RGB", (side, side), self.bitmap[: side * side * 3])
            buf = io.BytesIO()
            img.save(buf, format="PNG")
            self._png_cache = buf.getvalue()
        return self._png_cache


class SatelliteClient:
    """Connexion persistante à Companion, avec reconnexion automatique."""

    def __init__(
        self,
        host: str,
        port: int,
        locations: list[str],
        bitmap_size: int,
        on_state: Callable[[str], None],
        on_connection: Callable[[bool], None],
    ) -> None:
        self.host = host
        self.port = port
        self.locations = list(locations)
        self.bitmap_size = bitmap_size
        self._on_state = on_state
        self._on_connection = on_connection

        self.states: dict[str, KeyState] = {loc: KeyState() for loc in self.locations}
        self.connected = False
        self.companion_version: str | None = None
        self.api_version: tuple[int, ...] = (0,)
        self.last_error: str | None = None

        self._writer: asyncio.StreamWriter | None = None
        self._task: asyncio.Task | None = None
        self._stopping = False
        self._write_lock = asyncio.Lock()

    # --- cycle de vie -----------------------------------------------------

    def start(self, create_task: Callable[..., asyncio.Task] | None = None) -> None:
        coro = self._run()
        self._task = create_task(coro) if create_task else asyncio.create_task(coro)

    async def stop(self) -> None:
        self._stopping = True
        if self._writer is not None:
            try:
                await self._send("QUIT")
            except Exception:  # noqa: BLE001
                pass
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except (asyncio.CancelledError, Exception):  # noqa: BLE001
                pass
        await self._close()

    async def _run(self) -> None:
        backoff = 1.0
        while not self._stopping:
            try:
                reader, writer = await asyncio.wait_for(
                    asyncio.open_connection(self.host, self.port, limit=STREAM_LIMIT), 10
                )
                self._writer = writer
                backoff = 1.0
                await self._session(reader)
            except asyncio.CancelledError:
                raise
            except (OSError, asyncio.TimeoutError, ConnectionError, ValueError) as err:
                if self.last_error != str(err):
                    _LOGGER.warning("Companion %s:%s : %s", self.host, self.port, err)
                self.last_error = str(err)
            finally:
                self._set_connected(False)
                await self._close()
            if self._stopping:
                break
            await asyncio.sleep(backoff)
            backoff = min(backoff * 2, 30.0)

    async def _session(self, reader: asyncio.StreamReader) -> None:
        pinger = asyncio.ensure_future(self._pinger())
        try:
            while True:
                raw = await asyncio.wait_for(reader.readline(), READ_TIMEOUT)
                if not raw:
                    raise ConnectionError("connexion fermée par Companion")
                line = raw.decode("utf-8", errors="replace").strip()
                if line:
                    await self._handle(line)
        finally:
            pinger.cancel()

    async def _pinger(self) -> None:
        while True:
            await asyncio.sleep(PING_INTERVAL)
            await self._send("PING ha")

    async def _close(self) -> None:
        writer, self._writer = self._writer, None
        if writer is not None:
            writer.close()
            try:
                await writer.wait_closed()
            except Exception:  # noqa: BLE001
                pass

    async def _send(self, line: str) -> None:
        if self._writer is None:
            raise ConnectionError("non connecté")
        async with self._write_lock:
            self._writer.write((line + "\n").encode())
            await self._writer.drain()

    def _set_connected(self, value: bool) -> None:
        if self.connected != value:
            self.connected = value
            self._on_connection(value)

    # --- protocole --------------------------------------------------------

    async def _handle(self, line: str) -> None:
        cmd, words, args = parse_line(line)

        if cmd == "PING":
            await self._send("PONG " + line[5:])
        elif cmd == "PONG":
            pass
        elif cmd == "BEGIN":
            self.companion_version = args.get("COMPANIONVERSION")
            self.api_version = parse_version(args.get("APIVERSION"))
            if self.api_version < MIN_API:
                raise ValueError(
                    f"API Satellite {args.get('APIVERSION')} trop ancienne : "
                    "les abonnements demandent Companion >= 4.3 (API >= 1.10)"
                )
        elif cmd == "CAPS":
            if not _bool(args.get("SUBSCRIPTIONS")):
                raise ValueError("Companion n'annonce pas SUBSCRIPTIONS dans CAPS")
            formats = (args.get("BITMAP_FORMATS") or "rgb").split(",")
            fmt = "png" if "png" in formats else "rgb"
            for loc in self.locations:
                self.states[loc].bitmap_format = fmt
                parts = [
                    "ADD-SUB",
                    f"SUBID={loc}",
                    f"LOCATION={loc}",
                    f"BITMAP={self.bitmap_size}",
                    "COLORS=hex",
                    "TEXT=true",
                    "TEXT_STYLE=true",
                ]
                if fmt == "png":
                    parts.append("BITMAP_FORMAT=png")
                await self._send(" ".join(parts))
            self.last_error = None
            self._set_connected(True)
            _LOGGER.info(
                "Connecté à Companion %s (API %s), %d boutons suivis, format %s",
                self.companion_version,
                ".".join(map(str, self.api_version)),
                len(self.locations),
                fmt,
            )
        elif cmd == "SUB-STATE":
            self._apply_state(args)
        elif "ERROR" in words:
            _LOGGER.warning("Companion a répondu : %s", line[:300])

    def _apply_state(self, args: dict[str, str]) -> None:
        loc = args.get("SUBID")
        state = self.states.get(loc or "")
        if state is None:
            return
        bitmap = args.get("BITMAP")
        if bitmap:
            if bitmap.startswith("data:"):
                state.bitmap_format = "png" if "image/png" in bitmap[:30] else state.bitmap_format
                bitmap = bitmap.split(",", 1)[1]
            state.bitmap = base64.b64decode(bitmap)
            state._png_cache = None
        if "COLOR" in args:
            state.color = args["COLOR"]
        if "TEXTCOLOR" in args:
            state.text_color = args["TEXTCOLOR"]
        if "TEXT" in args:
            try:
                state.text = base64.b64decode(args["TEXT"]).decode("utf-8", errors="replace")
            except ValueError:
                state.text = args["TEXT"]
        if "FONT_SIZE" in args:
            state.font_size = args["FONT_SIZE"]
        if "PRESSED" in args:
            state.pressed = _bool(args["PRESSED"])
        state.updated = datetime.now(timezone.utc)
        self._on_state(loc)

    # --- actions ----------------------------------------------------------

    async def press(self, location: str, hold: float = 0.05) -> None:
        """Appui court : down puis up, comme une touche physique."""
        await self._send(f"SUB-PRESS SUBID={location} PRESSED=true")
        await asyncio.sleep(hold)
        await self._send(f"SUB-PRESS SUBID={location} PRESSED=false")

    async def set_pressed(self, location: str, pressed: bool) -> None:
        await self._send(f"SUB-PRESS SUBID={location} PRESSED={'true' if pressed else 'false'}")


async def probe(host: str, port: int, timeout: float = 5.0) -> tuple[str | None, str | None]:
    """Vérifie la connexion et renvoie (CompanionVersion, ApiVersion)."""
    reader, writer = await asyncio.wait_for(
        asyncio.open_connection(host, port, limit=STREAM_LIMIT), timeout
    )
    try:
        raw = await asyncio.wait_for(reader.readline(), timeout)
        cmd, _, args = parse_line(raw.decode("utf-8", errors="replace").strip())
        if cmd != "BEGIN":
            raise ValueError("réponse inattendue")
        return args.get("COMPANIONVERSION"), args.get("APIVERSION")
    finally:
        writer.write(b"QUIT\n")
        writer.close()
        try:
            await writer.wait_closed()
        except Exception:  # noqa: BLE001
            pass
