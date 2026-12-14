
"""Okuma rafları API istek şemaları."""

from typing import Literal

from pydantic import BaseModel, ConfigDict


ShelfStatus = Literal["want", "reading", "read"]


class ReadingShelfUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: ShelfStatus
