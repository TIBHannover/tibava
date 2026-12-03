# Ray plugin

Use it when writing or changing the computation of a plugin in `inference_ray/` and its Ray Serve applications.

## Rules

- **Bump `version=` on every logic change.** The analyser caches results by plugin name, input IDs, parameters, `version` and the SHA-256 of the model files the parameters name; without a bump users keep getting the old results, and `PluginRun.provenance` records the wrong version. A replaced checkpoint alone needs no bump ([model-checkpoints.md](model-checkpoints.md)).
- **Re-pin the logic fingerprint.** `tests/plugins/test_ray_plugin_versions.py` fails when a plugin's logic changes without a bump. It compares each plugin's module and every `inference_ray` module it imports (syntax trees without docstrings; `plugin.py`, `main.py` and `third_party/` excluded) with the pins in `tests/plugins/ray_plugin_versions.json`. After the bump, re-pin and commit the JSON with the change:
  ```sh
  uv run --package backend --group dev python tests/plugins/ray_plugin_logic.py
  ```
  For a change that cannot alter results (a renamed local variable, a removed string literal that isn't a docstring), re-pin without a bump and say so in the commit.
- **Load models once** in `__init__` (once per replica), not per call. Weights only from `/models` through presets and `utils.model_paths.checked_model_path`; never a path or URL from the client ([model-checkpoints.md](model-checkpoints.md)).
- **Parameters** arrive merged over `default_parameters`. Only `bool`, `int`, `float`, `str` and `dict` survive the gRPC hop, and `None` values are dropped; put lists inside a dict (as `object_tracker` does with `detector_params`).
- **Report progress** from long loops: `self.update_callbacks(callbacks, progress=x)`, `x` in 0..1.
- **Cancellation doesn't reach `call()` yet**: the analyser drops the HTTP request, but `call()` runs to the end (docs/todos/INFERENCE.md › Cancellation inside Ray). Free GPU memory and other resources promptly.
- **Logging:** `logging.debug`/`info`; ERROR only for real errors ([logging.md](logging.md)).
- **Deploy in all four files** (`deploy.yml`, `deploy.cuda.yml`, `deploy.dev.yml`, `deploy.prod.yml`). `tests/config/test_deploy_files.py` fails if an application isn't a registered plugin, if the local files differ, if a server file misses a local plugin, or if a registered Ray plugin is used by no backend task (except the listed generic ones).
- Code in `third_party/` is vendored; change it only when there is no other way, and say so in the commit.

## Steps

1. **Plugin** `inference_ray/src/inference_ray/plugins/<name>.py` (top-level files are imported automatically; shared model code goes in `detector/`, `tracker/`, `reid/`):
   ```python
   import numpy as np
   from typing import Callable, Dict

   from data import Data, DataManager, ScalarData
   from inference_ray.plugin import AnalyserPlugin, AnalyserPluginManager

   default_config = {}                  # static config (paths under /models, devices, ...)
   default_parameters = {"window": 5}   # per-run parameters and their defaults
   requires = {"input": ScalarData}
   provides = {"output": ScalarData}


   @AnalyserPluginManager.export("scalar_moving_average")
   class ScalarMovingAverage(AnalyserPlugin, config=default_config, parameters=default_parameters,
                             version="0.1", requires=requires, provides=provides):
       def __init__(self, config=None, **kwargs):
           super().__init__(config, **kwargs)   # load fixed models here

       def call(self, inputs: Dict[str, Data], data_manager: DataManager,
                parameters: Dict = None, callbacks: Callable = None) -> Dict[str, Data]:
           window = int(parameters.get("window", 5))
           with inputs["input"] as src, data_manager.create_data("ScalarData") as out:
               out.y = np.convolve(src.y, np.ones(window) / window, mode="same")
               out.time, out.delta_time = src.time, src.delta_time
               self.update_callbacks(callbacks, progress=1.0)
               return {"output": out}
   ```
   Inputs and outputs are opened with `with` and keep the names from `requires`/`provides`; outputs are saved when their block exits.
2. **Deploy entries** in all four files; `name`, `route_prefix` and `args.model` equal the export name:
   ```yaml
     - name: scalar_moving_average
       route_prefix: /scalar_moving_average
       import_path: inference_ray.main:app_builder
       args:
         model: scalar_moving_average
         data_path: /data
         params: {}
       deployments:
         - name: Deployment
           num_replicas: auto
           autoscaling_config:
             max_ongoing_requests: 2
             initial_replicas: 0
             min_replicas: 0
             max_replicas: 1
           ray_actor_options:
             num_cpus: 1.0
             num_gpus: 0.0          # GPU plugins: a fraction on the CUDA/server files, see object_tracker
   ```
   Dependencies more than one plugin needs: `uv add --package inference_ray <pkg>` and rebuild the image. A per-application `runtime_env` only for isolated cases (as `kpi_computation` does with `pandas`).
3. **Backend task** that calls it, with `ray_plugins` declared ([plugin-backend-task.md](plugin-backend-task.md)); otherwise the deploy-file test fails.
4. Restart `inference_ray`, then `analyser` (it imports the plugin classes for `requires`/`provides`/`version`). Check `docker compose exec inference_ray serve status`.
5. Test the logic without torch (see [backend-tests.md](backend-tests.md)).

## Done when

The application is `RUNNING`, `pytest tests/config/test_deploy_files.py` and `tests/plugins/test_ray_plugin_versions.py` pass, `version` was bumped if the logic changed and the fingerprints re-pinned, and a run produces the expected output.

## Related

[plugin-data-type.md](plugin-data-type.md), [plugin-backend-task.md](plugin-backend-task.md), [add-plugin.md](add-plugin.md).
