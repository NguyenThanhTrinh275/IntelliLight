"""Signal controller: the only code that changes a light (invariant 6; architecture: Ba bộ phận
bên trong worker, Ngữ nghĩa pha và hành động).

A controlled light runs the program `rl`, a static copy of its native program in which green
phases never end by themselves: KEEP leaves the green running, NEXT moves to the phase after the
green, and SUMO then plays the native yellow and all-red and starts the next green. The program
is installed at a phase boundary, so no yellow is cut. The controller applies the forced action
at forced points and refuses a request that breaks min or max green (D-016).

In Live a light leaves rl for its native program in FALLBACK or under an override, and comes
back later (D-020, D-043). Both switches happen at a green boundary: the last second of the
yellow or all-red that precedes a green, once that transition has run its native duration. The
switch starts the next green in the other program right there, so no transition is cut and no
green gets longer than its program allows.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Protocol

from intellilight_core.config import CONFIG, CoreConfig
from intellilight_core.phases import FORCED_ACTION, Action, ForcedReason, forced_reason, is_green

from .tracker import GreenState, green_state

RL_PROGRAM = "rl"
_STATIC = 0  # tlLogic type static (libsumo.constants.TRAFFICLIGHT_TYPE_STATIC)


class TrafficLightApi(Protocol):
    """The part of libsumo.trafficlight the controller uses."""

    Logic: Any
    Phase: Any

    def getAllProgramLogics(self, tls_id: str) -> Sequence[Any]: ...  # noqa: N802
    def getProgram(self, tls_id: str) -> str: ...  # noqa: N802
    def setProgram(self, tls_id: str, program_id: str) -> None: ...  # noqa: N802
    def setProgramLogic(self, tls_id: str, logic: Any) -> None: ...  # noqa: N802
    def getPhase(self, tls_id: str) -> int: ...  # noqa: N802
    def setPhase(self, tls_id: str, index: int) -> None: ...  # noqa: N802
    def setPhaseDuration(self, tls_id: str, duration: float) -> None: ...  # noqa: N802
    def getSpentDuration(self, tls_id: str) -> float: ...  # noqa: N802


@dataclass(frozen=True)
class Applied:
    action: Action
    rejected_reason: ForcedReason | None  # null unless a request broke min or max green


class SignalController:
    def __init__(
        self, tl: TrafficLightApi, tls_id: str, green: Sequence[int], config: CoreConfig = CONFIG
    ) -> None:
        self.tl = tl
        self.tls_id = tls_id
        self.green_indices = tuple(green)  # tlLogic indices of the green phases
        self.config = config
        self.native_program: str | None = None
        self._native_durations: tuple[float, ...] = ()
        self._native_min: tuple[float, ...] = ()
        self._rl_phases: list[Any] = []

    def install(self) -> None:
        """Switch the light from its native program to `rl`, at a phase boundary (t = 0)."""
        spent = self.tl.getSpentDuration(self.tls_id)
        if spent != 0:
            raise RuntimeError(
                f"{self.tls_id}: install the rl program on a phase boundary, not {spent} s in"
            )
        current = self.tl.getProgram(self.tls_id)
        native = next(
            logic
            for logic in self.tl.getAllProgramLogics(self.tls_id)
            if logic.programID == current
        )
        # A green lasts until the controller ends it; max green + 5 s is only a safety net, as
        # the controller forces NEXT at the last grid point that keeps green <= max green
        never = float(self.config.max_green_s + self.config.decision_period_s)
        phases = [
            self.tl.Phase(never if is_green(p.state) else p.duration, p.state)
            for p in native.phases
        ]
        if [i for i, p in enumerate(phases) if is_green(p.state)] != list(self.green_indices):
            raise ValueError(f"{self.tls_id}: green phases differ from the static map")
        self.native_program = current
        self._native_durations = tuple(float(p.duration) for p in native.phases)
        self._native_min = tuple(
            float(p.minDur) if p.minDur > 0 else float(p.duration) for p in native.phases
        )
        self._rl_phases = phases
        phase = self.tl.getPhase(self.tls_id)
        self.tl.setProgramLogic(self.tls_id, self.tl.Logic(RL_PROGRAM, _STATIC, phase, phases))

    @property
    def on_rl(self) -> bool:
        return self.tl.getProgram(self.tls_id) == RL_PROGRAM

    def _next_green(self) -> int | None:
        """The green that starts after this second, at a green boundary; else None."""
        phase = self.tl.getPhase(self.tls_id)
        if phase in self.green_indices:
            return None
        if self.tl.getSpentDuration(self.tls_id) < self._native_durations[phase]:
            return None
        following = (phase + 1) % len(self._native_durations)
        return following if following in self.green_indices else None

    def at_green_boundary(self) -> bool:
        if self.native_program is None:
            raise RuntimeError(f"{self.tls_id}: install the rl program first")
        return self._next_green() is not None

    def _boundary(self, to_rl: bool) -> int:
        if self.native_program is None:
            raise RuntimeError(f"{self.tls_id}: install the rl program first")
        if self.on_rl == to_rl:
            raise RuntimeError(f"{self.tls_id}: already on {'rl' if to_rl else 'native'}")
        green = self._next_green()
        if green is None:
            raise RuntimeError(f"{self.tls_id}: switch programs only at a green boundary")
        return green

    def to_native(self) -> None:
        """Leave rl for the native program, which starts the next green (FALLBACK, override)."""
        green = self._boundary(to_rl=False)
        self.tl.setProgram(self.tls_id, self.native_program)
        self.tl.setPhase(self.tls_id, green)
        # An actuated program times this green from its own last switch, made before rl took
        # over, and would end it early; give it its native minimum (>= 15 s, D-038)
        self.tl.setPhaseDuration(self.tls_id, self._native_min[green])

    def to_rl(self) -> None:
        """Take the light back from its native program as the next green starts (CLOUD)."""
        green = self._boundary(to_rl=True)
        # rl exists since install(); setting its logic again would not make it active in SUMO
        self.tl.setProgram(self.tls_id, RL_PROGRAM)
        self.tl.setPhase(self.tls_id, green)

    def default_action(self, state: GreenState) -> Action:
        """No answer in time (D-020): KEEP while the green is shorter than its native duration."""
        native = self._native_durations[self.green_indices[state.phase_index]]
        return Action.KEEP if state.green_elapsed < native else Action.NEXT

    def green(self) -> GreenState | None:
        """The green the light shows now, or None during yellow and all-red."""
        return green_state(
            self.green_indices,
            self.tl.getPhase(self.tls_id),
            self.tl.getSpentDuration(self.tls_id),
        )

    def apply(self, state: GreenState, requested: Action | None) -> Applied:
        """Apply an action at a grid point in green; requested is None exactly at forced points."""
        if self.native_program is None:
            raise RuntimeError(f"{self.tls_id}: install the rl program first")
        if not self.on_rl:
            raise RuntimeError(f"{self.tls_id}: the native program decides by itself")
        forced = forced_reason(state.green_elapsed, self.config)
        if requested is None and forced is None:
            raise ValueError(f"{self.tls_id}: a decision point needs a requested action")
        rejected = None
        if forced is None:
            action = requested
        else:
            action = FORCED_ACTION[forced]
            if requested is not None and requested is not action:
                rejected = forced
        if action is Action.NEXT:
            phase = self.tl.getPhase(self.tls_id)
            self.tl.setPhase(self.tls_id, (phase + 1) % len(self._rl_phases))
        return Applied(action, rejected)
