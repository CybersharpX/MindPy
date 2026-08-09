"""
Minecraft login sequence orchestrator.

Manages the full connection state machine:
  Handshaking -> Status (optional ping)
  Handshaking -> Login -> Play

Handles:
- Server version negotiation via status ping
- Offline-mode (cracked) login
- Online-mode login with Microsoft OAuth2 auth
- Encryption handshake (RSA + AES-128-CFB8)
- Compression negotiation
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import TYPE_CHECKING

import aiohttp

from mindpy.logging import get_logger
from mindpy.protocol.packets import PacketDirection
from mindpy.protocol.states import ConnectionState

if TYPE_CHECKING:
    from mindpy.protocol.auth import AuthProfile
    from mindpy.protocol.connection import MinecraftConnection


@dataclass
class ServerInfo:
    """Information retrieved from a server status ping."""

    protocol_version: int
    version_name: str
    description: str
    max_players: int
    online_players: int
    latency_ms: float = 0.0


class LoginError(Exception):
    """Raised when login fails for any reason."""


class OnlineModeRequiredError(LoginError):
    """Raised when a server requires online-mode authentication."""

    def __init__(self) -> None:
        super().__init__("Server requires online mode but bot is configured for offline mode. ")


class LoginOrchestrator:
    """
    Orchestrates the full Minecraft login sequence.

    Designed to be used with a MinecraftConnection that has already
    established the TCP socket. Takes the connection through:
      HANDSHAKING -> LOGIN -> PLAY

    Supports both offline (cracked) and online (Microsoft OAuth2) modes.
    """

    # Minecraft session server for online-mode auth verification
    _SESSION_SERVER = "https://sessionserver.mojang.com/session/minecraft/join"

    def __init__(
        self,
        connection: MinecraftConnection,
        username: str,
        auth_profile: AuthProfile | None = None,
        online_mode: bool = False,
    ) -> None:
        """
        Initialize the login orchestrator.

        Args:
            connection: An established MinecraftConnection (TCP connected).
            username: Bot username (used in offline mode; overridden by profile in online mode).
            auth_profile: Optional Microsoft auth profile (required for online mode).
            online_mode: Whether to use online mode authentication.
        """
        self._conn = connection
        self._username = username
        self._auth_profile = auth_profile
        self._online_mode = online_mode and auth_profile is not None
        self._logger = get_logger(__name__)

    async def ping(self) -> ServerInfo:
        """
        Ping the server to get version and player count info.

        Sends Handshake (next_state=1) -> StatusRequest -> reads StatusResponse.

        Returns:
            ServerInfo with protocol version and server details.

        Raises:
            LoginError: If the ping fails.
        """
        import json
        import time

        from mindpy.protocol.versions.base import (
            HandshakePacket,
            PingRequestPacket,
            StatusRequestPacket,
        )

        try:
            # Handshake with next_state=1 (Status)
            await self._conn.send_packet(
                HandshakePacket(
                    protocol_version=self._conn.protocol_version,
                    server_address=self._conn.host,
                    server_port=self._conn.port,
                    next_state=1,
                )
            )
            self._conn.set_state(ConnectionState.STATUS)

            # Status request
            await self._conn.send_packet(StatusRequestPacket())

            # Read status response directly (not via read loop)
            packet_id, buf = await self._conn._read_raw_packet()
            status_data = json.loads(buf.read_string(32767))

            # Ping for latency
            t0 = time.monotonic()
            payload = int(t0 * 1000) & 0x7FFFFFFFFFFFFFFF
            await self._conn.send_packet(PingRequestPacket(payload=payload))
            await self._conn._read_raw_packet()  # Pong
            latency_ms = (time.monotonic() - t0) * 1000

            ver = status_data.get("version", {})
            players = status_data.get("players", {})
            desc = status_data.get("description", "")
            if isinstance(desc, dict):
                desc = desc.get("text", "")

            return ServerInfo(
                protocol_version=ver.get("protocol", self._conn.protocol_version),
                version_name=ver.get("name", "unknown"),
                description=desc,
                max_players=players.get("max", 0),
                online_players=players.get("online", 0),
                latency_ms=latency_ms,
            )

        except Exception as e:
            raise LoginError(f"Server ping failed: {e}") from e

    async def login(self) -> None:
        """
        Execute the full login sequence (Handshaking -> Login -> Play).

        After this coroutine returns, the connection is in PLAY state
        and the read loop has been started.

        Raises:
            LoginError: If login fails at any stage.
        """
        # Determine username from auth profile if online mode
        effective_username = (
            self._auth_profile.username
            if self._auth_profile and self._online_mode
            else self._username
        )

        self._logger.info(
            f"Starting login as {effective_username!r} "
            f'({"online" if self._online_mode else "offline"} mode)'
        )

        try:
            await self._send_handshake()
            await self._send_login_start(effective_username)
            await self._process_login_responses()
        except LoginError:
            raise
        except Exception as e:
            raise LoginError(f"Login sequence failed: {e}") from e

    async def _send_handshake(self) -> None:
        """Send the Handshake packet with next_state=2 (Login)."""
        from mindpy.protocol.versions.base import HandshakePacket

        await self._conn.send_packet(
            HandshakePacket(
                protocol_version=self._conn.protocol_version,
                server_address=self._conn.host,
                server_port=self._conn.port,
                next_state=2,
            )
        )
        self._conn.set_state(ConnectionState.LOGIN)
        self._logger.debug("Handshake sent, transitioning to LOGIN state")

    async def _send_login_start(self, username: str) -> None:
        """Send the LoginStart packet."""
        from mindpy.protocol.codec import ProtocolRegistry

        codec = ProtocolRegistry.get(self._conn.protocol_version)
        # Get LoginStartPacket from this version's registry
        login_start_cls = codec.registry.get(
            ConnectionState.LOGIN, PacketDirection.SERVERBOUND, 0x00
        )
        if login_start_cls is None:
            raise LoginError("LoginStart packet not registered for this protocol version")
        packet = login_start_cls(name=username)
        self._logger.debug(f"LoginStart packet class: {login_start_cls.__name__}")
        self._logger.debug(f"LoginStart packet fields: {packet}")
        await self._conn.send_packet(packet)
        self._logger.debug(f"LoginStart sent as {username!r}")

    async def _process_login_responses(self) -> None:
        """
        Process server responses during the login phase.

        Handles:
        - 0x00 DisconnectLogin  → raise LoginError
        - 0x01 EncryptionRequest → online-mode handshake
        - 0x02 LoginSuccess     → transition to PLAY
        - 0x03 SetCompression   → enable compression
        """
        from mindpy.protocol.codec import ProtocolRegistry

        codec = ProtocolRegistry.get(self._conn.protocol_version)

        while True:
            packet_id, buf = await self._conn._read_raw_packet()
            self._logger.debug(f"Login packet received: 0x{packet_id:02X}")

            if packet_id == 0x00:
                # Disconnect (Login)
                reason = buf.read_string()
                raise LoginError(f"Server rejected login: {reason}")

            elif packet_id == 0x01:
                # Encryption Request means the server is enforcing online-mode auth.
                # Offline/cracked launchers do not provide the Mojang session join
                # proof required by this branch.
                if not self._online_mode:
                    raise OnlineModeRequiredError()
                await self._handle_encryption_request(buf)

            elif packet_id == 0x02:
                # Login Success - use packet class for proper decoding
                login_success_cls = codec.registry.get(
                    ConnectionState.LOGIN, PacketDirection.CLIENTBOUND, 0x02
                )
                if login_success_cls:
                    packet = login_success_cls.decode(buf, self._conn.protocol_version)
                    self._logger.info(f"Login successful: {packet.username!r} ({packet.uuid})")
                else:
                    # Fallback to manual decode for older protocols
                    uuid_str = buf.read_string(36)
                    username = buf.read_string(16)
                    self._logger.info(f"Login successful: {username!r} ({uuid_str})")

                if self._conn.protocol_version >= 764:
                    await self._complete_configuration(codec)
                else:
                    self._conn.set_state(ConnectionState.PLAY)
                    self._conn.start_reading()
                return

            elif packet_id == 0x03:
                # Set Compression
                threshold = buf.read_varint()
                self._conn.set_compression(threshold)
                self._logger.debug(f"Compression enabled: threshold={threshold}")

            else:
                self._logger.warning(f"Unexpected login packet: 0x{packet_id:02X}")

    async def _complete_configuration(self, codec) -> None:
        """
        Complete the 1.20.2+ Configuration state.

        Modern servers insert Configuration between Login and Play. The client must
        acknowledge Login Success, respond to simple liveness packets, then echo
        Finish Configuration before play packets such as Join Game are valid.
        """
        login_ack_cls = codec.registry.get(ConnectionState.LOGIN, PacketDirection.SERVERBOUND, 0x03)
        if login_ack_cls is None:
            raise LoginError("LoginAcknowledged packet not registered for this protocol version")

        await self._conn.send_packet(login_ack_cls())
        self._conn.set_state(ConnectionState.CONFIGURATION)
        self._logger.debug("Login acknowledged, transitioning to CONFIGURATION state")

        client_info_cls = codec.registry.get(
            ConnectionState.CONFIGURATION, PacketDirection.SERVERBOUND, 0x00
        )
        if client_info_cls is not None:
            await self._conn.send_packet(client_info_cls())

        while True:
            packet_id, buf = await self._conn._read_raw_packet()
            self._logger.debug(f"Configuration packet received: 0x{packet_id:02X}")

            if packet_id == 0x01:
                reason = buf.read_string()
                raise LoginError(f"Server rejected configuration: {reason}")

            if packet_id == 0x02:
                finish_cls = codec.registry.get(
                    ConnectionState.CONFIGURATION,
                    PacketDirection.SERVERBOUND,
                    0x02,
                )
                if finish_cls is None:
                    raise LoginError(
                        "FinishConfiguration packet not registered for this protocol version"
                    )
                await self._conn.send_packet(finish_cls())
                self._conn.set_state(ConnectionState.PLAY)
                self._conn.start_reading()
                self._logger.debug("Configuration complete, transitioning to PLAY state")
                return

            if packet_id == 0x03:
                keep_alive_id = buf.read_long()
                keepalive_cls = codec.registry.get(
                    ConnectionState.CONFIGURATION,
                    PacketDirection.SERVERBOUND,
                    0x03,
                )
                if keepalive_cls is not None:
                    await self._conn.send_packet(keepalive_cls(keep_alive_id=keep_alive_id))
                continue

            if packet_id == 0x04:
                payload = buf.read_int()
                pong_cls = codec.registry.get(
                    ConnectionState.CONFIGURATION,
                    PacketDirection.SERVERBOUND,
                    0x04,
                )
                if pong_cls is not None:
                    await self._conn.send_packet(pong_cls(payload=payload))
                continue

            self._logger.debug(f"Ignoring configuration packet 0x{packet_id:02X}")

    async def _handle_encryption_request(self, buf) -> None:
        """
        Handle EncryptionRequest: negotiate shared secret and enable AES.

        1. Read server_id, public_key, verify_token from packet
        2. Generate 16-byte shared_secret
        3. Hash server_id + shared_secret + public_key for session auth
        4. POST to Mojang session server (joins the session)
        5. Encrypt shared_secret and verify_token with server's RSA key
        6. Send EncryptionResponse
        7. Enable AES-128-CFB8 on both sides
        """
        from mindpy.protocol.codec import ProtocolRegistry
        from mindpy.protocol.encryption import (
            encrypt_with_public_key,
            generate_verification_hash,
        )

        server_id = buf.read_string(20)
        pk_len = buf.read_ushort()
        public_key_der = buf.read_bytes(pk_len)
        vt_len = buf.read_ushort()
        verify_token = buf.read_bytes(vt_len)

        # Generate random 16-byte shared secret
        shared_secret = os.urandom(16)

        # Compute Minecraft's non-standard SHA1 hash for session auth
        server_hash = generate_verification_hash(server_id, shared_secret, public_key_der)

        # Authenticate with Mojang session server
        assert self._auth_profile is not None
        async with (
            aiohttp.ClientSession() as session,
            session.post(
                self._SESSION_SERVER,
                json={
                    "accessToken": self._auth_profile.access_token,
                    "selectedProfile": self._auth_profile.uuid.replace("-", ""),
                    "serverId": server_hash,
                },
            ) as resp,
        ):
            if resp.status != 204:
                body = await resp.text()
                raise LoginError(f"Session server auth failed ({resp.status}): {body}")

        self._logger.debug("Session auth successful")

        # Encrypt shared_secret and verify_token with server's RSA public key
        enc_shared_secret = encrypt_with_public_key(public_key_der, shared_secret)
        enc_verify_token = encrypt_with_public_key(public_key_der, verify_token)

        # Send EncryptionResponse
        codec = ProtocolRegistry.get(self._conn.protocol_version)
        encryption_response_cls = codec.registry.get(
            ConnectionState.LOGIN, PacketDirection.SERVERBOUND, 0x01
        )
        if encryption_response_cls is None:
            raise LoginError("EncryptionResponse packet not registered")

        await self._conn.send_packet(
            encryption_response_cls(
                shared_secret=enc_shared_secret,
                verify_token=enc_verify_token,
            )
        )

        # Enable encryption on our side — server does so immediately upon receiving the packet
        self._conn.enable_encryption(shared_secret)
        self._logger.debug("AES-128-CFB8 encryption enabled")
