# Data stores (`frontend/src/stores/`)

How the Pinia stores hold position data, tracker results and their merges, calibration clicks and event data. Code: `frontend/src/stores/`, `frontend/src/plugins/compact_posdata.js`, `frontend/src/workers/`.

## Compact position data

`plugins/compact_posdata.js`, `CompactPositionData`: column-oriented TypedArray storage for position data. It reduces memory from ~300–500 MB (nested JS objects for 135k frames) to ~45 MB by storing player data in contiguous typed arrays instead of per-frame arrays of boxed numbers.

| Array | Content |
|---|---|
| `timestamps[i]` | millisecond timestamp of frame i |
| `frameOffsets[i]` | start index in the player arrays for frame i; `frameOffsets[i+1] - frameOffsets[i]` = players in frame i |
| `playerIds`, `teamIds`, `gameSections`, `xCoords`, `yCoords` `[offset]` | one player entry |

The conversion from the backend's `{timestamp_ms: [[pid, tid, gs, x, y], ...]}` also precomputes the player list, game sections and halftime boundaries in the same pass.

`stores/posdata_worker.js` caches `trackingDataId → { posData, metaData }` in memory for the browser session (cleared on reload); it replaced IndexedDB to avoid the `structuredClone` cost. `workers/posdata.worker.js` runs the heavy computation off the main thread: running distance, heatmap / movement points and CSV export. Each request carries an `id` so the main thread can match responses to promises.

## Position-data selection and reload

`stores/position_data.js`.

