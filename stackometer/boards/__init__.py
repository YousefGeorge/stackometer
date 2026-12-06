from .arbeitsagentur import ArbeitsagenturBoard
from .base import AbstractJobBoard, Posting

#: All boards the daily fetch runs, by name.
BOARDS: dict[str, type[AbstractJobBoard]] = {
    ArbeitsagenturBoard.name: ArbeitsagenturBoard,
}

__all__ = ["AbstractJobBoard", "ArbeitsagenturBoard", "BOARDS", "Posting"]
