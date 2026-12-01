# Other analysis plugins (`inference_ray/plugins/`)

Notes on the plugins without a document of their own. Code: `inference_ray/src/inference_ray/plugins/`. Tracking, detection, calibration, ReID and teams have their own documents (see [README](../README.md)).

## `kpi_computation`

- Team ids 0 (ball), 1 (inactive) and 2 (referees) are not player teams and are skipped. `ball_team_ids` (the set of original team ids) holds both the ball and the referee groups, since both must be left out of the KPIs.
- A player's per-frame team id can differ from their "home" team (the first non-skip team id they were seen with, `player_team_map`), e.g. through transient team-clustering noise. `player_col_idx` only has columns for the home team's players, so such a frame stays NaN instead of raising a `KeyError`.
- Progress: flattening the KPI arrays into per-frame dicts is the bulk of the runtime for a full match, so progress is reported through it instead of only at the end. It is throttled to once a second (each call writes into the shared dict the analyser server polls); the last 5 % are left for serialising the output.
- `pos_data` is `Dict[half_name → Dict[team_name → XY]]`. Halves are concatenated into a flat frame index with `frame_offset`. The ball is included as a regular group; its `player_id` falls back to `"Ball_p0"` since it has no teamsheet entry.

## `posdata_convert`

Returns JSON with the player data sorted by timestamp. JSON is native to JavaScript and was chosen over tensor / NumPy array formats, which would need extra libraries to parse in the frontend. Redundancy is reduced by a meta dict and a compact list-based row format.

### Open TODOs

- The JSON responses can get large. Options: stream the data chunk by chunk (useful when data transfer or memory becomes a problem), reuse the floodlight import, or compress with a decoder in the frontend.

## `floodlight_convert`

`floodlight.io.dfl.read_position_data_xml` returns `(Dict[str, Dict[str, XY]], Dict[str, Code], Dict[str, Code], Dict[str, Teamsheet], Pitch)`: position data, possession, ball status, teamsheets and pitch.

### Open TODOs

- `FloodlightConvert.call`: the KPI computation (step "COMPUTE") and the choice of output type (see `packages/data/src/data/plugins/tracking_data.py`). The output is `FloodlightData`, whose fields are open too ([packages.md](../packages.md)).

## `dbscan`

### Open TODOs

- `DBScanClustering.call`: drop the noise results (`cluster id = -1`).
