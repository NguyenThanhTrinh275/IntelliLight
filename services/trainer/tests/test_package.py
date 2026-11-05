import intellilight_core
import intellilight_trainer


def test_service_imports_core() -> None:
    assert intellilight_trainer.__version__ == "0.1.0"
    assert intellilight_core.__version__ == "0.1.0"
