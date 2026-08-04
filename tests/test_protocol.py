"""
Tests for mindpy.protocol — VarInt, PacketBuffer, codec, version registry.
"""

import io
import struct
import pytest

from mindpy.protocol.types import VarInt, PacketBuffer
from mindpy.protocol.states import ConnectionState
from mindpy.protocol.packets import PacketDirection, PacketRegistry
from mindpy.protocol.codec import ProtocolRegistry
import mindpy.protocol.versions  # trigger all version registrations


# ---------------------------------------------------------------------------
# VarInt tests
# ---------------------------------------------------------------------------

class TestVarInt:
    @pytest.mark.parametrize("value,expected_bytes", [
        (0,          b'\x00'),
        (1,          b'\x01'),
        (127,        b'\x7f'),
        (128,        b'\x80\x01'),
        (255,        b'\xff\x01'),
        (2097151,    b'\xff\xff\x7f'),
        (2147483647, b'\xff\xff\xff\xff\x07'),
        (-1,         b'\xff\xff\xff\xff\x0f'),
    ])
    def test_encode(self, value: int, expected_bytes: bytes) -> None:
        assert VarInt.encode(value) == expected_bytes

    @pytest.mark.parametrize("data,expected_value", [
        (b'\x00',                     0),
        (b'\x01',                     1),
        (b'\x7f',                     127),
        (b'\x80\x01',                 128),
        (b'\xff\xff\xff\xff\x07',     2147483647),
        (b'\xff\xff\xff\xff\x0f',     -1),
    ])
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
            PacketBuffer(b'\x80\x80\x80\x80\x80\x01').read_varint()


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
        data = b'\x01\x02\x03\x04'
        buf = PacketBuffer(data)
        buf.read_byte()
        remaining = buf.to_remaining_bytes()
        assert remaining == b'\x02\x03\x04'

    def test_empty_buffer(self) -> None:
        buf = PacketBuffer()
        assert buf.to_bytes() == b''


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
        cls = codec.registry.get(
            ConnectionState.LOGIN, PacketDirection.SERVERBOUND, 0x00
        )
        assert cls is not None
        assert cls.__name__ == 'LoginStartPacket'

    def test_v47_has_join_game(self) -> None:
        codec = ProtocolRegistry.get(47)
        cls = codec.registry.get(
            ConnectionState.PLAY, PacketDirection.CLIENTBOUND, 0x01
        )
        assert cls is not None
        assert cls.__name__ == 'JoinGamePacket'

    def test_v769_has_keepalive(self) -> None:
        codec = ProtocolRegistry.get(769)
        cls = codec.registry.get(
            ConnectionState.PLAY, PacketDirection.CLIENTBOUND, 0x26
        )
        assert cls is not None
        assert hasattr(cls, 'keep_alive_id')

    def test_handshake_packet_round_trip(self) -> None:
        from mindpy.protocol.versions.base import HandshakePacket
        pkt = HandshakePacket(
            protocol_version=765,
            server_address='localhost',
            server_port=25565,
            next_state=2,
        )
        raw = pkt.to_bytes(765)
        buf = PacketBuffer(raw)
        # Skip packet ID VarInt
        buf.read_varint()
        decoded = HandshakePacket.decode(buf, 765)
        assert decoded.protocol_version == 765
        assert decoded.server_address == 'localhost'
        assert decoded.server_port == 25565
        assert decoded.next_state == 2


# ---------------------------------------------------------------------------
# Packet encode/decode round-trip
# ---------------------------------------------------------------------------

class TestPacketRoundTrip:
    def test_login_start_round_trip(self) -> None:
        from mindpy.protocol.versions.v47 import LoginStartPacket
        pkt = LoginStartPacket(name='TestBot')
        raw = pkt.to_bytes(47)
        buf = PacketBuffer(raw)
        buf.read_varint()  # packet_id
        decoded = LoginStartPacket.decode(buf, 47)
        assert decoded.name == 'TestBot'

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
        pkt = ChatMessageServerboundPacket(message='Hello world!')
        raw = pkt.to_bytes(47)
        buf = PacketBuffer(raw)
        buf.read_varint()
        decoded = ChatMessageServerboundPacket.decode(buf, 47)
        assert decoded.message == 'Hello world!'
