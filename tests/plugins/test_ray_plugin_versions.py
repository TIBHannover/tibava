"""Guard: a Ray plugin's logic doesn't change without a `version=` bump (docs/guidelines/ray-plugin.md).

The analyser's result cache keys on the version, so without a bump users keep getting results
of the old code, and PluginRun.provenance records the wrong version. How the logic is
fingerprinted and how to update the pins: ray_plugin_logic.py.
"""
import ast
import json

from tests.plugins.ray_plugin_logic import PINS, _normalized, plugin_fingerprints

PIN_COMMAND = "uv run --package backend --group dev python tests/plugins/ray_plugin_logic.py"


def test_every_logic_change_of_a_ray_plugin_comes_with_a_version_bump():
    pins = json.loads(PINS.read_text())
    current = plugin_fingerprints()

    unbumped = [f"{name} (still {now['version']})" for name, now in current.items()
                if name in pins and now["logic"] != pins[name]["logic"] and now["version"] == pins[name]["version"]]
    assert not unbumped, (
        f"Logic changed without a version bump: {', '.join(unbumped)}. Bump `version=` in the plugin, then run "
        f"`{PIN_COMMAND}`. If results cannot change, run it without a bump and say so in the commit."
    )
    assert current == pins, f"ray_plugin_versions.json is outdated (new, removed or bumped plugins): run `{PIN_COMMAND}`"


def test_comments_docstrings_and_the_version_itself_are_not_logic():
    before = ast.parse('"""doc"""\n@M.export("p")\nclass P(A, version="0.1"):\n    def f(self):\n        return 1\n')
    after = ast.parse('@M.export("p")\nclass P(A, version="0.2"):  # bumped\n    def f(self):\n'
                      '        """doc"""\n\n        return 1  # one\n')

    assert _normalized(before) == _normalized(after)


def test_a_changed_statement_is_logic():
    assert _normalized(ast.parse("x = 1\n")) != _normalized(ast.parse("x = 2\n"))
