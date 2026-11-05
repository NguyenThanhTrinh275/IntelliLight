from __future__ import annotations

import pytest
from pydantic import ValidationError

from intellilight_core.config import CONFIG
from intellilight_policy_service.__main__ import Settings


def test_defaults_follow_the_current_model_and_explore() -> None:
    settings = Settings.from_env({})
    assert settings.pinned is None
    assert settings.epsilon_live == CONFIG.epsilon_live == 0.05


def test_pin_and_epsilon_from_the_environment() -> None:
    env = {"POLICY_MODEL_VERSION": "v1", "INTELLILIGHT_EPSILON_LIVE": "0"}
    assert Settings.from_env(env) == Settings(pinned="v1", epsilon_live=0.0)


@pytest.mark.parametrize(
    "env", [{"POLICY_MODEL_VERSION": "latest"}, {"INTELLILIGHT_EPSILON_LIVE": "1.5"}]
)
def test_bad_settings_are_refused(env: dict[str, str]) -> None:
    with pytest.raises(ValidationError):
        Settings.from_env(env)
