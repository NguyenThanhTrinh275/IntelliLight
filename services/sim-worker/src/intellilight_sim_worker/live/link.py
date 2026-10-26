"""CLOUD and FALLBACK of one light (architecture: Live Simulator; glossary 5.8; D-020, D-021).

CLOUD: the light applies the answers of the Policy Service. fallback_after_failures misses in a
row (no valid answer within act_timeout_s) put it in FALLBACK, where it keeps asking without
applying the answers; recover_after_successes answers in a row bring it back to CLOUD.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from intellilight_core.config import CONFIG, CoreConfig
from intellilight_core.ids import Mode


class LinkState(StrEnum):
    CLOUD = "cloud"
    FALLBACK = "fallback"


# How an answer is logged in signal_decision.mode (D-021); a missed step is Mode.FALLBACK
_MODES = {"model": Mode.MODEL, "explore": Mode.MODEL, "binding": Mode.NATIVE,
          "override": Mode.OVERRIDE}  # fmt: skip


def mode_of(source: str) -> Mode:
    return _MODES[source]


@dataclass
class Link:
    state: LinkState = LinkState.CLOUD
    misses: int = 0
    answers: int = 0
    config: CoreConfig = CONFIG

    def record(self, ok: bool) -> LinkState | None:
        """Count one request of the light; return the new state when it changes."""
        if ok:
            self.misses, self.answers = 0, self.answers + 1
            if self.state is LinkState.FALLBACK and (
                self.answers >= self.config.recover_after_successes
            ):
                self.state = LinkState.CLOUD
                return self.state
        else:
            self.misses, self.answers = self.misses + 1, 0
            if self.state is LinkState.CLOUD and (
                self.misses >= self.config.fallback_after_failures
            ):
                self.state = LinkState.FALLBACK
                return self.state
        return None
