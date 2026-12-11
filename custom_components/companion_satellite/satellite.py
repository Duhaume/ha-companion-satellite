"""Client asyncio : Home Assistant se déclare comme une surface Satellite dans Companion.

Aucune dépendance Home Assistant ici : le client est testable seul.
Protocole : https://companion.free/for-developers/Satellite-API

HA s'enregistre avec ADD-DEVICE comme un Stream Deck virtuel de N lignes × M colonnes.
Il apparaît dans l'onglet Surfaces de Companion, suit le système de pages
(page choisie dans Companion, touches page +/- fonctionnelles) et reçoit
le rendu de chaque touche via KEY-STATE. Les appuis remontent par KEY-PRESS.
Fonctionne avec toutes les versions de l'API Satellite (Companion 2.2+).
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

PING_INTERVAL = 2.0
READ_TIMEOUT = 15.0
STREAM_LIMIT = 8 * 1024 * 1024  # une ligne KEY-STATE contient un bitmap base64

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


def _quote(value: str) -> str:
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


@dataclass
class KeyState:
    """Dernier état connu d'une touche de la surface."""

    bitmap: bytes | None = None
    bitmap_format: str = "rgb"  # "png" ou "rgb"
    color: str | None = None
    text_color: str | None = None
    text: str | None = None
    pressed: bool = False
    location: str | None = None  # page/ligne/colonne côté Companion (API >= 1.10)
    key_type: str | None = None  # BUTTON, PAGEUP, PAGEDOWN, PAGENUM
    updated: datetime | None = None
    _png_cache: bytes | None = field(default=None, repr=False)

    def clear(self) -> None:
        self.bitmap = None
        self.color = self.text_color = self.text = self.location = self.key_type = None
        self.pressed = False
        self._png_cache = None
        self.updated = datetime.now(timezone.utc)

    def png(self) -> bytes | None:
        """Renvoie le rendu en PNG (touche noire si rien reçu)."""
        if self.bitmap is not None and self.bitmap_format == "png":
            return self.bitmap
        if self._png_cache is None:
            from PIL import Image

            if self.bitmap:
                side = int(round((len(self.bitmap) / 3) ** 0.5))
                img = Image.frombytes("RGB", (side, side), self.bitmap[: side * side * 3])
            else:
                img = Image.new("RGB", (72, 72), (0, 0, 0))
            buf = io.BytesIO()
            img.save(buf, format="PNG")
            self._png_cache = buf.getvalue()
        return self._png_cache


