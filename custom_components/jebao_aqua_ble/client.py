"""Async BLE session for Jebao Aqua Gizwits controllers via HA Bluetooth.

Connections are resolved through Home Assistant's Bluetooth manager so that
ESPHome Bluetooth proxies are used. One short-lived session per operation;
all operations for this integration are serialised by a shared lock so the
proxy's connection slots are never exhausted.
"""
from __future__ import annotations

import asyncio
import itertools
import logging
from typing import Any, Callable

from bleak.backends.characteristic import BleakGATTCharacteristic
from bleak_retry_connector import BleakClientWithServiceCache, establish_connection

from homeassistant.components import bluetooth
from homeassistant.core import HomeAssistant

from . import protocol as p
from .const import OPERATION_TIMEOUT, REPLY_TIMEOUT

_LOGGER = logging.getLogger(__name__)
_SN = itertools.count(0x100)


class JebaoError(Exception):
    """Communication or verification failure."""


class JebaoBleClient:
    def __init__(
        self, hass: HomeAssistant, address: str, schema: p.Schema, lock: asyncio.Lock
    ) -> None:
        self.hass = hass
        self.address = address.upper()
        self.schema = schema
        self._lock = lock

    # ------------------------------------------------------------ public

    async def async_read_status(self) -> dict[str, Any]:
        return await self._run(self._read_status)

    async def async_set_power(self, on: bool) -> dict[str, Any]:
        attr = self.schema.power_attr
        return await self.async_write([{attr: bool(on)}], {attr: bool(on)})

    async def async_write(
        self,
        writes: list[dict[str, Any]],
        expect: dict[str, Any] | None = None,
        previous: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Send writes in order (one frame each), then verify the device's report.

        ``expect`` maps attribute names to values the read-back must show. A
        matching one-field doser report can verify and publish that delta over
        the previous complete snapshot; other writes require a fresh snapshot.
        """
        frames = [p.write_request(self.schema, 0, w) for w in writes]  # validate first

        async def op(session: _Session) -> dict[str, Any]:
            expected = expect or {}
            is_doser = self.schema.product_key == p.PRODUCT_DOSER_56
            fast_doser_report = (
                is_doser
                and len(writes) == 1
                and len(expected) == 1
                and set(writes[0]) == set(expected)
                and previous is not None
                and all(attr.name in previous for attr in self.schema.attrs)
            )
            for values in writes:
                sn = next(_SN) & 0xFFFFFFFF
                if is_doser:
                    _LOGGER.info(
                        "%s: sending doser attribute write for %s",
                        self.address,
                        ", ".join(values),
                    )
                await session.write(p.write_request(self.schema, sn, values))
                if is_doser:
                    _LOGGER.info("%s: doser write sent; waiting for ACK", self.address)
                # ACK is a bare 0094 + SN; the read-back is the real verification.
                await session.wait(
                    lambda f: f.cmd == p.CMD_BUSINESS_RSP and len(f.payload) == 4
                )
                if is_doser:
                    _LOGGER.info("%s: doser write ACK received", self.address)
                if not fast_doser_report:
                    await asyncio.sleep(0.2)

            if fast_doser_report:
                expected_attr, expected_value = next(iter(expected.items()))

                def matches_write_report(frame: p.Frame) -> bool:
                    if (
                        frame.cmd not in (p.CMD_BUSINESS, p.CMD_BUSINESS_RSP)
                        or len(frame.payload) <= 4
                        or frame.payload[4] != p.P0_REPORT
                    ):
                        return False
                    try:
                        values = p.parse_business(self.schema, frame).values
                    except p.ProtocolError:
                        return False
                    return (
                        expected_attr in values
                        and values[expected_attr] == expected_value
                    )

                try:
                    async with asyncio.timeout(1.0):
                        report = await session.wait(matches_write_report)
                except TimeoutError:
                    _LOGGER.warning(
                        "%s: no matching doser delta report; falling back to full status",
                        self.address,
                    )
                else:
                    values = p.parse_business(self.schema, report).values
                    _LOGGER.info(
                        "%s: matching doser delta confirmed attribute %s",
                        self.address,
                        expected_attr,
                    )
                    return {**previous, **values}

            if not fast_doser_report:
                await asyncio.sleep(0.3)
            session.discard_deferred()
            try:
                status = await self._read_status(session)
            except JebaoError as err:
                raise JebaoError(
                    f"{self.address}: write acknowledged, but full status read-back "
                    f"failed; device state may have changed ({err})"
                ) from err
            wrong = {
                k: status.get(k) for k, v in (expect or {}).items() if status.get(k) != v
            }
            if wrong:
                raise JebaoError(
                    f"{self.address}: write acknowledged but read-back shows {wrong}"
                )
            if is_doser:
                _LOGGER.info("%s: doser write confirmed by full status", self.address)
            return status

        del frames
        return await self._run(op)

    # ------------------------------------------------------------ internals

    async def _read_status(self, session: "_Session") -> dict[str, Any]:
        sn = next(_SN) & 0xFFFFFFFF
        await session.write(p.status_query(self.schema, sn))

        try:
            frame = await session.wait(lambda f: p.is_full_status(self.schema, f))
        except TimeoutError as err:
            received = ", ".join(session.recent_frames) or "none"
            raise JebaoError(
                f"{self.address}: P0 status reply timed out; recent frames: {received}"
            ) from err
        try:
            msg = p.parse_business(self.schema, frame)
        except p.ProtocolError as err:
            bitmap_len = self.schema.bitmap_len
            bitmap = frame.payload[5 : 5 + bitmap_len].hex()
            raise JebaoError(
                f"{self.address}: P0 frame decode failed; "
                f"cmd={frame.cmd:04x} p0={frame.payload[4]:02x} "
                f"payload={len(frame.payload)} bitmap={bitmap}: {err}"
            ) from err
        power_attr = self.schema.power_attr
        if power_attr not in msg.values:
            raise JebaoError(
                f"{self.address}: status reply without {power_attr}; "
                f"cmd={frame.cmd:04x} p0={frame.payload[4]:02x} "
                f"payload={len(frame.payload)}"
            )
        return msg.values

    async def _run(self, op: Callable[["_Session"], Any]) -> Any:
        async with self._lock:
            try:
                async with asyncio.timeout(OPERATION_TIMEOUT):
                    async with _Session(self.hass, self.address) as session:
                        await session.login()
                        return await op(session)
            except JebaoError:
                raise
            except TimeoutError as err:
                raise JebaoError(f"{self.address}: timed out") from err
            except Exception as err:  # bleak/proxy errors vary by backend
                raise JebaoError(f"{self.address}: {type(err).__name__}: {err}") from err


class _Session:
    def __init__(self, hass: HomeAssistant, address: str) -> None:
        self.hass = hass
        self.address = address
        self._client: BleakClientWithServiceCache | None = None
        self._char: BleakGATTCharacteristic | None = None
        self._reasm = p.FrameReassembler()
        self._queue: asyncio.Queue[p.Frame] = asyncio.Queue()
        self._deferred: list[p.Frame] = []
        self.recent_frames: list[str] = []

    async def __aenter__(self) -> "_Session":
        device = bluetooth.async_ble_device_from_address(
            self.hass, self.address, connectable=True
        )
        if device is None:
            raise JebaoError(f"{self.address}: no connectable Bluetooth route")
        self._client = await establish_connection(
            BleakClientWithServiceCache,
            device,
            f"Jebao {self.address}",
            ble_device_callback=lambda: bluetooth.async_ble_device_from_address(
                self.hass, self.address, connectable=True
            )
            or device,
            max_attempts=3,
        )
        self._char = self._client.services.get_characteristic(p.CHAR_UUID)
        if self._char is None:
            raise JebaoError(f"{self.address}: ABF7 characteristic not found")
        await self._client.start_notify(self._char, self._on_notify)
        return self

    async def __aexit__(self, *exc: object) -> None:
        if self._client is not None:
            try:
                await self._client.disconnect()
            except Exception:  # noqa: BLE001 - best effort
                _LOGGER.debug("%s: disconnect failed", self.address, exc_info=True)

    def _on_notify(self, _char: Any, data: bytearray) -> None:
        try:
            for frame in self._reasm.feed(bytes(data)):
                p0_action = (
                    f" p0={frame.payload[4]:02x}"
                    if frame.cmd in (p.CMD_BUSINESS, p.CMD_BUSINESS_RSP)
                    and len(frame.payload) > 4
                    else ""
                )
                summary = f"cmd={frame.cmd:04x} payload={len(frame.payload)}{p0_action}"
                self.recent_frames.append(summary)
                del self.recent_frames[:-8]
                _LOGGER.debug("%s RX %s", self.address, summary)
                self._queue.put_nowait(frame)
        except p.ProtocolError:
            _LOGGER.debug("%s: malformed notification (%d bytes)", self.address, len(data))

    async def write(self, frame: bytes) -> None:
        assert self._client is not None and self._char is not None
        _LOGGER.debug("%s TX frame (%d bytes)", self.address, len(frame))
        mtu = getattr(self._client, "mtu_size", 23) or 23
        size = max(20, mtu - 3)
        for i in range(0, len(frame), size):
            await self._client.write_gatt_char(self._char, frame[i : i + size], response=False)
            if i + size < len(frame):
                await asyncio.sleep(0.05)

    async def wait(self, predicate: Callable[[p.Frame], bool]) -> p.Frame:
        for index, frame in enumerate(self._deferred):
            try:
                if predicate(frame):
                    return self._deferred.pop(index)
            except p.ProtocolError:
                continue

        async with asyncio.timeout(REPLY_TIMEOUT):
            while True:
                frame = await self._queue.get()
                try:
                    if predicate(frame):
                        return frame
                except p.ProtocolError:
                    pass
                self._deferred.append(frame)
                del self._deferred[:-32]

    def discard_deferred(self) -> None:
        """Drop pre-query notifications before requesting a fresh snapshot."""
        self._deferred.clear()

    async def login(self) -> None:
        await self.write(p.passcode_request())
        try:
            passcode = await self.wait(lambda f: f.cmd == p.CMD_PASSCODE_RSP)
        except TimeoutError as err:
            raise JebaoError(f"{self.address}: passcode response timed out") from err
        await self.write(p.login_request(passcode.payload))
        try:
            reply = await self.wait(lambda f: f.cmd == p.CMD_LOGIN_RSP)
        except TimeoutError as err:
            raise JebaoError(f"{self.address}: login response timed out") from err
        if not p.login_ok(reply):
            raise JebaoError(
                f"{self.address}: login rejected (payload length {len(reply.payload)})"
            )
