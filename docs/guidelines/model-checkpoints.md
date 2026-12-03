# Model checkpoints

Use it when adding, replacing or deploying model weights, or checking that a server has the right ones.

## Rules

- **Server-side allowlist (T15, ADR 0004).** Checkpoint files are fixed in presets: detector presets in `DETECTOR_DEFAULTS` (`backend/…/backend/serializers/object_tracker.py`), ReID presets in `REID_PRESETS` (`serializers/reid_models.py`, exposed as `MODEL_CHECKPOINTS` by `serializers/osnet_reid.py`). The client chooses a preset name, never a path or URL.
- **Ray loads only paths under `/models`**, through `utils.model_paths.checked_model_path` (`packages/utils`). Use it in every loader.
- `/models` is `${DATA_PATH}/models` on the host (`./data/models` locally). Files are owned by the app user (1000:1000 locally, 1003:1003 on the servers).
- **Keep the list in sync.** README step 2 lists every file the presets load with its preset, and `config/models.sha256` holds the checksums. Both are on `develop` (`8ca1d1ac`) and `deploy-dev` (`228a128e`). Every preset change updates both, on `develop` like the preset itself, and reaches the deploy branches with the next merge.
- **Replacing a file under the same name needs no `version` bump** for the cache (since `657cd360`): the analyser hashes every file under `/models` that a job's parameters name, puts the hashes into the result-cache key and records them in the run's `provenance` (`models`). The first run after the replacement recomputes. Results still change, so say so in the commit and in INFRA.md. The analyser needs `${DATA_PATH}/models` mounted (read-only); a run whose model file it can't read doesn't use the cache.
- Weights are not in git. The model bundle (README step 2 link) must contain every listed file.

## Adding or replacing a checkpoint

1. Put the file under `data/models/<family>/<name>` locally.
2. Point the preset at it (`"checkpoint": "/models/<family>/<name>"`); a new preset also needs its name in the choices, the frontend option if users pick it, and a test (`tests/authz/test_model_checkpoints.py`, `tests/plugins/test_object_tracker_params.py`).
3. Update the list and checksums:
   ```sh
   (cd data/models && sha256sum <family>/<name>) >> config/models.sha256   # replace the old line for a replaced file
   sort -k2 -o config/models.sha256 config/models.sha256
   ```
   and the table in README step 2.
4. No `version` bump for the weights themselves; bump it only if the plugin code changes too, and re-pin ([ray-plugin.md](ray-plugin.md)).
5. Record the server step in [docs/todos/INFRA.md](../todos/INFRA.md) under "When … is deployed": copy the file into `<DATA_PATH>/models` on each server (as the app user), and add it to the bundle.

## Checking a server or the bundle

```sh
cd <DATA_PATH>/models && sha256sum -c <working copy>/config/models.sha256
# without pulling: git -C <working copy> fetch origin &&
#   git -C <working copy> show origin/deploy-dev:config/models.sha256 | (cd <DATA_PATH>/models && sha256sum -c -)
```

Locally: `(cd ./data/models && sha256sum -c ../../config/models.sha256)`. Files not in the list are not used; after the plugin cleanup some servers still hold old ones (docs/todos/INFERENCE.md › Plugin catalogue).

## Done when

Every path the code references is in `config/models.sha256` and the README table, `sha256sum -c` passes locally, and the server steps are in INFRA.md.

## Related

[ray-plugin.md](ray-plugin.md), [plugin-backend-task.md](plugin-backend-task.md), [branches-and-deploy.md](branches-and-deploy.md).
