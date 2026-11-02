"""Slot queue of a project (feature 028, contracts/api-and-events.md).

Items waiting for a free runner slot (`waiting_slot`), in dispatch order; `position` starts at 1 and
is global to the project. Cards `queued` (no runner online) are not part of it.
"""

import uuid
from typing import Literal

from pydantic import BaseModel


class SlotQueueItem(BaseModel):
    kind: Literal["card", "stage"]
    card_id: uuid.UUID | None = None
    board_id: uuid.UUID | None = None
    delivery_id: uuid.UUID | None = None
    phase: str | None = None
    position: int


class SlotQueueRead(BaseModel):
    items: list[SlotQueueItem]
