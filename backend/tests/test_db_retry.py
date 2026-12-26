import pytest
from sqlalchemy.exc import OperationalError

from app.mcp_server import call_with_retry


def _flaky(fails):
    calls = []

    def work():
        calls.append(1)
        if len(calls) <= fails:
            raise OperationalError("SELECT 1", {}, Exception("server closed the connection unexpectedly"))
        return "ok"
    return work, calls


def test_safe_call_is_retried_once_after_a_dropped_connection():
    work, calls = _flaky(1)
    assert call_with_retry(work, retry=True) == "ok" and len(calls) == 2


def test_safe_call_fails_if_the_retry_also_fails():
    work, calls = _flaky(2)
    with pytest.raises(OperationalError):
        call_with_retry(work, retry=True)
    assert len(calls) == 2


def test_unsafe_call_is_never_repeated():
    work, calls = _flaky(1)  # add_to_cart / place_order may have committed before the drop
    with pytest.raises(OperationalError):
        call_with_retry(work, retry=False)
    assert len(calls) == 1


def test_startup_retries_a_dropped_connection_then_gives_up():
    from app.main import init_db_with_retry

    work, calls = _flaky(2)
    waits = []
    assert init_db_with_retry(work, attempts=3, sleep=waits.append) == "ok"
    assert len(calls) == 3 and waits == [2.0, 4.0]
    work, calls = _flaky(5)
    with pytest.raises(OperationalError):
        init_db_with_retry(work, attempts=3, sleep=waits.append)
    assert len(calls) == 3
