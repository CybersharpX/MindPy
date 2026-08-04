# MindPy Architecture

MindPy is built around **clean architecture**, **async-first design**, and a **native Minecraft protocol layer**. This document explains the system structure, data flow, and design decisions.

---

## Layer overview

```
┌─────────────────────────────────────────────────────┐
│                    CLI / API Layer                  │
│          mindpy run / REST API / WebSocket          │
└───────────────────────┬─────────────────────────────┘
                        │
┌───────────────────────▼─────────────────────────────┐
│                     Bot Layer                       │
│   Bot ─ BotState ─ PluginManager ─ EventBus         │
└───────────────────────┬─────────────────────────────┘
                        │
┌───────────────────────▼─────────────────────────────┐
│               Protocol Layer (NEW in v0.2)          │
│  MinecraftConnection ─ LoginOrchestrator            │
│  ProtocolRegistry ─ PacketRegistry                  │
│  Encryption (AES-128-CFB8) ─ Compression (zlib)     │
│  Microsoft OAuth2 ─ Xbox ─ Minecraft auth           │
└───────────────────────┬─────────────────────────────┘
                        │
┌───────────────────────▼─────────────────────────────┐
│                   Domain Layer                      │
│  Navigation ─ Inventory ─ Crafting ─ Mining         │
│  AI / LLM ─ Memory ─ Goals ─ Tasks ─ Skills         │
└───────────────────────┬─────────────────────────────┘
                        │
┌───────────────────────▼─────────────────────────────┐
│                  World Layer (numpy)                │
│  ChunkManager (uint16 arrays) ─ BlockRegistry       │
│  EntityManager ─ SpatialIndex (3-D grid)            │
└─────────────────────────────────────────────────────┘
```

---

## Design principles

| Principle | Application |
|---|---|
| **Async-first** | All I/O uses `asyncio`; no blocking calls in the event loop |
| **Zero global state** | Every dependency is injected; no module-level singletons |
| **Event-driven** | Components communicate only via `EventBus`; never call each other directly |
| **Protocol purity** | No external MC libraries; all packet logic lives in `mindpy.protocol` |
| **Version agnostic** | `ProtocolRegistry` resolves closest-match version automatically |
| **Memory efficient** | World uses numpy `uint16` arrays — >90% smaller than dict-based storage |

---

## Protocol layer (`mindpy.protocol`)

The protocol layer is the core innovation in v0.2. It is a complete asyncio-native implementation of the Minecraft Java Edition wire protocol.

### Connection state machine

```
HANDSHAKING ──→ STATUS (ping only)
HANDSHAKING ──→ LOGIN ──→ [CONFIGURATION] ──→ PLAY
```

`LoginOrchestrator` drives this state machine:

1. Sends `HandshakePacket` (next_state=2)
2. Sends `LoginStartPacket` (username)
3. Reads server responses in a loop:
   - `0x00` DisconnectLogin → raise `LoginError`
   - `0x01` EncryptionRequest → perform RSA + SHA1 + Mojang session auth → send `EncryptionResponse` → enable AES-128-CFB8
   - `0x03` SetCompression → enable zlib
   - `0x02` LoginSuccess → transition to PLAY, start `_read_loop`
4. `MinecraftConnection._read_loop` then continuously reads packets and dispatches to registered handlers.

### Packet encoding

Every packet implements:

```python
class Packet(ABC):
    packet_id: int           # class variable
    state: ConnectionState   # class variable
    direction: PacketDirection  # class variable

    def to_bytes(self, protocol_version: int) -> bytes:
        """Returns VarInt(packet_id) + encode() output."""

    @abstractmethod
    def encode(self, buf: PacketBuffer, protocol_version: int) -> None:
        """Write fields into buf."""

    @classmethod
    @abstractmethod
    def decode(cls, buf: PacketBuffer, protocol_version: int) -> 'Packet':
        """Read fields from buf."""
```

### Version registry

