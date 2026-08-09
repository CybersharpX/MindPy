"""
Inventory system for MindPy.

Provides inventory management, equipment, storage, and chest interaction.
"""

from mindpy.inventory.chest import ChestInteraction
from mindpy.inventory.inventory import EquipmentSlot, Inventory, ItemStack, Slot
from mindpy.inventory.manager import InventoryManager

__all__ = [
    "Inventory",
    "EquipmentSlot",
    "ItemStack",
    "Slot",
    "InventoryManager",
    "ChestInteraction",
]
