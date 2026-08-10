"""
Tests for mindpy.protocol — VarInt, PacketBuffer, codec, version registry.
"""

import uuid

import pytest

from mindpy.protocol.codec import ProtocolRegistry
from mindpy.protocol.connection import MinecraftConnection
from mindpy.protocol.login import LoginOrchestrator, OnlineModeRequiredError
from mindpy.protocol.packets import Packet, PacketDirection, PacketRegistry
from mindpy.protocol.states import ConnectionState
from mindpy.protocol.types import PacketBuffer, VarInt

# ---------------------------------------------------------------------------
# VarInt tests
# ---------------------------------------------------------------------------


class TestVarInt:
    @pytest.mark.parametrize(
        "value,expected_bytes",
        [
            (0, b"\x00"),
            (1, b"\x01"),
            (127, b"\x7f"),
            (128, b"\x80\x01"),
            (255, b"\xff\x01"),
            (2097151, b"\xff\xff\x7f"),
            (2147483647, b"\xff\xff\xff\xff\x07"),
            (-1, b"\xff\xff\xff\xff\x0f"),
        ],
    )
    def test_encode(self, value: int, expected_bytes: bytes) -> None:
        assert VarInt.encode(value) == expected_bytes

    @pytest.mark.parametrize(
        "data,expected_value",
        [
            (b"\x00", 0),
            (b"\x01", 1),
            (b"\x7f", 127),
            (b"\x80\x01", 128),
            (b"\xff\xff\xff\xff\x07", 2147483647),
            (b"\xff\xff\xff\xff\x0f", -1),
        ],
    )
    def test_decode(self, data: bytes, expected_value: int) -> None:
        buf = PacketBuffer(data)
        assert buf.read_varint() == expected_value

    def test_round_trip(self) -> None:
        for val in (0, 1, 100, 128, 255, 32767, 65535, 2**20, -1, -128):
            encoded = VarInt.encode(val)
            decoded = PacketBuffer(encoded).read_varint()
            assert decoded == val, f"Round-trip failed for {val}"

    def test_too_large_raises(self) -> None:
        with pytest.raises(ValueError):
            # 6-byte VarInt exceeds valid range
            PacketBuffer(b"\x80\x80\x80\x80\x80\x01").read_varint()


# ---------------------------------------------------------------------------
# PacketBuffer tests
# ---------------------------------------------------------------------------


class TestPacketBuffer:
    def test_write_read_string(self) -> None:
        buf = PacketBuffer()
        buf.write_string("hello")
        buf2 = PacketBuffer(buf.to_bytes())
        assert buf2.read_string() == "hello"

    def test_write_read_long(self) -> None:
        buf = PacketBuffer()
        buf.write_long(9_007_199_254_740_993)
        buf2 = PacketBuffer(buf.to_bytes())
        assert buf2.read_long() == 9_007_199_254_740_993

    def test_write_read_double(self) -> None:
        buf = PacketBuffer()
        buf.write_double(3.14159265358979)
        buf2 = PacketBuffer(buf.to_bytes())
        assert abs(buf2.read_double() - 3.14159265358979) < 1e-10

    def test_write_read_bool(self) -> None:
        buf = PacketBuffer()
        buf.write_bool(True)
        buf.write_bool(False)
        buf2 = PacketBuffer(buf.to_bytes())
        assert buf2.read_bool() is True
        assert buf2.read_bool() is False

    def test_remaining_bytes(self) -> None:
        data = b"\x01\x02\x03\x04"
        buf = PacketBuffer(data)
        buf.read_byte()
        remaining = buf.to_remaining_bytes()
        assert remaining == b"\x02\x03\x04"

    def test_empty_buffer(self) -> None:
        buf = PacketBuffer()
        assert buf.to_bytes() == b""


# ---------------------------------------------------------------------------
# ProtocolRegistry / version registration tests
# ---------------------------------------------------------------------------