```python
from mindpy.protocol.codec import ProtocolRegistry

codec = ProtocolRegistry.get(769)       # exact match
codec = ProtocolRegistry.get(770)       # falls back to 769 (closest ≤ 770)
codec = ProtocolRegistry.get(10)        # raises ValueError (below 47)

codec.registry.get(
    ConnectionState.PLAY,
    PacketDirection.CLIENTBOUND,
    0x26,                               # KeepAlive in 1.21
)  # → KeepAliveClientboundPacket class
```

### Encryption & compression

```
send_packet():
  body = VarInt(packet_id) + fields
  if compression_enabled:
      frame = VarInt(uncompressed_len) + zlib.compress(body)
  else:
      frame = body
  wire = VarInt(len(frame)) + frame
  if encryption_enabled:
      wire = AesCfb8.encrypt(wire)
  writer.write(wire)

_read_raw_packet():
  length = VarInt.read_async(reader)
  raw = reader.readexactly(length)
  if encryption_enabled: raw = AesCfb8.decrypt(raw)
  if compression_enabled:
      data_length = VarInt.read(raw)
      raw = zlib.decompress(remaining) if data_length > 0 else remaining
  packet_id = VarInt.read(raw)
```

---

## Event bus (`mindpy.events`)

### Deadlock-free dispatch

The bus uses a worker task + queue pattern:

```
publish(event) ──→ asyncio.Queue ──→ _worker task ──→ _dispatch(event)
```

`_dispatch` snapshots handler lists **under lock**, then calls them **outside the lock**, preventing re-entrant deadlocks when a handler publishes another event.

### Wildcard matching

Subscription patterns are matched with `fnmatch`:

```
"bot.*"      matches  "bot.connected", "bot.health_changed", ...
"player.*"   matches  "player.joined", "player.chat", ...
"*"          matches  everything
```

### SubscriptionToken

`subscribe()` returns a `SubscriptionToken` that can be used to cancel the subscription:

```python
token = bus.subscribe("chat.message", handler)
token.cancel()

# or as context manager
with bus.subscribe("chat.message", handler):
    await some_work()
# handler automatically unsubscribed here
```

### `@handler` decorator

For class-based components, use the `@handler` decorator:

```python
from mindpy.events import handler
from mindpy.events.event import EventPriority

class MyPlugin:
    @handler("chat.message", priority=EventPriority.HIGH)
    async def on_chat(self, event: Event) -> None:
        ...

# Register all @handler methods on the instance
bot.event_bus.register_handlers(my_plugin_instance)
```

---

## World layer (`mindpy.world`)

### Chunk storage

Each 16×16×16 section is stored as a `numpy.ndarray` of shape `(16, 16, 16)` with `dtype=uint16`. Block states are packed as global palette IDs.

```
Memory comparison for a 10-chunk-radius loaded area (≈4,000 sections):

  Old (dict)    → ≈ 580 MB  (each block entry = Python object ~145 bytes)
  New (numpy)   → ≈   8 MB  (each block = 2 bytes uint16)
```

Queries:

```python
from mindpy.world.chunks import ChunkManager

chunk_mgr = ChunkManager()
state_id = chunk_mgr.get_block(x=100, y=64, z=200)
chunk_mgr.set_block(x=100, y=64, z=200, state_id=1)  # stone
```

### Spatial entity index

Entities are indexed in a 3-D grid (default cell size 16 blocks). `entities_in_radius` runs a bounding-box pre-filter then Euclidean refinement:

```python
from mindpy.world.spatial import SpatialIndex

index = SpatialIndex(cell_size=16)
index.insert(entity_id=42, x=100.0, y=64.0, z=200.0)
nearby = index.entities_in_radius(x=100.0, y=64.0, z=200.0, radius=32.0)
```

---

## Bot layer (`mindpy.bot`)

### connect() sequence

```
Bot.connect()
  ├─ ProtocolRegistry.get(protocol_version)   # resolve codec
  ├─ MinecraftConnection.connect()            # TCP open
  ├─ _register_packet_handlers(conn)         # wire Play-state handlers
  ├─ LoginOrchestrator.login()               # HANDSHAKING → LOGIN → PLAY
  │    └─ conn.start_reading()               # background read loop
  ├─ event_bus.start()                       # event worker task
  └─ event_bus.publish(BOT_CONNECTED)
```

