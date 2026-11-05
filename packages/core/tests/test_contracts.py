import json

import pytest

from intellilight_core.contracts import load_contract
from intellilight_core.contracts.__main__ import generated, main, render, stale_files

pytestmark = pytest.mark.contract


def test_golden_files_are_up_to_date() -> None:
    assert stale_files() == [], "contract changed: run `make contracts` and commit the diff"
    assert main(["--check"]) == 0


@pytest.mark.parametrize("name", sorted(generated()))
def test_golden_files_ship_with_the_package(name: str) -> None:
    assert load_contract(name) == json.loads(render(generated()[name]))


def test_reward_vectors_ship_with_the_package() -> None:
    vectors = load_contract("reward_vectors.json")
    assert vectors["step_cases"]
    assert vectors["lesson_cases"]


def test_event_schema_is_a_golden_file() -> None:
    assert "event_schema.json" in generated()
