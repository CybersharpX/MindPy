"""
Version-specific packet definitions.

Each module registers its packets with the ProtocolRegistry.
Import this package to load all version registries.
"""

from mindpy.protocol.versions import v47, v340, v754, v762, v765, v769

__all__ = ['v47', 'v340', 'v754', 'v762', 'v765', 'v769']
