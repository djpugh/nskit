"""Namespace Validator for validating if a name is in a namespace."""

import re
import sys
from enum import Enum
from typing import Optional, Union

from pydantic import ValidationInfo, field_validator

from nskit.common.configuration import BaseConfiguration

if sys.version_info.major <= 3 and sys.version_info.minor <= 11:
    from typing_extensions import TypeAliasType
else:
    from typing import TypeAliasType

REPO_SEPARATOR = "-"
_DELIMITERS = [".", ",", "-"]

NamespaceOptionsType = TypeAliasType("NamespaceOptionsType", list[Union[str, dict[str, "NamespaceOptionsType"]]])


class ValidationEnum(Enum):
    """Enum for validation level."""

    strict = "2"
    warn = "1"
    none = "0"


class NamespaceValidator(BaseConfiguration):
    """Namespace Validator object."""

    options: Optional[NamespaceOptionsType]
    repo_separator: str = REPO_SEPARATOR
    delimiters: list[str] = _DELIMITERS

    __delimiters_regexp = None
    # Validate delimiters to add repo_separator

    @field_validator("delimiters", mode="after")
    @classmethod
    def _validate_repo_separator_in_delimiters(cls, v: list[str], info: ValidationInfo):
        if info.data["repo_separator"] not in v:
            v.append(info.data["repo_separator"])
        return v

    @property
    def _delimiters_regexp(self):
        if self.__delimiters_regexp is None:
            self.__delimiters_regexp = "|".join(map(re.escape, self.delimiters))
        return self.__delimiters_regexp

    def to_parts(self, name: str):
        """Break the name into the namespace parts."""
        if self.options:
            return re.split(self._delimiters_regexp, name)
        return [name]

    def to_repo_name(self, name: str):
        """Convert the name to the appropriate name with a given repo separator."""
        return self.repo_separator.join(self.to_parts(name))

    def validate_name(self, proposed_name: str):
        """Validate a proposed name."""
        name_parts = self.to_parts(proposed_name)
        if self.options:
            result, message = self._validate_level(name_parts, self.options)
            message = message.format(key="<root>")
        else:
            result = True
            message = "no constraints set"
        return result, message

    @staticmethod
    def _level_names(partial_namespace: NamespaceOptionsType) -> list[str]:
        """Return the names allowed at this level: plain names and the keys of nested levels."""
        return [name for entry in partial_namespace for name in (entry if isinstance(entry, dict) else [entry])]

    @staticmethod
    def _match(part: str, partial_namespace: NamespaceOptionsType) -> tuple[bool, Optional[NamespaceOptionsType]]:
        """Find the first entry matching ``part``.

        Returns ``(matched, sub_levels)``. ``sub_levels`` is ``None`` for a plain name, which
        accepts anything after it, and the nested options for a level with sub-levels.
        """
        for entry in partial_namespace:
            if isinstance(entry, dict):
                if part in entry:
                    return True, entry[part]
            elif entry == part:
                return True, None
        return False, None

    def _validate_level(self, name_parts: list[str], partial_namespace: NamespaceOptionsType):
        allowed = self._level_names(partial_namespace)
        if not name_parts:
            # The name stopped at a level that has sub-levels, e.g. "a" when "a" requires "a-b".
            return False, f"Incomplete name for {{key}}: expected one of {', '.join(allowed)}"
        part = name_parts[0]
        matched, sub_levels = self._match(part, partial_namespace)
        if not matched:
            return (
                False,
                f"Does not match valid names for {{key}}: {', '.join(allowed)}, with delimiters: {self.delimiters}",
            )
        if sub_levels is None:
            return True, "ok"
        result, message = self._validate_level(name_parts[1:], sub_levels)
        return result, message if result else message.format(key=part)