### Packet handler registration

`_register_packet_handlers` inspects the codec for each version-specific packet ID and registers:

| Packet | Handler effect |
|---|---|
| `KeepAliveClientbound` | Auto-responds with matching ID |
| `PlayerPositionAndLook` | Applies relative-flag bitmask; sends TeleportConfirm |
| `UpdateHealth` | Updates `state.health/hunger/saturation`; fires `BOT_DIED` at 0 HP |
| `JoinGame` | Caches `entity_id`, `game_mode` |
| `ChatMessage`/`SystemChatMessage` | Publishes `chat.message` event |
| `DisconnectPlay` | Sets `state.connected=False`, publishes `bot.disconnected` |

### Reconnect strategy

```
delay(attempt) = min(base * 2^(attempt-1), 60.0) ± 5% jitter
```

Attempts 1–5 with delays: 5s, 10s, 20s, 40s, 60s (±jitter). After all attempts, publishes `bot.error`.

---

## Memory & AI layers

### Memory hierarchy

```
MemoryManager
├─ WorkingMemory      volatile key-value  (current task context)
├─ ShortTermMemory    TTL-based events    (recent observations)
├─ LongTermMemory     persistent facts    (JSON/SQLite backed)
├─ ConversationMemory chat history        (LLM message list)
├─ WorldMemory        block / biome facts
├─ PlayerMemory       player tracking
├─ TaskMemory         task history & stats
└─ KnowledgeBase      structured triples  (subject, predicate, object)
```

### AI agent decision loop

```
AgentContext  (position, health, inventory, …)
       │
       ▼
AIAgent.decide()
  1. Format context → system + user messages
  2. LLMManager.generate(messages)       ← OpenAI / Anthropic / Gemini / Ollama
  3. Parse response
  4. If tool calls present → execute tools → append results → re-generate
  5. Store interaction in ConversationMemory
  6. Return decision string
```

---

## Plugin system

Plugins are discovered automatically from the `plugins/` directory or registered programmatically:

```python
from mindpy.plugins import Plugin, PluginMetadata, PluginManager

class ChatLogPlugin(Plugin):
    @property
    def metadata(self) -> PluginMetadata:
        return PluginMetadata(
            name="chat_log",
            version="1.0.0",
            description="Log all chat to a file",
            dependencies=[],
        )

    async def on_enable(self) -> None:
        self.event_bus.subscribe("chat.message", self._on_chat)

    async def on_disable(self) -> None:
        pass   # SubscriptionToken handles cleanup

    async def _on_chat(self, event: Event) -> None:
        with open("chat.log", "a") as f:
            f.write(f"{event.data['raw']}\n")
```

---

## Data flow diagrams

### Incoming packet → event

```
TCP stream
  → MinecraftConnection._read_loop
  → _read_raw_packet()          (decrypt, decompress, VarInt frame)
  → PacketRegistry.decode()     (instantiate typed Packet object)
  → connection._dispatch(pkt)   (call registered packet handlers)
  → bot._handle_* handler       (update BotState)
  → event_bus.publish(Event)    (broadcast to subscribers)
  → user handlers               (your @bot.on() callbacks)
```

### Outgoing action → wire

```
await bot.chat("Hello")
  → ProtocolRegistry.get(version).registry.get(PLAY, SB, 0x01)
  → ChatMessageServerboundPacket(message="Hello")
  → connection.send_packet(pkt)
      → pkt.to_bytes() → compress → encrypt → writer.write()
```

---

## Performance notes

- **No blocking I/O** — all TCP, file, and HTTP operations use `asyncio`.
- **Packet read loop** runs as a background `asyncio.Task`; never blocks the event bus.
- **Event bus** uses a dedicated worker task with a `asyncio.Queue`; publishing is always O(1) enqueue.
- **World queries** use numpy vectorised slicing — no Python loops over block arrays.
- **Entity radius queries** use a cell grid pre-filter (O(k) where k = entities in neighbouring cells).
- **Reconnect jitter** prevents thundering herd when multiple bots reconnect simultaneously.
