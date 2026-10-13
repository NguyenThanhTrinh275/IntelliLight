import intellilight_core
import intellilight_sim_worker


def test_service_imports_core() -> None:
    assert intellilight_sim_worker.__version__ == "0.1.0"
    assert intellilight_core.__version__ == "0.1.0"
