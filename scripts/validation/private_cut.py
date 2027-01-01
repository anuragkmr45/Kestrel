"""Test-only adapter boundary. No HTTP or user-accessible means of selecting a fault."""

import time
from pathlib import Path

from apps import board_service
from apps.board_bi import Native
from src.kestrel.domain.dashboard import Pending


class Cut(Native):
    def issue(self, intent, history, wire):
        def pause(side):
            selected = Path("/tmp", side + "-" + intent.step)
            if selected.exists():
                selected.rename("/tmp/interrupt")
                # A late test controller must never allow an unverified send.
                time.sleep(8)
                raise Pending

        pause("before")
        super().issue(intent, history, wire)
        pause("after")


if __name__ == "__main__":
    board_service.Native = Cut
    board_service.main()
