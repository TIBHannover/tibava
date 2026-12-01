"""shortcut/create and annotation/shortcut/create (both always failed before 2026-10-30)."""
import json

import pytest

from backend.models import AnnotationShortcut, Shortcut


def post(client, path, body):
    return client.post(f"/{path}", json.dumps(body), content_type="application/json")


def test_shortcut_create_from_the_store_key_string(as_user, world):
    """The frontend store sends one key string ("Ctrl+A"); it is stored normalised, for the caller and video."""
    r = post(as_user("alice"), "shortcut/create", {"key": "Ctrl+A", "video_id": world.video.id.hex})

    assert r.json()["status"] == "ok"
    shortcut = Shortcut.objects.get(id=r.json()["entry"]["id"])
    assert (shortcut.owner, shortcut.video, shortcut.keys_string) == (world.alice, world.video, "ctrl+a")


def test_the_same_keys_give_the_same_shortcut(as_user, world):
    """Keys in another order or as a list instead of a string are the same shortcut, not a second one."""
    alice = as_user("alice")
    first = post(alice, "shortcut/create", {"key": "Ctrl+A", "video_id": world.video.id.hex})
    again = post(alice, "shortcut/create", {"keys": ["a", "ctrl"], "video_id": world.video.id.hex})
    assert again.json()["entry"]["id"] == first.json()["entry"]["id"]


def test_shortcut_create_without_a_video(as_user, world):
    """The video is optional; the shortcut is then stored without one."""
    r = post(as_user("alice"), "shortcut/create", {"keys": ["x"]})
    assert r.json()["status"] == "ok"
    assert r.json()["entry"]["video_id"] is None


@pytest.mark.parametrize("body", [
    pytest.param({}, id="no_keys"),
    pytest.param({"keys": []}, id="empty_list"),
    pytest.param({"keys": [""]}, id="empty_key"),
    pytest.param({"key": 3}, id="key_not_a_string"),
])
def test_shortcut_create_needs_keys(as_user, world, body):
    assert post(as_user("alice"), "shortcut/create", body).json()["type"] == "missing_values"


def bind(client, world, keys):
    return post(client, "annotation/shortcut/create",
                {"annotation_id": world.annotation2.id.hex, "keys": keys, "video_id": world.video.id.hex})


def test_annotation_shortcut_create_binds_keys_to_the_annotation(as_user, world):
    """The response returns the binding and its shortcut, typed "annotation"."""
    r = bind(as_user("alice"), world, ["shift", "b"])

    assert r.json()["status"] == "ok"
    binding = AnnotationShortcut.objects.get(annotation=world.annotation2)
    assert r.json()["entry"]["id"] == binding.id.hex
    assert r.json()["shortcut"]["id"] == binding.shortcut.id.hex
    assert (binding.shortcut.keys_string, binding.shortcut.type) == ("shift+b", "annotation")


def test_new_keys_replace_the_annotations_binding(as_user, world):
    """An annotation has one shortcut; binding other keys replaces it instead of adding a second."""
    alice = as_user("alice")
    bind(alice, world, ["shift", "b"])
    bind(alice, world, ["c"])
    assert AnnotationShortcut.objects.get(annotation=world.annotation2).shortcut.keys_string == "c"


def test_annotation_shortcut_create_and_update_share_shortcuts(as_user, world):
    """Both endpoints reuse the user's shortcut for the same keys and video ("a" exists in the world already)."""
    bind(as_user("alice"), world, ["a"])
    assert AnnotationShortcut.objects.get(annotation=world.annotation2).shortcut == world.shortcut


def test_annotation_shortcut_create_for_another_users_annotation(as_user, world):
    """bob can't bind keys to alice's annotation, and no shortcut is left behind for him."""
    r = post(as_user("bob"), "annotation/shortcut/create",
             {"annotation_id": world.annotation2.id.hex, "keys": ["z"]})

    assert r.json()["type"] == "not_exist"
    assert not AnnotationShortcut.objects.filter(annotation=world.annotation2).exists()
    assert not Shortcut.objects.filter(owner=world.bob).exists()
