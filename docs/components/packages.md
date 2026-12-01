# Shared packages (`packages/`)

`data` (data types and the `DataManager`), `interface` (gRPC proto and stubs) and `utils` (plugin manager, caches, video conversion), used by the backend, the analyser and Ray.

## Open TODOs

- `data/plugins/floodlight_data.py` › `FloodlightData.meta_data`, `xy_pos`: document the format, or replace them with typed fields.
- `data/plugins/video_asset_data.py` › `VideoAssetData.media_filename`: an HLS asset can have more than one segment file. Make it a list?
- `utils/plugin/manager.py` › `Manager.init_plugins`: add config merge tools.
