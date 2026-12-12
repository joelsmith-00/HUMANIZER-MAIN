import tempfile

import pytest

from billing import payments
from job_store import RecordStore
from plans import plans
from tool_quota import quota


@pytest.fixture(autouse=True)
def _fresh_tool_quota():
    """Every test starts with all tool uses available and everyone on the Free plan."""
    quota.reset()
    plans._store = RecordStore("plans", base_dir=tempfile.mkdtemp())
    plans.reset()
    payments._store = RecordStore("payments", base_dir=tempfile.mkdtemp())
    payments.reset()
    yield
    quota.reset()
    plans.reset()