class SatelliteClient:
    """Surface Satellite persistante, avec reconnexion automatique."""

    def __init__(
        self,
        host: str,
        port: int,
        device_id: str,
        product_name: str,
        rows: int,
        columns: int,
        bitmap_size: int,
        on_state: Callable[[int], None],
        on_connection: Callable[[bool], None],
    ) -> None:
        self.host = host
        self.port = port
        self.device_id = device_id
        self.product_name = product_name
        self.rows = rows
        self.columns = columns
        self.bitmap_size = bitmap_size
        self._on_state = on_state
        self._on_connection = on_connection

        self.states: dict[int, KeyState] = {k: KeyState() for k in range(rows * columns)}
        self.connected = False
        self.companion_version: str | None = None
        self.api_version: tuple[int, ...] = (0,)
        self.last_error: str | None = None

        self._writer: asyncio.StreamWriter | None = None
        self._task: asyncio.Task | None = None
        self._stopping = False
        self._device_sent = False
        self._write_lock = asyncio.Lock()

    @property
    def key_count(self) -> int:
        return self.rows * self.columns

    # --- cycle de vie -----------------------------------------------------

    def start(self, create_task: Callable[..., asyncio.Task] | None = None) -> None:
        coro = self._run()
        self._task = create_task(coro) if create_task else asyncio.create_task(coro)

    async def stop(self) -> None:
        self._stopping = True
        if self._writer is not None:
            try:
                await self._send(f"REMOVE-DEVICE DEVICEID={self.device_id}")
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
                self._device_sent = False
                await self._session(reader)
            except asyncio.CancelledError:
                raise
            except (OSError, asyncio.TimeoutError, ConnectionError, ValueError) as err:
                msg = str(err) or type(err).__name__
                if self.last_error != msg:
                    _LOGGER.warning("Companion %s:%s : %s", self.host, self.port, msg)
                self.last_error = msg
            finally:
                if self.connected:
                    backoff = 1.0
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
            raise ConnectionError("non connecté à Companion")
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
            _LOGGER.debug("BEGIN Companion %s API %s", self.companion_version, args.get("APIVERSION"))
            if self.api_version < (1, 10, 0):
                # Pas de CAPS avant l'API 1.10 : on s'enregistre tout de suite.
                await self._add_device({})
        elif cmd == "CAPS":
            await self._add_device(args)
        elif cmd == "ADD-DEVICE":
            if "OK" in words:
                self.last_error = None
                self._set_connected(True)
                _LOGGER.info(
                    "Surface « %s » (%s, %d×%d) enregistrée dans Companion %s",
                    self.product_name, self.device_id, self.rows, self.columns,
                    self.companion_version,
                )
            else:
                raise ValueError(f"Companion refuse la surface : {args.get('MESSAGE', line)}")
        elif cmd == "KEY-STATE":
            if args.get("DEVICEID", self.device_id) == self.device_id:
                self._apply_state(args)
        elif cmd == "KEYS-CLEAR":
            for key, state in self.states.items():
                state.clear()
                self._on_state(key)
        elif cmd in ("BRIGHTNESS", "LOCKED-STATE", "VARIABLE-VALUE", "DEVICE-CONFIG",
                     "KEY-PRESS", "REMOVE-DEVICE", "BITMAP-EVICT"):
            pass
        elif "ERROR" in words:
            _LOGGER.warning("Companion a répondu : %s", line[:300])

    async def _add_device(self, caps: dict[str, str]) -> None:
        if self._device_sent:
            return
        self._device_sent = True
        api = self.api_version
        formats = (caps.get("BITMAP_FORMATS") or "rgb").split(",")
        fmt = "png" if "png" in formats else "rgb"
        size = self.bitmap_size if api >= (1, 5, 0) else 72
        parts = [
            "ADD-DEVICE",
            f"DEVICEID={self.device_id}",
            f"PRODUCT_NAME={_quote(self.product_name)}",
            f"KEYS_TOTAL={self.key_count}",
            f"KEYS_PER_ROW={self.columns}",
            "BITMAPS=" + (str(size) if api >= (1, 5, 0) else "true"),
            "COLORS=" + ("hex" if api >= (1, 10, 0) else "true"),
            "TEXT=true",
        ]
        if api >= (1, 10, 0):
            parts.append(f"SERIAL={_quote('ha:' + self.device_id)}")
        if api >= (1, 7, 0):
            parts.append("BRIGHTNESS=false")
        if fmt == "png":
            parts.append("BITMAP_FORMAT=png")
        for state in self.states.values():
            state.bitmap_format = fmt
        await self._send(" ".join(parts))

    def _key_index(self, raw: str | None) -> int | None:
        if raw is None:
            return None
        if "/" in raw:  # forme « ligne/colonne »
            try:
                row, col = (int(p) for p in raw.split("/", 1))
            except ValueError:
                return None
            return row * self.columns + col
        try:
            return int(raw)
        except ValueError:
            return None

    def _apply_state(self, args: dict[str, str]) -> None:
        key = self._key_index(args.get("KEY") or args.get("CONTROLID"))
        state = self.states.get(key) if key is not None else None
        if state is None:
            return
        bitmap = args.get("BITMAP")
        if bitmap:
            if bitmap.startswith("data:"):
                head, bitmap = bitmap.split(",", 1)
                state.bitmap_format = "png" if "image/png" in head else "rgb"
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
        if "PRESSED" in args:
            state.pressed = _bool(args["PRESSED"])
        if "LOCATION" in args:
            state.location = args["LOCATION"]
        if "TYPE" in args:
            state.key_type = args["TYPE"]
        state.updated = datetime.now(timezone.utc)
        self._on_state(key)

    # --- actions ----------------------------------------------------------

    async def set_pressed(self, key: int, pressed: bool) -> None:
        if key not in self.states:
            raise ValueError(f"touche {key} hors de la surface")
        await self._send(
            f"KEY-PRESS DEVICEID={self.device_id} KEY={key} PRESSED={'true' if pressed else 'false'}"
        )

    async def press(self, key: int, hold: float = 0.05) -> None:
        """Appui court : down puis up, comme une touche physique."""
        await self.set_pressed(key, True)
        await asyncio.sleep(hold)
        await self.set_pressed(key, False)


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