class TestProtocolRegistry:
    def test_all_versions_registered(self) -> None:
        """All 6 supported protocol versions must be registered."""
        for proto_ver in (47, 340, 754, 762, 765, 769):
            codec = ProtocolRegistry.get(proto_ver)
            assert codec is not None, f"Protocol {proto_ver} not registered"

    def test_unknown_version_raises(self) -> None:
        # Versions *below* the minimum (47) raise ValueError since no fallback exists
        with pytest.raises(ValueError):
            ProtocolRegistry.get(10)

    def test_v47_has_login_packets(self) -> None:
        codec = ProtocolRegistry.get(47)
        # LoginStart (0x00 LOGIN SERVERBOUND) should exist
        cls = codec.registry.get(ConnectionState.LOGIN, PacketDirection.SERVERBOUND, 0x00)
        assert cls is not None
        assert cls.__name__ == "LoginStartPacket"

    def test_v47_has_join_game(self) -> None:
        codec = ProtocolRegistry.get(47)
        cls = codec.registry.get(ConnectionState.PLAY, PacketDirection.CLIENTBOUND, 0x01)
        assert cls is not None
        assert cls.__name__ == "JoinGamePacket"

    def test_v769_has_keepalive(self) -> None:
        codec = ProtocolRegistry.get(769)
        cls = codec.registry.get(ConnectionState.PLAY, PacketDirection.CLIENTBOUND, 0x26)
        assert cls is not None
        assert hasattr(cls, "keep_alive_id")

    def test_v764_uses_configuration_aware_codec(self) -> None:
        codec = ProtocolRegistry.get(764)
        cls = codec.registry.get(ConnectionState.LOGIN, PacketDirection.SERVERBOUND, 0x03)
        assert cls is not None
        assert cls.__name__ == "LoginAcknowledgedPacket"

    def test_v765_play_packet_ids_do_not_overlap_player_info_update(self) -> None:
        codec = ProtocolRegistry.get(765)

        assert codec.registry.get(ConnectionState.PLAY, PacketDirection.CLIENTBOUND, 0x3C) is None

        position_cls = codec.registry.get(ConnectionState.PLAY, PacketDirection.CLIENTBOUND, 0x3E)
        join_cls = codec.registry.get(ConnectionState.PLAY, PacketDirection.CLIENTBOUND, 0x29)
        health_cls = codec.registry.get(ConnectionState.PLAY, PacketDirection.CLIENTBOUND, 0x5B)
        movement_cls = codec.registry.get(ConnectionState.PLAY, PacketDirection.SERVERBOUND, 0x18)

        assert position_cls is not None
        assert position_cls.__name__ == "PlayerPositionAndLookClientboundPacket"
        assert join_cls is not None
        assert join_cls.__name__ == "JoinGamePacket"
        assert health_cls is not None
        assert health_cls.__name__ == "UpdateHealthPacket"
        assert movement_cls is not None
        assert movement_cls.__name__ == "PlayerPositionAndLookServerboundPacket"

    def test_v769_separates_keepalive_and_movement_serverbound_ids(self) -> None:
        codec = ProtocolRegistry.get(769)

        keepalive_cls = codec.registry.get(ConnectionState.PLAY, PacketDirection.SERVERBOUND, 0x18)
        movement_cls = codec.registry.get(ConnectionState.PLAY, PacketDirection.SERVERBOUND, 0x1B)

        assert keepalive_cls is not None
        assert keepalive_cls.__name__ == "KeepAliveServerboundPacket"
        assert movement_cls is not None
        assert movement_cls.__name__ == "PlayerPositionAndLookServerboundPacket"

    def test_handshake_packet_round_trip(self) -> None:
        from mindpy.protocol.versions.base import HandshakePacket

        pkt = HandshakePacket(
            protocol_version=765,
            server_address="localhost",
            server_port=25565,
            next_state=2,
        )
        raw = pkt.to_bytes(765)
        buf = PacketBuffer(raw)
        # Skip packet ID VarInt
        buf.read_varint()
        decoded = HandshakePacket.decode(buf, 765)
        assert decoded.protocol_version == 765
        assert decoded.server_address == "localhost"
        assert decoded.server_port == 25565
        assert decoded.next_state == 2


