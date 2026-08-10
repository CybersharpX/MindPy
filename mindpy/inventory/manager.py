"""
Inventory manager for MindPy.

Manages multiple inventories including player inventory, equipment, and storage.
"""

from mindpy.inventory.inventory import EquipmentSlot, Inventory, ItemStack
from mindpy.logging import get_logger


class InventoryManager:
    """
    Manages all inventories for the bot.

    Handles player inventory, equipment, and coordinates inventory operations.
    """

    def __init__(self):
        """Initialize the inventory manager."""
        self._player_inventory = Inventory(size=36)
        self._equipment: dict[EquipmentSlot, ItemStack | None] = dict.fromkeys(EquipmentSlot)
        self._hotbar_size = 9
        self._selected_hotbar_slot = 0
        self._logger = get_logger(__name__)

    def get_player_inventory(self) -> Inventory:
        """Get the player's main inventory."""
        return self._player_inventory

    @staticmethod
    def _normalize_item_id(item_id: str) -> str:
        return item_id if ":" in item_id else f"minecraft:{item_id}"

    @property
    def slots(self) -> dict[int, object]:
        """Player inventory slots keyed by slot index."""
        return self._player_inventory.slots

    @property
    def items(self) -> list[ItemStack]:
        """Non-empty player inventory item stacks."""
        return self._player_inventory.items

    @property
    def held_item(self) -> ItemStack | None:
        """Item currently held in the main hand."""
        return self.get_held_item()

    def get_equipment(self, slot: EquipmentSlot) -> ItemStack | None:
        """
        Get equipment in a specific slot.

        Args:
            slot: Equipment slot

        Returns:
            Item stack or None
        """
        return self._equipment.get(slot)

    def set_equipment(self, slot: EquipmentSlot, item_stack: ItemStack | None) -> None:
        """
        Set equipment in a specific slot.

        Args:
            slot: Equipment slot
            item_stack: Item stack to equip
        """
        self._equipment[slot] = item_stack

    def equip_item(self, item_stack: ItemStack, slot: EquipmentSlot) -> bool:
        """
        Equip an item in a specific slot.

        Args:
            item_stack: Item stack to equip
            slot: Equipment slot

        Returns:
            True if successful
        """
        # Remove from inventory first
        if self._player_inventory.has_item(item_stack.item_id, item_stack.count):
            self._player_inventory.remove_item(item_stack.item_id, item_stack.count)
            self._equipment[slot] = item_stack
            return True
        return False

    def unequip_item(self, slot: EquipmentSlot) -> ItemStack | None:
        """
        Unequip an item from a slot.

        Args:
            slot: Equipment slot

        Returns:
            Previous item stack or None
        """
        item = self._equipment[slot]
        self._equipment[slot] = None

        if item:
            # Add back to inventory
            self._player_inventory.add_item(item)

        return item

    def get_held_item(self) -> ItemStack | None:
        """Get the item currently held in the main hand."""
        return self._equipment[EquipmentSlot.MAIN_HAND]

    def set_held_item(self, item_stack: ItemStack | None) -> None:
        """
        Set the item held in the main hand.

        Args:
            item_stack: Item stack to hold
        """
        self._equipment[EquipmentSlot.MAIN_HAND] = item_stack

    def select_hotbar_slot(self, slot_index: int) -> bool:
        """
        Select a hotbar slot.

        Args:
            slot_index: Hotbar slot index (0-8)

        Returns:
            True if successful
        """
        if 0 <= slot_index < self._hotbar_size:
            self._selected_hotbar_slot = slot_index

            # Update held item from hotbar
            item = self._player_inventory.get_item(slot_index)
            self._equipment[EquipmentSlot.MAIN_HAND] = item

            return True
        return False

    async def select(self, slot_index: int) -> bool:
        """Select a hotbar slot asynchronously."""
        return self.select_hotbar_slot(slot_index)

    async def drop(self, slot_index: int, count: int | None = None) -> ItemStack | None:
        """Drop some or all items from a player inventory slot."""
        item = self._player_inventory.get_item(slot_index)
        if item is None:
            return None
        if count is None or count >= item.count:
            return self._player_inventory.get_slot(slot_index).clear()
        return item.split(count)

    async def drop_item(self, item_id: str, count: int = 1) -> int:
        """Drop a number of items by identifier."""
        normalized = self._normalize_item_id(item_id)
        remaining, _ = self._player_inventory.remove_item(normalized, count)
        return count - remaining

    async def move(self, source_slot: int, target_slot: int) -> bool:
        """Move/swap two inventory slots."""
        return self._player_inventory.swap_slots(source_slot, target_slot)

    def get_selected_hotbar_slot(self) -> int:
        """Get the currently selected hotbar slot."""
        return self._selected_hotbar_slot

    def get_hotbar_item(self, slot_index: int) -> ItemStack | None:
        """
        Get the item in a hotbar slot.

        Args:
            slot_index: Hotbar slot index

        Returns:
            Item stack or None
        """
        return self._player_inventory.get_item(slot_index)

    def count_item(self, item_id: str) -> int:
        """
        Count total items across all inventories.

        Args:
            item_id: Item ID to count

        Returns:
            Total count
        """
        normalized = self._normalize_item_id(item_id)
        total = self._player_inventory.count_item(normalized)

        for item in self._equipment.values():
            if item and item.item_id == normalized:
                total += item.count

        return total

    def count(self, item_id: str) -> int:
        """Count matching items across inventory and equipment."""
        return self.count_item(item_id)

    def has_item(self, item_id: str, count: int = 1) -> bool:
        """
        Check if the bot has enough of an item.

        Args:
            item_id: Item ID to check
            count: Required count

        Returns:
            True if has enough
        """
        return self.count_item(item_id) >= count

    def contains(self, item_id: str, count: int = 1) -> bool:
        """Return True when the inventory contains at least ``count`` items."""
        return self.has_item(item_id, count)

    def find_item(self, item_id: str) -> ItemStack | None:
        """
        Find an item across all inventories.

        Args:
            item_id: Item ID to find

        Returns:
            Item stack or None
        """
        # Check player inventory
        normalized = self._normalize_item_id(item_id)
        slot = self._player_inventory.find_item(normalized)
        if slot is not None:
            return self._player_inventory.get_item(slot)

        # Check equipment
        for item in self._equipment.values():
            if item and item.item_id == normalized:
                return item

        return None

    def find(self, item_id: str) -> ItemStack | None:
        """Find the first item stack matching an identifier."""
        return self.find_item(item_id)

    def get_armor_rating(self) -> int:
        """
        Calculate total armor rating.

        Returns:
            Total armor points
        """
        armor_points = {
            "leather_helmet": 1,
            "leather_chestplate": 3,
            "leather_leggings": 2,
            "leather_boots": 1,
            "golden_helmet": 2,
            "golden_chestplate": 5,
            "golden_leggings": 3,
            "golden_boots": 1,
            "chainmail_helmet": 2,
            "chainmail_chestplate": 5,
            "chainmail_leggings": 4,
            "chainmail_boots": 1,
            "iron_helmet": 2,
            "iron_chestplate": 6,
            "iron_leggings": 5,
            "iron_boots": 2,
            "diamond_helmet": 3,
            "diamond_chestplate": 8,
            "diamond_leggings": 6,
            "diamond_boots": 3,
            "netherite_helmet": 3,
            "netherite_chestplate": 8,
            "netherite_leggings": 6,
            "netherite_boots": 3,
            "turtle_helmet": 2,
        }
        rating = 0
        for slot in [
            EquipmentSlot.HEAD,
            EquipmentSlot.CHEST,
            EquipmentSlot.LEGS,
            EquipmentSlot.FEET,
        ]:
            item = self._equipment[slot]
            if item:
                short_name = item.item_id.removeprefix("minecraft:")
                rating += armor_points.get(short_name, 0)
        return rating

    def get_inventory_summary(self) -> dict[str, any]:
        """
        Get a summary of all inventories.

        Returns:
            Dictionary with inventory summary
        """
        return {
            "player_inventory": {
                "size": self._player_inventory.get_size(),
                "used": self._player_inventory.get_used_slots(),
                "empty": self._player_inventory.get_empty_slots(),
            },
            "equipment": {
                slot.value: str(item) if item else None for slot, item in self._equipment.items()
            },
            "selected_hotbar_slot": self._selected_hotbar_slot,
        }

    def __repr__(self) -> str:
        return f"InventoryManager(inventory={self._player_inventory})"
