# Shared packages (`packages/`)

`data` (data types and the `DataManager`), `interface` (gRPC proto and stubs) and `utils` (plugin manager, caches, video conversion), used by the backend, the analyser and Ray.

`data/plugins/floodlight_data.py` (`FloodlightData`, proto `FL_DATA`) has no producer since `floodlight_convert` was removed on 2026-12-04. It stays only so old results still load ([plugin-data-type.md](../guidelines/plugin-data-type.md)).

## Open TODOs

- `data/plugins/video_asset_data.py` › `VideoAssetData.media_filename`: an HLS asset can have more than one segment file. Make it a list?
- `utils/plugin/manager.py` › `Manager.init_plugins`: add config merge tools.
