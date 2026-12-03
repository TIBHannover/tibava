# Frontend TODOs

Vue 3 app (`frontend/`). Paths below are relative to the repo root. See [README.md](README.md) for the conventions.

Rule since 2026-11-17: the frontend is changed only for trivial edits (deleting an entry, a string, a one-line fix). Everything else that backend or inference work would need in the frontend is collected here as future work.

## Plugin catalogue

- [ ] Remove the translation keys of the plugins removed from the catalogue (`modal.plugin.<name>.*` for audio_rms, audio_freq, audio_amp, whisper, face_clustering, insightface_identification, deepface_emotion, insightface_facesize, color_analysis, color_brightness_analysis, clip, clip_ontology, x_clip, places_classification, place_clustering, blip_vqa, ocr, shotdetection, shot_density, shot_type_classification, shot_scalar_annotation, bytetrack, and the groups audio/face/color/identification) from `en.json`/`de.json`, after checking nothing else uses them. Left in place by the plugin cleanup (`75fc36ec`).
- [ ] Face-cluster views start `cluster_to_scalar` (`ClusterItemCard.vue`) and read `face_clustering` runs (`stores/cluster_timeline_item.js`). Both plugins are removed (`75fc36ec`); the button now gets `plugin_unavailable`, as it did before because they were never deployed. Hide or remove it, and decide what the cluster views show for old runs. ([ClusterItemCard.vue](../../frontend/src/components/tibava/ClusterItemCard.vue), [cluster_timeline_item.js](../../frontend/src/stores/cluster_timeline_item.js))
- [ ] The standalone `bytetrack` plugin is removed (`75fc36ec`); old bytetrack runs still exist. When they no longer matter, drop bytetrack as a tracking source in `stores/bboxes.js`, `stores/position_data.js`, `useObjectTrackerPlayerRuns.js`, `usePositionDataStatus.js`, `usePluginParams.js`, `ModalPositionDataSelect.vue`, `ModalStatus.vue` and `VideoView.vue`. Until then the code keeps old runs readable.
- [ ] `pitch_filter` (backend, `tasks/pitch_filter.py`) has no form; nothing in the UI starts it. Add one to the position-data flow if it should be used.

## Plugin forms

