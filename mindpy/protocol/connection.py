"""
Asyncio-native Minecraft TCP connection.

Handles:
- TCP connection lifecycle
- Packet framing (length-prefixed VarInt)
- Encryption (AES-128-CFB8)
- Compression (zlib)
- Connection state machine
- Automatic keepalive response
"""

from __future__ import annotations

import asyncio
import contextlib
from collections.abc import Awaitable, Callable

from mindpy.logging import get_logger
from mindpy.protocol.compression import compress_packet, decompress_packet
from mindpy.protocol.encryption import AesCfb8
from mindpy.protocol.packets import Packet, PacketDirection, PacketRegistry
from mindpy.protocol.states import ConnectionState
from mindpy.protocol.types import PacketBuffer, VarInt

PacketHandler = Callable[[Packet], Awaitable[None]]


class MinecraftConnection:
    """
    Manages the TCP connection to a Minecraft server.

    Handles the full lifecycle: connect -> handshake -> login -> play.
    Provides send_packet() and registers packet handlers.
    """

    # Maximum packet size to accept (32 MB)
    MAX_PACKET_SIZE = 32 * 1024 * 1024

    def __init__(
        self,
        host: str,
        port: int,
        protocol_version: int,
        registry: PacketRegistry,
    ) -> None:
        self.host = host
        self.port = port
        self.protocol_version = protocol_version
        self._registry = registry

        self._reader: asyncio.StreamReader | None = None
        self._writer: asyncio.StreamWriter | None = None
        self._cipher: AesCfb8 | None = None
        self._compression_threshold: int = -1  # -1 = disabled
        self._state: ConnectionState = ConnectionState.HANDSHAKING
        self._connected = False
        self._read_task: asyncio.Task | None = None
        self._write_lock = asyncio.Lock()

        # Packet handlers: packet_class -> handler coroutine
        self._handlers: dict[type, list[PacketHandler]] = {}
        self._logger = get_logger(__name__)

    @property
    def state(self) -> ConnectionState:
        return self._state

    @property
    def connected(self) -> bool:
        return self._connected

    async def connect(self) -> None:
        """
        Establish TCP connection to the server.

        Raises:
            ConnectionError: If connection fails.
        """
        try:
            self._reader, self._writer = await asyncio.open_connection(self.host, self.port)
            self._connected = True
            self._logger.info(f"Connected to {self.host}:{self.port}")
        except OSError as e:
            raise ConnectionError(f"Failed to connect to {self.host}:{self.port}: {e}") from e

    def start_reading(self) -> None:
        """Start the background packet reading task."""
        self._read_task = asyncio.create_task(self._read_loop(), name="mindpy-connection-reader")

    async def close(self) -> None:
        """Close the connection cleanly."""
        self._connected = False

        if self._read_task:
            self._read_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._read_task
            self._read_task = None

        if self._writer:
            try:
                self._writer.close()
                await self._writer.wait_closed()
            except Exception:
                pass
            self._writer = None
            self._reader = None

        self._logger.info("Connection closed")

    def enable_encryption(self, shared_secret: bytes) -> None:
        """
        Enable AES-128-CFB8 encryption with the shared secret.

        Args:
            shared_secret: 16-byte shared secret negotiated during login.
        """
        self._cipher = AesCfb8(shared_secret, shared_secret)  # key == iv in MC
        self._logger.debug("Encryption enabled")

    def set_compression(self, threshold: int) -> None:
        """
        Enable/configure packet compression.

        Args:
            threshold: Minimum packet size to compress. -1 to disable.
        """
        self._compression_threshold = threshold
        self._logger.debug(f"Compression threshold set to {threshold}")

    def set_state(self, state: ConnectionState) -> None:
        """Transition to a new connection state."""
        self._logger.trace(f"Connection state: {self._state.value} -> {state.value}")
        self._state = state

    async def send_packet(self, packet: Packet) -> None:
        """
        Encode and send a packet to the server.

        Thread-safe via write lock.

        Args:
            packet: The packet to send.
        """
        if not self._connected or self._writer is None:
            raise ConnectionError("Not connected")

        # Encode packet body (ID + fields)
        body = packet.to_bytes(self.protocol_version)

        # Apply compression if enabled
        if self._compression_threshold >= 0:
            data, compressed = compress_packet(body, self._compression_threshold)
            data_length = len(body) if compressed else 0
            dl_encoded = VarInt.encode(data_length)
            frame = dl_encoded + data
        else:
            frame = body

        # Length-prefix the frame
        length_prefix = VarInt.encode(len(frame))
        wire_data = length_prefix + frame

        # Encrypt if enabled
        if self._cipher:
            wire_data = self._cipher.encrypt(wire_data)

        async with self._write_lock:
            self._writer.write(wire_data)
            await self._writer.drain()

    async def _read_raw_packet(self) -> tuple[int, PacketBuffer]:
        """
        Read and decode one raw packet from the stream.

        Returns:
            (packet_id, packet_buffer)
        """
        assert self._reader is not None

        # Read packet length
        length = await VarInt.read_async(self._reader)
        if length <= 0 or length > self.MAX_PACKET_SIZE:
            raise ValueError(f"Invalid packet length: {length}")

        # Read packet body
        raw = await self._reader.readexactly(length)

        # Decrypt if enabled
        if self._cipher:
            raw = self._cipher.decrypt(raw)

        # Decompress if enabled
        if self._compression_threshold >= 0:
            buf = PacketBuffer(raw)
            data_length = buf.read_varint()
            remaining = buf.to_remaining_bytes()
            raw = decompress_packet(remaining, data_length)

        buf = PacketBuffer(raw)
        packet_id = buf.read_varint()
        return packet_id, buf

    async def _read_loop(self) -> None:
        """Background task that continuously reads and dispatches packets."""
        while self._connected:
            try:
                packet_id, buf = await self._read_raw_packet()

                # Decode packet. If a registered packet definition is incomplete for
                # this protocol revision, skip that frame instead of dropping the
                # whole TCP session.
                try:
                    pkt = self._registry.decode_packet(
                        self._state,
                        PacketDirection.CLIENTBOUND,
                        packet_id,
                        buf,
                        self.protocol_version,
                    )
                except EOFError as e:
                    self._logger.trace(
                        "Skipping packet with incomplete decoder: "
                        f"state={self._state.value}, id=0x{packet_id:02X}, error={e}"
                    )
                    continue

                if pkt is not None:
                    await self._dispatch(pkt)
                else:
                    self._logger.trace(
                        f"Unknown packet: state={self._state.value}, " f"id=0x{packet_id:02X}"
                    )

            except asyncio.IncompleteReadError:
                self._logger.info("Server closed the connection")
                self._connected = False
                break
            except asyncio.CancelledError:
                break
            except Exception as e:
                self._logger.error(f"Error reading packet: {e}", exc_info=True)
                self._connected = False
                break

    async def _dispatch(self, packet: Packet) -> None:
        """Dispatch a decoded packet to registered handlers."""
        handlers = self._handlers.get(type(packet), [])
        for handler in handlers:
            try:
                await handler(packet)
            except Exception as e:
                self._logger.error(
                    f"Error in packet handler for {type(packet).__name__}: {e}", exc_info=True
                )

    def on_packet(self, packet_class: type) -> Callable[[PacketHandler], PacketHandler]:
        """
        Decorator to register a handler for a specific packet type.

        Example:
            @connection.on_packet(ChatMessagePacket)
            async def handle_chat(packet: ChatMessagePacket):
                print(packet.message)
        """

        def decorator(fn: PacketHandler) -> PacketHandler:
            if packet_class not in self._handlers:
                self._handlers[packet_class] = []
            self._handlers[packet_class].append(fn)
            return fn

        return decorator

    def add_handler(self, packet_class: type, handler: PacketHandler) -> None:
        """Register a packet handler programmatically."""
        if packet_class not in self._handlers:
            self._handlers[packet_class] = []
        self._handlers[packet_class].append(handler)
