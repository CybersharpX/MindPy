"""
Protocol version auto-loader.

Importing this package ensures all supported Minecraft protocol versions
are registered in the ProtocolRegistry via their respective modules.

Supported versions:
    47  – Minecraft 1.8
    340 – Minecraft 1.12.2
    754 – Minecraft 1.16.5
    762 – Minecraft 1.19.4
    765 – Minecraft 1.20.4
    769 – Minecraft 1.21+
"""

# Import each module to trigger their ProtocolRegistry.register() calls
from mindpy.protocol.versions import v47    # noqa: F401
from mindpy.protocol.versions import v340   # noqa: F401
from mindpy.protocol.versions import v754   # noqa: F401
from mindpy.protocol.versions import v762   # noqa: F401
from mindpy.protocol.versions import v765   # noqa: F401
from mindpy.protocol.versions import v769   # noqa: F401