class TestLoginOrchestrator:
    @pytest.mark.asyncio
    async def test_encryption_request_requires_online_mode_auth(self) -> None:
        """A server encryption request cannot be satisfied with cracked/offline auth."""

        class FakeConnection:
            protocol_version = 765

            async def _read_raw_packet(self):
                return 0x01, PacketBuffer()

        orchestrator = LoginOrchestrator(
            connection=FakeConnection(),
            username="TLauncherUser",
            online_mode=False,
        )

        with pytest.raises(OnlineModeRequiredError) as exc_info:
            await orchestrator._process_login_responses()

        assert str(exc_info.value) == (
            "Server requires online mode but bot is configured for offline mode. "
        )

    @pytest.mark.asyncio
    async def test_modern_login_completes_configuration_before_play(self) -> None:
        """1.20.2+ login must finish Configuration before starting play reads."""
        login_success = PacketBuffer()
        login_success.write_uuid(uuid.UUID("00000000-0000-0000-0000-000000000000"))
        login_success.write_string("MindPyBot")

        keepalive = PacketBuffer()
        keepalive.write_long(123)

        ping = PacketBuffer()
        ping.write_int(456)

        packets = [
            (0x02, login_success),
            (0x03, keepalive),
            (0x04, ping),
            (0x02, PacketBuffer()),
        ]

        class FakeConnection:
            protocol_version = 765

            def __init__(self):
                self.sent = []
                self.states = []
                self.reading_started = False

            async def _read_raw_packet(self):
                return packets.pop(0)

            async def send_packet(self, packet):
                self.sent.append(packet)

            def set_state(self, state):
                self.states.append(state)

            def start_reading(self):
                self.reading_started = True

        conn = FakeConnection()
        orchestrator = LoginOrchestrator(connection=conn, username="MindPyBot")

        await orchestrator._process_login_responses()

        sent_names = [type(packet).__name__ for packet in conn.sent]
        assert sent_names == [
            "LoginAcknowledgedPacket",
            "ClientInformationConfigurationPacket",
            "ConfigurationKeepAliveServerboundPacket",
            "ConfigurationPongPacket",
            "FinishConfigurationPacket",
        ]
        assert conn.states == [ConnectionState.CONFIGURATION, ConnectionState.PLAY]
        assert conn.reading_started is True


class TestConnectionReadLoop:
    @pytest.mark.asyncio
    async def test_decoder_underrun_skips_packet_without_crashing(self) -> None:
        """A partial decoder for one packet frame should not drop the session immediately."""

        class BadPacket(Packet):
            packet_id = 0x01
            state = ConnectionState.PLAY
            direction = PacketDirection.CLIENTBOUND

            def encode(self, buf: PacketBuffer, protocol_version: int) -> None:
                return

            @classmethod
            def decode(cls, buf: PacketBuffer, protocol_version: int):
                buf.read_int()
                return cls()

        registry = PacketRegistry()
        registry.register(BadPacket)
        conn = MinecraftConnection("localhost", 25565, 765, registry)
        conn.set_state(ConnectionState.PLAY)
        conn._connected = True
        reads = [(0x01, PacketBuffer(b"\x00\x00\x00"))]

        async def read_raw_packet():
            if reads:
                return reads.pop(0)
            raise EOFError("done")

        conn._read_raw_packet = read_raw_packet

        await conn._read_loop()

        assert reads == []


# ---------------------------------------------------------------------------
# Packet encode/decode round-trip
# ---------------------------------------------------------------------------


class TestPacketRoundTrip:
    def test_login_start_round_trip(self) -> None:
        from mindpy.protocol.versions.v47 import LoginStartPacket

        pkt = LoginStartPacket(name="TestBot")
        raw = pkt.to_bytes(47)
        buf = PacketBuffer(raw)
        buf.read_varint()  # packet_id
        decoded = LoginStartPacket.decode(buf, 47)
        assert decoded.name == "TestBot"

    def test_update_health_round_trip(self) -> None:
        from mindpy.protocol.versions.v47 import UpdateHealthPacket

        pkt = UpdateHealthPacket(health=10.5, food=15, food_saturation=2.5)
        raw = pkt.to_bytes(47)
        buf = PacketBuffer(raw)
        buf.read_varint()
        decoded = UpdateHealthPacket.decode(buf, 47)
        assert abs(decoded.health - 10.5) < 0.001
        assert decoded.food == 15

    def test_chat_message_round_trip(self) -> None:
        from mindpy.protocol.versions.v47 import ChatMessageServerboundPacket

        pkt = ChatMessageServerboundPacket(message="Hello world!")
        raw = pkt.to_bytes(47)
        buf = PacketBuffer(raw)
        buf.read_varint()
        decoded = ChatMessageServerboundPacket.decode(buf, 47)
        assert decoded.message == "Hello world!"
