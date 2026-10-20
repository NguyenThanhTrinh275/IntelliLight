"""Signal controller (invariant 6, D-016): the only code that changes a light.

Every timeline check samples the light each second, independently of the controller, and
checks what really happened: greens last [min green, max green] and end on the 5 s grid, yellow
and all-red keep their native durations, and phases follow the native order.
"""

from __future__ import annotations

import gzip
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

import pytest

from intellilight_core.config import CONFIG
from intellilight_core.phases import Action, ForcedReason, forced_reason, green_phases, is_green
from intellilight_sim_worker.worker.controller import RL_PROGRAM, SignalController

PERIOD, MIN_G, MAX_G = CONFIG.decision_period_s, CONFIG.min_green_s, CONFIG.max_green_s
DBP = Path(__file__).resolve().parents[3] / "scenarios" / "dbp" / "net.xml.gz"


# --- a fake trafficlight API with SUMO's phase timing ------------------------------------------


@dataclass
class FakePhase:
    duration: float
    state: str
    minDur: float = -1  # noqa: N815 (SUMO names)
    maxDur: float = -1  # noqa: N815


@dataclass
class FakeLogic:
    programID: str  # noqa: N815
    type: int
    currentPhaseIndex: int  # noqa: N815
    phases: list[FakePhase] = field(default_factory=list)


class FakeTrafficLight:
    """One light; the phase shown at t has run t - start seconds and ends once past duration."""

    Logic = FakeLogic
    Phase = FakePhase

    def __init__(self, tls_id: str, phases: list[FakePhase], spent: float = 0.0) -> None:
        self.tls_id = tls_id
        self.logics = {"0": FakeLogic("0", 3, 0, phases)}
        self.program = "0"
        self.phase = 0
        self.time = 0.0
        self.start = -spent

    def _check(self, tls_id: str) -> None:
        assert tls_id == self.tls_id

    def advance(self, t: float) -> None:
        self.time = t
        phases = self.logics[self.program].phases
        while self.time - self.start > phases[self.phase].duration:
            self.start += phases[self.phase].duration
            self.phase = (self.phase + 1) % len(phases)

    def getAllProgramLogics(self, tls_id: str) -> list[FakeLogic]:  # noqa: N802
        self._check(tls_id)
        return list(self.logics.values())

    def getProgram(self, tls_id: str) -> str:  # noqa: N802
        self._check(tls_id)
        return self.program

    def setProgramLogic(self, tls_id: str, logic: FakeLogic) -> None:  # noqa: N802
        self._check(tls_id)
        self.logics[logic.programID] = logic
        self.program = logic.programID
        self.phase = logic.currentPhaseIndex
        self.start = self.time

    def getPhase(self, tls_id: str) -> int:  # noqa: N802
        self._check(tls_id)
        return self.phase

    def setPhase(self, tls_id: str, index: int) -> None:  # noqa: N802
        self._check(tls_id)
        self.phase = index
        self.start = self.time

    def getSpentDuration(self, tls_id: str) -> float:  # noqa: N802
        self._check(tls_id)
        return self.time - self.start