- [ ] **One definition per plugin form, catalogue from the backend (T11, T19, ADR 0003).** `ModalPlugin.vue` still hard-codes a catalogue (10 plugins since the plugin cleanup); since `322c6acb` it shows only those that `plugin/available` reports as runnable. `usePluginParams.js` calls `ModalPlugin.vue` "retired", but `AppBar.vue` still mounts it for batch runs. Move the remaining forms into `usePluginParams.js` and build the batch dialog on `ModalPluginRun.vue`, listing plugins from `plugin/available`. Both files are still edited for one change (e.g. `5971dc15`, and `9bb11357` for the `half` default). (audit V11, B6 · [AppBar.vue:160](../../frontend/src/components/app/app-bar/AppBar.vue#L160), [ModalPlugin.vue:182](../../frontend/src/components/app/app-bar/ModalPlugin.vue#L182))
- [ ] `team_clustering` form: the colour defaults (`use_green_mask` … `use_central_band`, `min_pixels`, `min_crop_w/_h`) differ from the serializer's; they only matter with `embedding_only: false`. (code · [usePluginParams.js](../../frontend/src/composables/usePluginParams.js))
- [ ] Add a dedicated view for all calibration plugins. (code · `ModalPlugin.vue` → [frontend/plugin-forms.md](../components/frontend/plugin-forms.md))

## Plugin runs

- [ ] **"Restart" button for UNKNOWN runs** in `ModalStatus.vue`/`ModalPluginRun.vue`, once the backend has `plugin/run/restart` (BACKEND.md › Plugin runs). For `restart_needs_uploads`, open the plugin form again. Moved here from BACKEND.md on 2026-11-17.
- [ ] `ModalStatus.vue` shows a `failure_reason` only for ERROR runs, so an interrupted run that was not re-queued (`failure_reason.details.not_requeued`: `interrupted_again`, `uploaded_files`, `has_results`, `too_old`, `owner_missing`, `unknown_plugin`, `parameters_invalid`, `no_request_parameters`) shows no reason. Add texts under `modal.plugin.failure.interrupted` (en/de) and show them for UNKNOWN runs too.

## Calibration

Done so far: lens profile picker (`LensProfileSelect.vue`, `ModalVideoLensProfile.vue`, `stores/lens_profile.js`) with aspect warnings, lens self-calibration (`calibration_lens_solve`, chosen by `calibrationParams()` when the video has no profile), the pitch-lines toggle (`showPitchOverlay`), and `failure_reason` texts in `ModalStatus.vue` (en/de). Open:

- [ ] **Calibration details.** Each calibration row shows only its lens, the reprojection error and the `lens_notice` ([CalibrationList.vue:104](../../frontend/src/components/calibration-asset/CalibrationList.vue#L104)). Show the camera pose (position, height, tilt, FOV; `camera_pose` is already in every calibration of `calibration_assets/list`). For lens-solve runs, also show the solver stats (markings used and dropped, line RMS, pose RMSE, horizontal FOV). These are in `lens_intrinsics.solver`, which the asset returns only for its active calibration, so `Calibration.to_dict` has to return them as well ([models.py:952](../../backend/src/backend/backend/models.py#L933)). Label the reprojection error as measured on the clicked points, so it is optimistic. Link to the pitch overlay from there.
- [ ] **Show the camera motion.** `Video.camera_motion` (`static`/`pan`/`zoom`/`pan_zoom`/`unknown`) is set after every upload by `camera_motion_classification` and is in `video/list`, but the UI never shows it. Show it as a chip next to the calibration choice, with keys under `modal.plugin.camera_motion.*` in `en.json` and `de.json`. The lens solver accepts only `static` and otherwise falls back to a fit without lens correction (`lens_notice`). The chip should say so before the run, not only after it.
- [ ] **Offer a re-run after the lens profile changes.** `video/lens_profile/set` leaves existing calibrations as they are (they keep their `lens_intrinsics`). After saving a new profile, offer to re-run the calibration of the video's assets. ([ModalVideoLensProfile.vue:85](../../frontend/src/components/video/ModalVideoLensProfile.vue#L81))
- [ ] **Point placement hints.** Tell the user to place at least 6 points that are not on one line and spread over the image, and that more points make the calibration more accurate. Today only the lens solver's plugin description says this; the DLT description and the point editor don't (en/de).
- [ ] **Line annotation.** Let the user trace visible pitch lines (touchlines, halfway line, box lines) as polylines, with a hint which lines suit best. Uses: guidance for the lens solver, which today finds the markings around the clicked landmarks itself, and a starting point for automatic correspondence detection. Needs backend support.
- [ ] **Camera prior card.** A separate card that narrows the calibration search before the run. It has the stand segments around a top-down pitch (camera position within one segment), a view cone for pan, tilt and horizontal FOV, the visible ground footprint, a Tight/Medium/Loose tolerance, and the resulting search-space bounds. It also offers a static mode or a per-keyframe mode for auto-follow exports, and resolves the pitch symmetry from the camera side. A design prototype exists outside the repo. Needs a solver that takes a prior; `calibration_lens_solve` takes none today.

## Video player

- [ ] When a browser can neither use hls.js (`Hls.isSupported()` false) nor play HLS natively, `VideoPlayer.vue` silently sets no source, and pressing play fails with "The element has no supported sources". Show a message instead ("this browser can't play H.264/HLS"). Seen in VS Code's built-in browser, whose Electron build has no H.264/AAC codecs; Firefox and Chrome are fine. ([VideoPlayer.vue:1359](../../frontend/src/components/analysis-view/cards/VideoPlayer.vue#L1287))

## Timelines

- [ ] Offer visualization options for timeline types other than `SCALAR`. Only line and color charts exist today. (code · `ModalTimelineVisualization.vue` → [frontend/plugin-forms.md](../components/frontend/plugin-forms.md))
- [ ] Unspecified follow-up after annotating segments. The empty `// TODO` sits after `annotateSegments` and before the dialog closes, which suggests a refresh or user feedback. Clarify it or remove it. (code · `ModalTimelineSegmentAnnotate.vue` → [frontend/plugin-forms.md](../components/frontend/plugin-forms.md))

## App setup and config

- [ ] **Move the stores to real API status codes (T13, ADR 0005).** Since 2026-10-30 the backend answers errors with real status codes. Errors that used to be HTTP 200 carry `X-Legacy-Error-Status`, and the interceptor in `plugins/axios.js` resolves them so stores keep reading `res.data.status`. Migrate store by store to handling rejections (`error.response.data.type`), then remove the interceptor and the header (`backend/utils/api.py` `LEGACY_ERROR_HEADER`). Stores that already relied on 4xx/5xx (upload, `plugin/run/new`, `user/get`) are unchanged. (audit V5)

## Routing

- [ ] Re-test: opening `/admin` directly (reload, bookmark) redirected admins to the video list, because the first navigation ran before `bootstrap()` had loaded the user. The guard now fetches the user itself when `loggedIn` is set but `role` is not; whether `loggedIn` is already set at that point needs a check in the browser. ([router/index.js:52](../../frontend/src/router/index.js#L52))

- [ ] Texts (en/de) for the `analyser_*` failure reasons from `1b038fa1` (`analyser_plugin_failed`, `analyser_input_not_found`, `analyser_plugin_not_deployed`, `analyser_inference_unreachable`, `analyser_inference_timeout`, `analyser_invalid_response`, `analyser_job_lost`, `analyser_missing_output`). Until they exist, the frontend shows the backend's English message. Left out of PR #50, added 2026-12-03.

## Translations

- [ ] `de.json` lacks about 250 keys that `en.json` has (e.g. `modal.admin.*`, `modal.bounding_box.*`, `guidelines.*`, `calibration_asset.marker.*`), and `en.json` lacks some that `de.json` has (e.g. `data.options.*`, `analysis_view.sports.*`). They fall back to English since `8b856055`; translate them. Counted 2026-11-13.
- [ ] Other dialogs still show raw error codes: only `ModalError.vue` translates (`modal.error.messages.<code>`), and only the video upload uses it. Tracking data upload (`quota_exceeded`, `file_too_large`, the new `validation_error`) and plugin uploads report errors their own way. Found 2026-11-13.

## Result data

- [ ] Check in the browser that result data arrives where it is drawn, now that listings without `add_results` really come without data (BACKEND.md): scalar timelines ([timeline.js](../../frontend/src/stores/timeline.js) loads the data per run before the timelines reach the store), the shot list's thumbnails ([video.js](../../frontend/src/stores/video.js) loads the newest thumbnail run), and results of a run that finishes while the view is open (`loadResultsForRun`). The bundle builds; this was not clicked through. Added 2026-11-13.
- [ ] `ModalTimelineExport.vue`, `VisualizationGraph.vue` and `Timeline.vue` read `result.data` straight from the store. They are covered by the timeline store's load, but would break for a timeline whose result is fetched some other way; move them to `forPluginRunWithData`.

## Cleanup

- [ ] Remove the orphan components `timeline/ModalAnnotation.vue`, `calibration-asset/ModalReferenceObjectDelete.vue` and `visualization/VideoVisualization.vue`. Nothing imports them. (audit D4)
- [ ] Build the bundle with `npm ci` instead of `npm install` so it follows `package-lock.json` (T6). (audit V8)

## Done (delete after the next release note)

`f143b373` (PR #51) is on `develop` since 2026-12-03 (`e6532fbb`), not deployed. `75fc36ec` (merged into `develop` on 2026-11-19) and `8b856055` are deployed on dev (`deploy-dev` @ `121bb325`, 2026-11-19), not on prod. All other hashes are deployed on both servers with `0635f1f1` (2026-11-06).

- [x] `object_tracker` player runs can add `yolox_sn_ball` as ball detector (`ballDetectorField`, both dialogs; default none; the low-fps hint also shows for it). Exception to the trivial-edits rule, agreed with the maintainer (branch `feature/ui-ball-detector`).
- [x] The commented-out bootstrap block in `main.js`, with its stale-auth TODO, is deleted (`f143b373`, PR #51).
- [x] The batch dialog (`ModalPlugin.vue`) lists only plugins the backend has: the entries of the removed plugins, of ten plugins that never had a backend task, and of `bytetrack` are gone (the audio, face, colour and identification groups with them), as is the disabled shot-detection option in `ModalVideoUpload.vue`. The `n_fft` slider item went with the audio entry. Deletions only; the bundle builds (`75fc36ec`).
- [x] German `admin_panel` section, English as the fallback locale (`fallbackLocale` default `en`), translated upload errors in `ModalError.vue` (`quota_exceeded`, `file_too_large`, `wrong_file_extension`), and a video upload that fails without a response opens the error dialog (`8b856055`).

- [x] 🔴 B6 the batch-plugin dialog offers only plugins whose Ray plugins are running (`plugin/available`), and `plugin/run/new` rejects the rest (`322c6acb`).
- [x] B5 `app.config.js` uses the same-origin `/api` and `/thumbnails` on every branch; `npm run serve` proxies them (`d8cafef8`, `8bfcb555`).
- [x] B7 axios sends the CSRF token (`withXSRFToken: true`) (`e7834d1f`).
- [x] Detector checkpoints: no change needed. The frontend sends no detector checkpoint, and the backend accepts only each detector's preset (`c98278c1`, ADR 0004).
- [x] The upload dialog accepts the same video formats as the backend (`VIDEO_EXTENSIONS` in `ModalVideoUpload.vue`, file picker `accept`, en/de texts), not only `.mp4` (branch `fix/video-upload-formats`).
