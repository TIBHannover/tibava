"""ValkeyCache, the analyser's result cache, against an in-memory stand-in for the Valkey client."""
import pytest

from utils.cache.cache_plugins import redis_database
from utils.cache.cache_plugins.redis_database import ValkeyCache


class FakeValkey:
    def __init__(self, **kwargs):
        self.store = {}

    def set(self, key, value):
        self.store[key] = value

    def get(self, key):
        return self.store.get(key)

    def delete(self, *keys):
        return sum(self.store.pop(key, None) is not None for key in keys)


@pytest.fixture
def cache(monkeypatch):
    monkeypatch.setattr(redis_database.valkey, "Valkey", FakeValkey)
    return ValkeyCache({"tag": "analyser"})


def test_delete_removes_the_entry(cache):
    """The key is built from the entry's ID (it used the builtin `id`, so nothing was ever deleted)."""
    cache.set("abc", {"data_id": "d1"})

    assert cache.delete("abc") is True
    assert cache.get("abc") is None


def test_delete_leaves_other_entries(cache):
    cache.set("abc", {"data_id": "d1"})
    cache.set("def", {"data_id": "d2"})

    cache.delete("abc")

    assert cache.get("def") == {"data_id": "d2"}


def test_delete_of_a_missing_entry_reports_false(cache):
    assert cache.delete("missing") is False
