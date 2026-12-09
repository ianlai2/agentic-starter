"""Kit tests mark each test that expects a check to fail with @pytest.mark.proves("name")."""

import pytest


def pytest_configure(config: pytest.Config) -> None:
    config.addinivalue_line(
        "markers", "proves(check): this test seeds a mistake and expects the named check to fail"
    )
