"""Console progress bar for the application process.

Shows which stage of the run is currently active (profile -> scraping ->
preparing applications) with an overall percentage. Pure standard library;
no extra dependencies.
"""
from __future__ import annotations

import sys
from typing import List, Tuple

# (key, label, weight) - weights describe how much of the total the stage
# contributes; the sum is normalised to 100 %.
STAGES: List[Tuple[str, str, float]] = [
    ("profile", "Loading profile", 5.0),
    ("scraping", "Collecting job postings", 45.0),
    ("applications", "Preparing applications", 50.0),
]

_TOTAL_WEIGHT = sum(weight for _k, _l, weight in STAGES)
_WIDTH = 30


class ApplicationProgress:
    """Tracks the current stage and renders a single-line progress bar.

    Usage:
        p = ApplicationProgress()
        p.begin("scraping")
        ...
        p.update(0.5, note="3/10")   # 50 % through the stage
        p.advance()                  # finish stage, move to the next one
        p.finish()
    """

    def __init__(self, enabled: bool | None = None) -> None:
        if enabled is None:
            enabled = bool(sys.stdout.isatty())
        self.enabled = enabled
        self._index = -1          # index into STAGES
        self._fraction = 0.0      # progress within the current stage
        self._note = ""           # optional extra text (e.g. "3/10")
        self._started = False
        self._finished = False
        self._last_len = 0

    # ------------------------------------------------------------ state --
    def begin(self, stage: str) -> None:
        """Jump to a stage and reset its within-stage progress to 0."""
        for i, (key, _label, _w) in enumerate(STAGES):
            if key == stage:
                self._index = i
                self._fraction = 0.0
                self._note = ""
                self._started = True
                self._render()
                return

    def advance(self) -> None:
        """Complete the current stage and move on to the next."""
        self.update(1.0)
        if self._index < len(STAGES) - 1:
            self._index += 1
            self._fraction = 0.0
            self._note = ""
        self._render()

    def update(self, fraction: float, note: str = "") -> None:
        """Set within-stage progress (0.0 - 1.0) and redraw."""
        if self._index < 0:
            return
        self._fraction = max(0.0, min(1.0, fraction))
        self._note = note
        self._render()

    def finish(self) -> None:
        """Mark everything done and leave the bar at 100 %."""
        if self._index >= 0:
            self._index = len(STAGES) - 1
            self._fraction = 1.0
            self._note = ""
        self._finished = True
        self._render(line_end=True)

    def line(self, text: str) -> None:
        """Print a normal line without destroying the progress bar."""
        self._clear()
        print(text)
        if self.enabled and self._started and not self._finished:
            self._render()

    # ---------------------------------------------------------- render --
    def _overall(self) -> float:
        if self._index < 0:
            return 0.0
        done = sum(weight for _k, _l, weight in STAGES[: self._index])
        _key, _label, weight = STAGES[self._index]
        done += weight * self._fraction
        return done / _TOTAL_WEIGHT

    def clear(self) -> None:
        """Clear the progress bar line (e.g. before prompting the user)."""
        self._clear()

    def _clear(self) -> None:
        if not self.enabled or self._last_len <= 0:
            return
        sys.stdout.write("\r" + " " * self._last_len + "\r")
        sys.stdout.flush()
        self._last_len = 0

    def _render(self, line_end: bool = False) -> None:
        if not self.enabled:
            return
        self._clear()
        overall = self._overall()
        filled = int(round(overall * _WIDTH))
        bar = "#" * filled + "-" * (_WIDTH - filled)
        stage_no = max(self._index + 1, 1)
        label = STAGES[self._index][1] if self._index >= 0 else ""
        text = (f"[{bar}] {overall * 100:>3.0f} %  "
                f"({stage_no}/{len(STAGES)}) {label}")
        if self._note:
            text += f"  {self._note}"
        sys.stdout.write(text)
        sys.stdout.write("\n" if line_end else "\r")
        sys.stdout.flush()
        self._last_len = 0 if line_end else len(text)