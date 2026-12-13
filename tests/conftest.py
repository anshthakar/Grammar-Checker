import pytest

from grammar_checker import Checker


@pytest.fixture(scope="session", params=["en_core_web_lg", "en_core_web_sm"])
def checker(request):
    """Every parse-dependent test runs on both models."""
    return Checker(request.param)
