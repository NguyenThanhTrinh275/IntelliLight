import intellilight_core
import intellilight_policy_service


def test_service_imports_core() -> None:
    assert intellilight_policy_service.__version__ == "0.1.0"
    assert intellilight_core.__version__ == "0.1.0"
