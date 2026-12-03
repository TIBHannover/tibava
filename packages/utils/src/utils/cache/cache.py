import hashlib
import json
import logging

from typing import List, Dict

from utils.plugin import Plugin
from utils.plugin import Factory


class Cache(Plugin):
    def __init__(self, config=None):
        super().__init__(config)


class CacheManager(Factory):
    _plugins = {}

    @classmethod
    def export(cls, name: str):
        def export_helper(plugin):
            cls._plugins[name] = plugin
            return plugin

        return export_helper

    @classmethod
    def build(cls, name: str, config: Dict = None):
        if name not in cls._plugins:
            logging.error(f"Unknown cache server: {name}")
            return None

        return cls._plugins[name](config)


def flat_dict(data_dict, parse_json=False):
    result_map = {}
    for k, v in data_dict.items():
        if isinstance(v, dict):
            embedded = flat_dict(v)
            for s_k, s_v in embedded.items():
                s_k = f"{k}.{s_k}"
                if s_k in result_map:
                    logging.error(f"flat_dict: {s_k} alread exist in output dict")

                result_map[s_k] = s_v
            continue

        if k not in result_map:
            result_map[k] = []
        result_map[k] = v
    return result_map


def get_hash_for_plugin(
    plugin: str, output: str, version: str = None, parameters: List = [], inputs: List = [], config: Dict = {},
    models: Dict = None,
):
    """The result-cache key of one plugin output. `models` ({path: sha256}, see
    utils.model_paths.model_fingerprints) is part of the key only when not empty, so the keys
    of plugins without model files stay what they were."""
    keyed = {
        "plugin": plugin,
        "output": output,
        "parameters": parameters,
        "inputs": inputs,
        "config": config,
        "version": version,
    }
    if models:
        keyed["models"] = models
    return hashlib.sha256(json.dumps(flat_dict(keyed)).encode()).hexdigest()