def native_phases(n_green: int, all_red: bool = True) -> list[FakePhase]:
    """n green phases, each followed by a 3 s yellow and (optionally) a 2 s all-red."""
    width = 2 * n_green
    phases = []
    for k in range(n_green):
        green = "".join("G" if i // 2 == k else "r" for i in range(width))
        phases.append(FakePhase(30.0, green, 15.0, 50.0))
        phases.append(FakePhase(3.0, green.replace("G", "y")))
        if all_red:
            phases.append(FakePhase(2.0, "r" * width))
    return phases


# --- timeline sampled every second --------------------------------------------------------------


@dataclass(frozen=True)
class Segment:
    phase: int
    end: int  # last second sampled in this phase
    duration: float  # time spent in the phase at its last sample


def drive(
    tl,
    controllers: list[SignalController],
    choose: Callable[[str, int], Action],
    step: Callable[[int], None],
    end_s: int,
) -> dict[str, list[Segment]]:
    """Sample every light each second, then let the controllers act on the 5 s grid."""
    samples: dict[str, list[tuple[int, int, float]]] = {c.tls_id: [] for c in controllers}
    for t in range(1, end_s + 1):
        step(t)
        for c in controllers:
            samples[c.tls_id].append((t, tl.getPhase(c.tls_id), tl.getSpentDuration(c.tls_id)))
        if t % PERIOD:
            continue
        for c in controllers:
            green = c.green()
            if green is None:
                continue
            requested = None if forced_reason(green.green_elapsed) else choose(c.tls_id, t)
            applied = c.apply(green, requested)
            assert applied.rejected_reason is None
    out = {}
    for tls_id, rows in samples.items():
        segments, current = [], None
        for t, phase, spent in rows:
            if current is not None and phase != current[0]:
                segments.append(Segment(*current))
            current = (phase, t, spent)
        out[tls_id] = segments  # the last, unfinished segment is left out
    return out


def check_timeline(segments: list[Segment], states: list[str], native: list[float]) -> list[float]:
    """Assert the invariants and return the green durations."""
    assert len(segments) > 10
    greens = []
    for previous, segment in zip(segments, segments[1:], strict=False):
        assert segment.phase == (previous.phase + 1) % len(states), "phases skip native order"
    for segment in segments[1:]:  # the first segment started before sampling
        if is_green(states[segment.phase]):
            assert MIN_G <= segment.duration <= MAX_G, segment
            assert segment.end % PERIOD == 0, f"green ended off the grid: {segment}"
            greens.append(segment.duration)
        else:
            assert segment.duration == native[segment.phase], f"transition changed: {segment}"
    return greens


# --- fake light: one rule at a time -------------------------------------------------------------


@pytest.mark.parametrize("n_green", [2, 3, 4])
def test_rl_program_copies_native_but_greens_never_end_alone(n_green: int) -> None:
    phases = native_phases(n_green)
    tl = FakeTrafficLight("T", phases)
    controller = SignalController(tl, "T", green_phases([p.state for p in phases]))
    controller.install()
    assert tl.getProgram("T") == RL_PROGRAM
    rl = tl.logics[RL_PROGRAM]
    assert rl.type == 0 and rl.currentPhaseIndex == 0
    assert [p.state for p in rl.phases] == [p.state for p in phases]
    for native, copy in zip(phases, rl.phases, strict=True):
        if is_green(native.state):
            assert copy.duration > MAX_G  # only the controller ends a green
        else:
            assert copy.duration == native.duration  # yellow and all-red stay native


def test_install_only_on_a_phase_boundary() -> None:
    phases = native_phases(2)
    tl = FakeTrafficLight("T", phases, spent=7.0)
    with pytest.raises(RuntimeError, match="boundary"):
        SignalController(tl, "T", green_phases([p.state for p in phases])).install()


@pytest.mark.parametrize(
    ("elapsed", "requested", "action", "rejected"),
    [
        (9, None, Action.KEEP, None),  # forced min_green point: not asked
        (116, None, Action.NEXT, None),  # forced max_green point
        (10, Action.NEXT, Action.NEXT, None),
        (115, Action.KEEP, Action.KEEP, None),
        (5, Action.NEXT, Action.KEEP, ForcedReason.MIN_GREEN),  # a bug upstream: refused
        (118, Action.KEEP, Action.NEXT, ForcedReason.MAX_GREEN),
    ],
)
def test_apply_enforces_min_and_max_green(
    elapsed: int, requested: Action | None, action: Action, rejected: ForcedReason | None
) -> None:
    phases = native_phases(3)
    tl = FakeTrafficLight("T", phases)
    controller = SignalController(tl, "T", green_phases([p.state for p in phases]))
    controller.install()
    tl.advance(elapsed)
    green = controller.green()
    assert green is not None and green.green_elapsed == elapsed
    applied = controller.apply(green, requested)
    assert (applied.action, applied.rejected_reason) == (action, rejected)
    assert tl.getPhase("T") == (1 if action is Action.NEXT else 0)
    assert tl.getSpentDuration("T") == (0 if action is Action.NEXT else elapsed)


def test_a_decision_point_needs_a_request() -> None:
    phases = native_phases(2)
    tl = FakeTrafficLight("T", phases)
    controller = SignalController(tl, "T", green_phases([p.state for p in phases]))
    controller.install()
    tl.advance(20)
    with pytest.raises(ValueError, match="decision point"):
        controller.apply(controller.green(), None)


def test_no_decision_outside_green() -> None:
    phases = native_phases(2)
    tl = FakeTrafficLight("T", phases)
    controller = SignalController(tl, "T", green_phases([p.state for p in phases]))
    controller.install()
    tl.advance(20)
    controller.apply(controller.green(), Action.NEXT)
    tl.advance(21)
    assert controller.green() is None  # yellow: no decision, no signal_decision row


@pytest.mark.parametrize("n_green", [2, 3, 4])
@pytest.mark.parametrize("all_red", [True, False])
@pytest.mark.parametrize(
    ("choice", "low", "high"),
    [
        (Action.NEXT, MIN_G, MIN_G + PERIOD - 1),  # NEXT at the first decision point
        (Action.KEEP, MAX_G - PERIOD + 1, MAX_G),  # until the forced max_green NEXT
    ],
)
def test_fake_timeline(n_green: int, all_red: bool, choice: Action, low: int, high: int) -> None:
    phases = native_phases(n_green, all_red)
    tl = FakeTrafficLight("T", phases)
    controller = SignalController(tl, "T", green_phases([p.state for p in phases]))
    controller.install()
    segments = drive(tl, [controller], lambda _, __: choice, tl.advance, 3000)["T"]
    greens = check_timeline(segments, [p.state for p in phases], [p.duration for p in phases])
    assert all(low <= g <= high for g in greens), greens


# --- real SUMO ----------------------------------------------------------------------------------


def _alternating_policy(seed: int) -> Callable[[str, int], Action]:
    import numpy as np

    rng = np.random.default_rng(seed)
    return lambda _, __: Action.NEXT if rng.random() < 0.3 else Action.KEEP


def _programs_xml(tls_id: str, n_links: int) -> str:
    """Static programs g2, g3, g4 for one light: each green serves its own links."""
    lines = ["<additional>"]
    for n_green in (2, 3, 4):
        lines.append(f'<tlLogic id="{tls_id}" type="static" programID="g{n_green}" offset="0">')
        for k in range(n_green):
            green = "".join("G" if i % n_green == k else "r" for i in range(n_links))
            lines.append(f'  <phase duration="31" state="{green}"/>')
            lines.append(f'  <phase duration="{3 + k % 2}" state="{green.replace("G", "y")}"/>')
            if k % 2 == 0:
                lines.append(f'  <phase duration="2" state="{"r" * n_links}"/>')
        lines.append("</tlLogic>")
    return "\n".join([*lines, "</additional>"])


@pytest.mark.usefixtures("need_libsumo")
@pytest.mark.parametrize("n_green", [2, 3, 4])
def test_sumo_timeline_on_2_3_4_green_phases(n_green: int, cross_net: Path, tmp_path: Path) -> None:
    from intellilight_sim_worker.scenario import sumo
    from intellilight_sim_worker.scenario.network import parse_network

    n_links = len(parse_network(cross_net).lights["C"].phases[0].state)
    programs = tmp_path / "programs.add.xml"
    programs.write_text(_programs_xml("C", n_links))
    ls = sumo.libsumo()
    ls.start([sumo.binary("sumo"), "-n", str(cross_net), "-a", str(programs), "--no-step-log",
              "--no-warnings"])  # fmt: skip
    try:
        tl = ls.trafficlight
        tl.setProgram("C", f"g{n_green}")
        native = next(p for p in tl.getAllProgramLogics("C") if p.programID == f"g{n_green}")
        states = [p.state for p in native.phases]
        controller = SignalController(tl, "C", green_phases(states))
        controller.install()
        segments = drive(tl, [controller], _alternating_policy(n_green), ls.simulationStep, 2500)
    finally:
        ls.close()
    greens = check_timeline(segments["C"], states, [p.duration for p in native.phases])
    assert len(set(greens)) > 3  # the policy really varies the green lengths


@pytest.mark.usefixtures("need_libsumo")
def test_sumo_timeline_on_every_dbp_light(tmp_path: Path) -> None:
    # The 48 multi-phase lights of dbp (2 and 3 green phases) under the random policy
    from intellilight_sim_worker.scenario import sumo
    from intellilight_sim_worker.scenario.network import parse_network_xml
    from intellilight_sim_worker.scenario.static import native_program

    net_file = tmp_path / "net.xml"
    net_file.write_text(native_program(gzip.decompress(DBP.read_bytes()).decode()))
    net = parse_network_xml(net_file.read_text())
    lights = {i: light for i, light in net.lights.items() if light.n_green_phases >= 2}
    assert len(lights) == 48
    ls = sumo.libsumo()
    ls.start([sumo.binary("sumo"), "-n", str(net_file), "--no-step-log", "--no-warnings"])
    try:
        tl = ls.trafficlight
        controllers = [SignalController(tl, i, light.green) for i, light in lights.items()]
        for c in controllers:
            c.install()
        segments = drive(tl, controllers, _alternating_policy(0), ls.simulationStep, 1500)
    finally:
        ls.close()
    for tls_id, light in lights.items():
        states = [p.state for p in light.phases]
        check_timeline(segments[tls_id], states, [p.duration for p in light.phases])