- `positionDataMode`: the source `ModalPositionDataSelect.vue`'s `confirmSelection` last picked (`'manual' | 'bytetrack' | 'object_tracker' | null`). It is persisted so `restoreFromCache` knows which restore path to take after a reload; it is the only non-id value here, hence it lives in this store rather than `bboxesStore` / `calibrationAssetStore`.
- `restoreFromCache` restores the one previously selected dataset from `positionDataMode` and the source-specific ids persisted on this store, `bboxesStore`, `calibrationAssetStore` and `topViewStore`; a reload never re-fetches everything. Its tracker branch mirrors `confirmSelection` with the persisted run ids (the modal's own v-models aren't persisted, and the modal isn't open across a reload). It deliberately leaves `selectedTimeRange` alone: it is persisted already, and re-deriving "full match" would discard it on every reload.
- It snapshots `topViewStore.teamClusteringRunId` / `reidRunId` before reloading the tracker run: `transformBBoxToPositionDataTopView` treats any full load as fresh and resets both, so reading them afterwards would skip redoing the merges.
- It fetches `calibrationAssetsList` first: normally `ModalPositionDataSelect.vue`'s mount populates it, but that modal never opens on a reload, and `loadCalibrationAsset` does a synchronous `.find()` on it.
- Clearing the selection removes the position data and everything derived from it (top-view pitch data, bbox overlay and tracker-run ids, KPI data) without touching calibration mode, pitch grid / zones or event data. The "Position data" menu on the TopView / VideoPlayer / Heatmap / KPI cards uses it so their empty state (`PositionDataMenu`) comes back without navigating to the video view.

`stores/top_view.js`, `stores/visualization.js`: the pitch's area size (`currentAreaSize`, e.g. "full" vs. a half) lives in `topViewStore`, persisted there, although it is one of the KPI / heatmap toolbar settings (the others are in `visualizationStore`, persisted for the session). It is set together with `currentSport.areaImage` / `widthRel` / `heightRel` in `onSportChange()`; proxying it through the visualization store needed a circular import between the two stores, which made the pitch image and the selected area desync after a reload. On mount the persisted area is kept if the video's sport defines it.

## Tracker runs and merges

`stores/top_view.js`, `stores/bboxes.js`.

- The player run's raw bboxes (`bboxesStore.bboxDataActive`) and the separately tracked ball run's (`bboxBallDataActive`) are combined per frame time, in video space (`b[5..8]` = x, y, w, h), and re-parsed on every call, since `_projectBboxDataToPitch` mutates its input. The video overlay (`bboxDataInterpolated`) and the pitch view (`positionDataTopView`) are rebuilt from them after loading or editing either run; the pitch projection comes from the backend, and a rebuild superseded by a newer one while waiting is dropped.
- **Ball run**: an `object_tracker` run without a tracker, filtered to the ball class, merged into the pitch view and the video overlay. Its state (`bboxBallDataActive` / `bboxBallMetaData` / `bboxBallPluginRunId`) is kept apart from the player run, which `bboxDataActive` / `bboxPluginRunId` must keep pointing at for editing. Plain-object path only (no manual / compact merge).
- **Source run index** (`BBOX_SOURCE_RUN_IDX`): a trailing index on each merged tracklet names the plugin run it was loaded from. `team_id` can't be used for that once edits change it (including across the "0 = ball" boundary). Consumers (e.g. `ModalBboxUpdate.vue`) read it to route edits and deletes; it is never sent to the backend.
- **Team names**: the custom name from meta, else a stable "Team A", "Team B", … by ascending `team_id` among real teams (>= 3), shared so the matchup title and both toggle-entities overlays agree.

### Merges

- **Team assignment** (`mergeTeamAssignment`): applies a `team_clustering` result (`TeamsData: {frame_time: {track_id: cluster_label}}`) to the player run by overwriting `b[1]` (`team_id`) in `bboxDataActive`. `team_clustering` writes raw cluster indices (0..K-1, or -1 for HDBSCAN noise), not the app's `TeamId` convention (0 ball, 1 bystander, 2 referee, 3+ teams), so clusters are offset into the team range and noise becomes bystander. The result is then **baked** into the tracker run (`bboxesStore.replaceBboxData`, backend `BoundingBoxesReplace`): otherwise every bbox edit's response (the run's own un-merged data) or a reload had to reapply the merge and silently clobbered manual per-box team corrections. Once persisted, the flag is cleared, and the run is treated as a plain tracker run (edits, including bulk "all team" ones, persist normally).
- **ReID** (`mergeReid`): applies an `osnet_reid` result (`ReIDData: {frame_time: {old_track_id: new_reid_id}}`) by overwriting `b[0]` (track / player id). It is a one-time mutation that must run *after* `mergeTeamAssignment`, whose mapping is keyed by the original track ids. The raw mapping is kept on `bboxesStore.bboxReidMapping`, and `translatePlayerId` reverses the swap for a frame before edits / deletes are sent, so editing works without backend changes. Single-box edits are translated; bulk "apply to all player id" edits are not (one reid identity can map to several original track ids over time), and that mode is hidden in `ModalBboxUpdate.vue` while a ReID merge is active.
- **Editing merged data**: while a merge is browser-only (an active `mergeReid`, which is never baked, or the moment before `mergeTeamAssignment`'s bake has resolved), the server's response to an edit is still the run's raw data; replacing `bboxDataActive` with it would drop the merge for every row except the edited one. `bboxesStore.updateBboxData` then routes to a client-side copy of what `BoundingBoxesChange` does server-side, applied to the merged data, using the as-displayed (untranslated) request so the ids match `bboxDataActive`.

## Calibration frames

`stores/calibration_asset.js`, annotated frames. The clicks are kept per annotated frame, not on the objects: `{ [frame key]: { [object id]: [{x, y, z}, ...] } }`. The frame the player sits on is the one being edited (`activeFrameKey`); the objects' `videoCoordsRel` are only a view of it, so everything that draws them works unchanged. Jumping to another frame doesn't overwrite anything: it shows that frame's clicks, or an empty frame to annotate.

The backend pools every frame's clicks into one homography fit, so the gain of several frames is coverage: a marker hidden behind a player in one frame can be placed in another. It assumes the camera doesn't move between those frames ([backend/calibration.md](../backend/calibration.md#annotated-frames)).

Frame keys are the player's time in whole milliseconds, as a string. `UNKNOWN_FRAME` holds the clicks of assets saved before the time was recorded; there is no frame to jump back to.

The projected markings (pitch lines in the video, and each object's pitch position next to where it was clicked) are on by default: in calibration mode they are the main feedback on whether a calibration is good. Entering calibration mode turns them on, leaving it hides them (`AnalysisView`).

## Plugin runs

- `stores/plugin_run.js`: `thumbnail` (gallery cover) and `camera_motion_classification` (fills `video.camera_motion`) are started by the backend after every upload and can't be started by hand. They stay out of the status list, its delete pickers, the running-plugins badge and the video card's batch bar.
- The per-video batch: a run joins when it is first seen in flight and stays after it finishes, so the card's progress bar runs through to 100 % instead of jumping back whenever a run drops out. Runs from an earlier visit were never seen active and are never counted.
- `stores/plugin_run_result.js` coalesces identical concurrent `fetchForVideo` calls onto one promise. A single global `isLoading` flag used to drop any call arriving during another fetch (e.g. `ModalPositionDataSelect`'s mount fetch losing to the video load's), leaving its tracker classification on stale results.

## Event data

`stores/events.js` is a placeholder: there is no backend for event data yet.

- The event types stand in for what a future CV pipeline (action spotting, with xG / VAEP scoring on top, see `TabWindowEvents.vue`) would emit, keyed by a stable `event_type` id as a real `PluginRunResult` payload would be. Labels come from i18n (`visualization.events.event_type.*`); icon and colour stay in the store as a display concern.
- The dummy events are a stand-in for a future `PluginRunResult` (`TYPE_EVENTS`): a flat list of `{ id, event_type, timestamp, player_id, team_id, VAEP, x, y }`, with timestamps on the same clock as `playerStore.currentTime` / `topViewStore.sortedFrameKeys` and ids resolving through `topViewStore.metaDataTopView` like position and KPI data. Once a real detector exists, only `_dummyEventsForSeed()` needs replacing with a fetch (triggered from `selectEventDataSet`).
- Values: xG (pre-shot goal probability) only for shots; xSuccess (executed as intended) and xImpact (context-weighted match-outcome value, see `xImpact_Revision_D2.pdf`) for every event type. Representative placeholders, not realistic.
- Dummy events need plausible players: event data is meant to be independent of position data (an action-spotting plugin would run on the raw video; `EventDataMenu.vue` doesn't gate on position data), so two 11-a-side rosters on team ids 3 / 4 (red / blue in `teamColorMapping`) are used when no position data is loaded. The shared time-range selector is then seeded from the data set's event span while it is still at the `{0, 0}` default.
- "Upload" adds a client-side entry instead of an API upload (`uploadEventDataSet`, `ModalEventDataUpload.vue`); selecting it is a separate step via `ModalEventDataSelect`, as for position data. The upload progress / ETA plumbing is ready for a real `/event_data/upload` endpoint: pass `onEventUploadProgress` to that axios call and wrap it in `startEventUpload()` / `finishEventUpload()`.
- Clearing the selection keeps `eventDataSets` (used by "Create new event data" so earlier sets stay selectable); `resetEventData` also wipes the list. It runs when `AnalysisView` unmounts: event data sets are per video, and although they are sessionStorage-persisted (surviving a reload of the same video), the next video opened in the tab must start clean. Display preferences (selected types, visible KPI columns, sort) stay.
- Playback position: the next event at or after the current time drives the timeline's "you are here" framing in chronological order; `nextEventId` is the table-order form `EventsList.vue` uses for its "up next" highlight.
- `jumpToEvent` seeks a few seconds *before* the clicked event (`leadMs`) to show its build-up, and pins the highlight to the clicked event meanwhile, since another event inside that lead-in would otherwise take the highlight. The pin is cleared once playback reaches the next event after the clicked one (not re-derived on the fly, so rewinding into the lead-in doesn't revive it), or immediately on a manual seek elsewhere (dragging `EventsTimeline.vue`'s time line or clicking its blank track; call the release alongside `setTargetTime`).

### Open TODOs

- A backend for event data: an endpoint to upload event data sets and a `TYPE_EVENTS` plugin result, replacing the client-side placeholders.
