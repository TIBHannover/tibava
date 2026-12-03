"""Fingerprints of the Ray plugins' logic, pinned in ray_plugin_versions.json.

The analyser's result cache keys on a plugin's `version=`. A logic change without a bump
keeps serving results of the old code, and PluginRun.provenance records the wrong version.
test_ray_plugin_versions.py compares each plugin's logic with the pin.

A plugin's logic is its module plus every module under inference_ray/ it imports, directly
or through those (inference_ray.plugin and inference_ray.main, the serving frame, excluded).
Each module counts as its syntax tree without docstrings and with the plugin's own
`version=` blanked, so comments, formatting and the bump itself don't count. Vendored code
(third_party/) is not included.

After bumping `version=`, or for a change that cannot alter results (say so in the commit):

    uv run --package backend --group dev python tests/plugins/ray_plugin_logic.py
"""
import ast
import hashlib
import json
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SRC = REPO / "inference_ray" / "src"
PLUGINS = SRC / "inference_ray" / "plugins"
PINS = Path(__file__).with_name("ray_plugin_versions.json")
FRAME = {SRC / "inference_ray" / "plugin.py", SRC / "inference_ray" / "main.py"}


def _module_file(name):
    """The file of module `name` under inference_ray, or None."""
    if not name.startswith("inference_ray"):
        return None
    base = SRC.joinpath(*name.split("."))
    for path in (base.with_suffix(".py"), base / "__init__.py"):
        if path.is_file():
            return path
    return None


def _package_of(path):
    return ".".join(path.relative_to(SRC).with_suffix("").parts[:-1])


def _imports(path, tree):
    """Files under inference_ray that `tree` imports (including imports inside functions)."""
    found = set()
    for node in ast.walk(tree):
        names = []
        if isinstance(node, ast.Import):
            names = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                parts = _package_of(path).split(".")
                base = ".".join(parts[: len(parts) - node.level + 1])
                module = f"{base}.{node.module}" if node.module else base
            else:
                module = node.module or ""
            names = [module] + [f"{module}.{alias.name}" for alias in node.names]
        for name in names:
            target = _module_file(name)
            if target is not None and target not in FRAME:
                found.add(target)
    return found


def _normalized(tree):
    """The syntax tree as text, without docstrings and with every `version=` class keyword blanked."""
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            body = node.body
            if body and isinstance(body[0], ast.Expr) and isinstance(getattr(body[0], "value", None), ast.Constant) \
                    and isinstance(body[0].value.value, str):
                node.body = body[1:] or [ast.Pass()]
        if isinstance(node, ast.ClassDef):
            for keyword in node.keywords:
                if keyword.arg == "version":
                    keyword.value = ast.Constant(value="")
    return ast.dump(tree, include_attributes=False)


def _exported(tree):
    """(name, version) of every class exported with @AnalyserPluginManager.export("name")."""
    for node in ast.walk(tree):
        if not isinstance(node, ast.ClassDef):
            continue
        for decorator in node.decorator_list:
            if (isinstance(decorator, ast.Call) and isinstance(decorator.func, ast.Attribute)
                    and decorator.func.attr == "export" and decorator.args
                    and isinstance(decorator.args[0], ast.Constant)):
                version = next((k.value.value for k in node.keywords
                                if k.arg == "version" and isinstance(k.value, ast.Constant)), None)
                yield decorator.args[0].value, version


def plugin_fingerprints():
    """{plugin name: {"version": ..., "logic": sha256}} for every exported Ray plugin."""
    trees = {}

    def tree_of(path):
        if path not in trees:
            trees[path] = ast.parse(path.read_text(), filename=str(path))
        return trees[path]

    fingerprints = {}
    for module in sorted(PLUGINS.glob("*.py")):
        exported = list(_exported(tree_of(module)))
        if not exported:
            continue
        files, todo = set(), [module]
        while todo:
            path = todo.pop()
            if path in files:
                continue
            files.add(path)
            todo.extend(_imports(path, tree_of(path)) - files)
        sha = hashlib.sha256()
        for path in sorted(files):
            sha.update(str(path.relative_to(SRC)).encode())
            sha.update(_normalized(ast.parse(path.read_text())).encode())
        for name, version in exported:
            fingerprints[name] = {"version": version, "logic": sha.hexdigest()}
    return dict(sorted(fingerprints.items()))


if __name__ == "__main__":
    PINS.write_text(json.dumps(plugin_fingerprints(), indent=2) + "\n")
    print(f"pinned {PINS.relative_to(REPO)}")
