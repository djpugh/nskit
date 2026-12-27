"""Hook component."""
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

from pydantic import BaseModel

HookResult = Tuple[Path, Dict[str, Any]]


class Hook(ABC, BaseModel):
    """Hook component."""

    @abstractmethod
    def call(self, recipe_path: Path, context: Dict[str, Any]) -> Optional[HookResult]:
        """Return None or a ``(recipe_path, context)`` tuple."""
        raise NotImplementedError()

    def __call__(self, recipe_path: Path, context: Dict[str, Any]) -> HookResult:
        """Call the hook and return a ``(recipe_path, context)`` tuple."""
        hook_result = self.call(recipe_path, context)
        if hook_result:
            recipe_path, context = hook_result
        return recipe_path, context
