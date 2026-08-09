"""
Skills system for MindPy.

Provides reusable high-level behaviors for the bot.
"""

from mindpy.skills.registry import SkillRegistry
from mindpy.skills.skill import Skill, SkillState

__all__ = [
    "Skill",
    "SkillState",
    "SkillRegistry",
]
