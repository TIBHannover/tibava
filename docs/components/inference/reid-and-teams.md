# ReID and team clustering (`osnet_reid`, `team_clustering`)

The plugins that give player tracks global identities and teams. Code: `inference_ray/src/inference_ray/plugins/` (`osnet_reid.py`, `reid/`, `team_clustering.py`, `team/`).

## OSNet ReID

`osnet_reid.py`, class `OSNetReID`: global identities for the player tracks.

1. Per decoded frame, the player boxes of the tracklets (entity id 0, i.e. the ball and untracked detections, and the ball rows are left out).
2. Crops by `roi_align` (bilinear, `crop_size_x` × `crop_size_y`), embedded by a torchreid model loaded strictly from the allowlisted checkpoint. Boxes below `min_box_w` × `min_box_h` px abstain: their embedding is zero, so they never match a prototype.
3. `gallery_mode: protos`: the prototype gallery with the global-id lifecycle ([Global-id manager](#global-id-manager)); or `tracks`: a plain gallery.

Output: `mapping = {frame_time_ms: {track_id: global_id}}` (the frontend's `mergeReid` reads it), and per frame the arrays `tracks` (the player rows), `reid_ids` (int64) and `features`.

### Prototype gallery

`reid/gallery.py`, class `ProtoGallery`: an online ReID gallery with

- L2-normalised features;
- one EMA prototype per identity;
- one recent-feature cache per identity;
- a conservative update policy with match / update thresholds;
- an ambiguity margin on the best vs. second-best score.

`_score_matrix` computes the blended prototype + cache cosine score for every (feat, pid) pair. It is equivalent to calling `_similarity_to_pid` for each pair, but computed as two matmuls plus a short per-id loop instead of an `n · m` Python loop that re-stacks each id's cache every time.

### Global-id manager

`reid/gid_manager.py`, class `GlobalIDManager`: lifecycle manager on top of `ProtoGallery`.

`ProtoGallery` acts as the appearance storage (`prototype: Dict[int, np.ndarray]`, `cache: Dict[int, deque]`, `last_seen: Dict[int, int]`). The manager adds:

- tracker id ↔ global id mapping;
- active / lost / retired states: active → lost after `active_ttl` unseen frames → retired after `lost_ttl`;
- re-entry matching to lost ids, with a spatial gate;
- one-to-one assignment over candidate subsets.

`keep_tracker_binding`: a tracker id keeps its global id while that id is lost (not once retired), so a track that reappears after more than `active_ttl` frames continues its id instead of having to win a re-entry match. ReID then only merges new tracker ids into identities and never splits a tracker's track; an offline tracker (GTA-Link) outputs long tracks with gaps that the default would split.

## Team clustering

`team_clustering.py`, class `TeamClustering` (plugin), and `team/clustering.py` (features and clustering): a team per player track.

1. The player tracks from the tracklets: entity id 0 (ball, untracked detections) and the ball rows are left out; the referee tracks too with `keep_referees` (they keep `object_tracker`'s class-based team); and the bystander tracks with `skip_bystanders` (`pitch_filter` marks the tracks off the pitch so).
2. With `embedding_only` and `embedding_source: tracker` (default), the per-track embeddings the tracker exported with the tracklets (`BboxesData.load_track_embeddings`, see [tracking.md](tracking.md#tracker-interface)) are used: every box, no decoding; tracks with fewer than `min_samples_per_track` boxes get none. Steps 3–4's crops only run without them (`embedding_source: crops`, colour features, or tracklets without exported embeddings: no GTA-Link, or edited in the bbox editor).
3. Up to `max_samples_per_track` boxes per track, evenly spaced over the track, chosen from the geometry alone (boxes below `min_box_w` × `min_box_h` px or outside the frame do not crop).
4. One decoding pass up to the last sampled frame: the sampled boxes are cropped (`roi_align`, as in `osnet_reid`), and get their colour feature and / or OSNet-AIN embedding (`hsv_only` / `embedding_only`).
5. Median feature per track, KMeans (or HDBSCAN) over the tracks into `K` clusters. The `num_teams` most populous clusters become the teams 0..num_teams-1 (ordered by size); the other clusters (goalkeepers, referees, outliers) and HDBSCAN noise become -1.

The plugin picks the samples from the box geometry, crops them and computes the embeddings; `team/clustering.py` holds the features and the clustering.

Output `teams_data`: `{frame_time_ms: {track_id: label}}` for every frame of a clustered track, with label 0..num_teams-1 for a team (largest first) and -1 for no team (another cluster, or too few crops or boxes). The frontend merge writes `label + 3` (`TeamId.TEAM_LEFT` + label) and `TeamId.BYSTANDER` for -1 into the tracklets.
