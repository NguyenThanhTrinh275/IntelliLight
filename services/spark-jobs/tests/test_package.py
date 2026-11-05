import intellilight_core
import intellilight_spark_jobs


def test_service_imports_core() -> None:
    assert intellilight_spark_jobs.__version__ == "0.1.0"
    assert intellilight_core.__version__ == "0.1.0"
