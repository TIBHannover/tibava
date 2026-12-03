# Plugin data type

Use it when a plugin's input or output fits no existing data type, or when changing the gRPC contract (`analyser.proto`).

## Rules

- **Reuse first.** Existing types are exported in `packages/data/src/data/plugins/__init__.py` (`VideoData`, `ScalarData`, `ListData`, `BboxesData`, `PositionData`, `KpiData`, `ReIDData`, `TeamsData`, …). Several formats → small converter plugins, not one plugin that handles all of them.
- **Never renumber or remove proto enum values.** Old results are loaded through them; add new values at the end.
- **Never edit the generated stubs** (`analyser_pb2.py`, `analyser_pb2_grpc.py`) by hand. Regenerate them with the same grpcio-tools version that generated them (`GRPC_GENERATED_VERSION` in `analyser_pb2_grpc.py`, 1.71.0).
- **The Protobuf version in the header** of `analyser_pb2.py` (`# Protobuf Python Version: 5.29.0` and `ValidateProtobufRuntimeVersion(…, 5, 29, 0, …)`) is the protoc bundled with grpcio-tools 1.71.0, not the runtime in the lock (5.29.3). It only requires a runtime ≥ 5.29.0. It changed from 5.29.3 to 5.29.0 when the stubs were last regenerated (`1b038fa1`); that is expected, not a downgrade.
- Keep types of removed plugins: old results still load through them.
- Choose the shape by use: if consumers always need the whole table, store the whole table.

## Steps

1. **Class** in `packages/data/src/data/plugins/<thing>_data.py`, modelled on `scalar_data.py`:
   ```python
   @DataManager.export("ThingData", analyser_pb2.THING_DATA)   # the name used in create_data("ThingData")
   @dataclass(kw_only=True)
   class ThingData(Data):
       type: str = field(default="ThingData")
       values: npt.NDArray = None

       def load(self) -> None:
           super().load()
           with self.fs.open_file("values.npz", "r") as f:
               self.values = np.load(f)

       def save(self) -> None:
           super().save()
           with self.fs.open_file("values.npz", "w") as f:
               np.save(f, self.values)

       def to_dict(self) -> dict:                 # what backend and frontend receive as JSON
           return {**super().to_dict(), "values": self.values.tolist()}
   ```
   Export it in `packages/data/src/data/plugins/__init__.py`.
2. **Enum value** at the end of `enum PluginDataType` in `packages/interface/src/interface/proto/analyser.proto` (the last one is `TEAMS_DATA = 27`, so the next is 28).
3. **Regenerate the stubs:**
   ```sh
   cd packages/interface/src/interface
   uvx --from grpcio-tools==1.71.0 python -m grpc_tools.protoc -I=proto --python_out=. --grpc_python_out=. proto/analyser.proto
   sed -i 's/^import analyser_pb2 as analyser__pb2/from interface import analyser_pb2 as analyser__pb2/' analyser_pb2_grpc.py
   ```
   The `sed` restores the package import the generator replaces. `git diff` must show only your enum value and the regenerated descriptor (the header stays at 5.29.0).
4. **Stored by the backend?** Add a `PluginRunResult.TYPE_THING = "TH"` (at most 3 characters) and its entry in the `TYPE` dict in `models.py`; that changes `choices`, so add a migration ([django-migration.md](django-migration.md)).
5. Restart `backend celery-io celery-gpu analyser inference_ray`; they all import `packages/`.
6. Add a save/load round trip to `tests/data/test_data_roundtrip.py`.

## Done when

The round-trip test passes, the stub diff contains only your change, and (if stored) the migration exists.

## Related

[ray-plugin.md](ray-plugin.md), [add-plugin.md](add-plugin.md). Automating the stub generation is open in docs/todos/INFERENCE.md.
