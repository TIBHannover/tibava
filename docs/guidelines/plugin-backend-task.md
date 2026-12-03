# Plugin backend task and serializer

Use it when writing or changing a plugin's parameter serializer (`backend/…/backend/serializers/`) or its backend task (`backend/…/backend/tasks/`).

## Rules

- **Every plugin has a serializer.** Invalid input is rejected with 400 before anything is queued. Defaults match the Ray plugin's `default_parameters`. Cross-field rules go in `validate()` (see `serializers/kpi_computation.py`). A serializer must accept its own submitted input again: re-queued runs are validated from `request_parameters`.
- **Model presets live in the serializer** (`DETECTOR_DEFAULTS`, `REID_PRESETS`); the client picks a preset name, never a file ([model-checkpoints.md](model-checkpoints.md)).
- **Declare `ray_plugins`** on the task class: every Ray plugin it calls through `run_analyser()`. The plugin is offered and accepted only when all of them are deployed, and a test compares the declaration with the calls.
- **T2:** everything looked up from `parameters` is scoped to the video or the user. `plugin/run/new` rejects unreadable IDs only for parameter names in `PARAMETER_REFERENCES` (`backend/permissions.py`); **a new ID parameter goes there**.
- **Persist results atomically:** `PluginRunResult` and `Timeline` rows inside `transaction.atomic()`.
- Don't manage `PluginRun` status, progress or errors yourself: `run_plugin` does. Raise on failure. A `TaskFailure(type, message, **details)` (`backend/utils/task.py`) becomes the run's `failure_reason`, which the frontend translates by `type`; any other exception is shown as `internal_error` without its text.
- Uploaded files (`file_<name>` fields) are read with `uploaded_file_path(parameters, name)` from `backend/plugin_uploads.py`; runs with uploads are never re-queued automatically.
- The old `Parser`/`export_parser` classes are gone; don't bring them back.

## Steps

1. **Serializer** `serializers/<name>.py`, imported in `serializers/__init__.py`:
   ```python
   from rest_framework import serializers
   from backend.plugin_manager import PluginManager


   @PluginManager.export_serializer("scalar_moving_average")
   class ScalarMovingAverageSerializer(serializers.Serializer):
       scalar_timeline_id = serializers.UUIDField()
       window = serializers.IntegerField(required=False, default=5, min_value=1, max_value=501)
       timeline = serializers.CharField(required=False, default="Moving average")
   ```
   Validated UUIDs reach the task as hex strings.
2. **Task** `tasks/<name>.py`, imported in `tasks/__init__.py`; copy the shape of `tasks/invert_scalar.py`:
   ```python
   @PluginManager.export_plugin("scalar_moving_average")
   class ScalarMovingAverage(Task):
       ray_plugins = ("scalar_moving_average",)

       def __init__(self):
           self.config = {"output_path": "/predictions/",
                          "analyser_host": settings.GRPC_HOST, "analyser_port": settings.GRPC_PORT}

       def __call__(self, parameters, video=None, plugin_run=None, dry_run=False, **kwargs):
           manager = DataManager(self.config["output_path"])
           client = TaskAnalyserClient(host=self.config["analyser_host"], port=self.config["analyser_port"],
                                       plugin_run_db=plugin_run, manager=manager)

           timeline = Timeline.objects.get(id=parameters["scalar_timeline_id"], video=video)   # scoped (T2)
           input_id = client.upload_data(manager.load(timeline.plugin_run_result.data_id))

           result = self.run_analyser(client, "scalar_moving_average", parameters={"window": parameters["window"]},
                                      inputs={"input": input_id}, downloads=["output"])
           if result is None:
               raise Exception("scalar_moving_average failed in the analyser")
           if dry_run or plugin_run is None:
               return {}

           with transaction.atomic():
               with result[1]["output"] as data:
                   prr = PluginRunResult.objects.create(plugin_run=plugin_run, data_id=data.id,
                                                        name="scalar_moving_average", type=PluginRunResult.TYPE_SCALAR)
                   tl = Timeline.objects.create(video=video, name=parameters["timeline"], type=Timeline.TYPE_PLUGIN_RESULT,
                                                plugin_run_result=prr, visualization=Timeline.VISUALIZATION_SCALAR_LINE)
           return {"plugin_run": plugin_run.id.hex, "plugin_run_results": [prr.id.hex], "timelines": {"output": tl.id.hex}}
   ```
3. **`run_analyser`:** returns `(outputs, downloads)`. `outputs=[…]` are data IDs that stay on the analyser, for chaining into a second call without copying; `downloads=[…]` are opened data objects saved under `/predictions`, for what you persist. Each call records the Ray plugin and its deployed version in `PluginRun.provenance` (from the client's run). Pass `progress_range=(start, end)` per call when one task chains several plugins. Inputs: `self.upload_video(client, video)`, `client.upload_data(data)`, `self.upload_td(client, file_hex, ext)` for tracking data.
4. **Waiting for another run:** dependencies are detected by the parameter names `object_tracker_id` / `object_tracker_run_id` (`plugin_manager.py`); use them if your plugin needs a finished tracker run.
5. Restart `backend celery-io celery-gpu`.
6. **Tests** in `tests/plugins/`: the serializer (valid, invalid, defaults, through `PluginManager.validate_parameters`, and that its own output validates again), the task with the analyser client stubbed. Examples: `test_object_tracker_params.py`, `test_team_clustering_params.py`, `test_plugin_run_api.py`.

## Done when

`pytest tests/plugins tests/config/test_deploy_files.py tests/authz` passes, the run creates its rows, and new ID parameters are in `PARAMETER_REFERENCES`.

## Related

[ray-plugin.md](ray-plugin.md), [plugin-frontend.md](plugin-frontend.md), [celery-task.md](celery-task.md).
