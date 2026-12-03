import { ref } from "vue";
import { defineStore } from "pinia";
import axios from "../plugins/axios";
import config from "../../app.config";
import { usePlayerStore } from "@/stores/player";
import { usePluginRunStore } from "@/stores/plugin_run";
import { usePluginRunResultStore } from "@/stores/plugin_run_result";
import { useTopViewStore } from "@/stores/top_view";
import { useCalibrationAssetStore } from "@/stores/calibration_asset";

export const useBboxesStore = defineStore(
  "bboxes",
  () => {
    const playerStore = usePlayerStore();
    const pluginRunStore = usePluginRunStore();
    const pluginRunResultStore = usePluginRunResultStore();
    const topViewStore = useTopViewStore();
    const calibrationAssetStore = useCalibrationAssetStore();

    const bboxDataActive = ref({});
    const bboxMetaData = ref(null);
    const bboxDataInterpolated = ref({});
    const bboxDataTopView = ref({});
    const bboxDataLoaded = ref(false);

    const bboxPluginRunId = ref(0);

    // Separately-run ball-tracking result (no tracker, ball class only), merged into
    // bboxDataInterpolated/positionDataTopView by topViewStore.mergeBallTracking. Tracked
    // here so edits/deletes of a ball bbox can be routed to the correct plugin run instead
    // of the player run's (see updateBboxData/deleteBboxData below).
    const bboxBallDataActive = ref(null);
    const bboxBallMetaData = ref(null);
    const bboxBallPluginRunId = ref(null);

    // osnet_reid mapping ({frame_time: {old_track_id: new_reid_id}}) set by mergeReid; translatePlayerId sends edits with the original id.
    const bboxReidMapping = ref(null);

    const isLoading = ref(false);

    const loadBboxData = async (pluginRunId) => {
      let hasValidData = false;
      bboxPluginRunId.value = pluginRunId;

      try {
        const _bboxData = await Promise.all(
          pluginRunStore
            .forVideo(playerStore.videoId)
            .filter(
              (e) =>
                ["bytetrack", "object_tracker"].includes(e.type) &&
                e.status === "DONE" &&
                e.id === pluginRunId
            )
            .map(async (e) => ({
              ...e,
              results: await pluginRunResultStore.forPluginRunWithData(e.id, playerStore.videoId),
            }))
        );

        if (!_bboxData.length || !_bboxData[0]?.results?.length) {
          return [];
        }

        hasValidData = true;

        bboxDataActive.value = _bboxData[0]?.results[0]?.data?.bboxes;
        bboxMetaData.value = _bboxData[0]?.results[0]?.data?.meta_data ?? null;
      } finally {
        if (hasValidData) {
          bboxDataLoaded.value = true;
        } else {
          bboxDataLoaded.value = false;
        }
      }
    };

    // Single-box edits go out with the original track_id; bulk "all player id" edits are hidden while a ReID merge is active.
    const translatePlayerId = (bboxData) => {
      if (!bboxReidMapping.value || bboxData.applyAllPlayerId || bboxData.applyAllTeamId) {
        return bboxData;
      }
      const [frameKey] = String(bboxData.bboxId).split("-");
      const frameMapping = bboxReidMapping.value[frameKey];
      if (!frameMapping) return bboxData;

      const originalId = Object.entries(frameMapping).find(
        ([, newId]) => newId === bboxData.playerId
      )?.[0];
      if (originalId === undefined) return bboxData;

      return {
        ...bboxData,
        playerId: Number(originalId),
        bboxId: `${frameKey}-${originalId}`,
      };
    };

    const updateBboxData = async (bboxDataAsDisplayed) => {
      if (isLoading.value) return;
      const bboxData = translatePlayerId(bboxDataAsDisplayed);
      isLoading.value = true;
      const params = ref({});

      if (!bboxData.applyAllPlayerId && !bboxData.applyAllTeamId) {
        params.value = {
          object_tracker_run_id: bboxData.bytetrackRunId,
          bbox_id: bboxData.bboxId,
          player_id: bboxData.playerId,
          new_player_id: bboxData.newPlayerId,
          team_id: bboxData.teamId?.id ?? bboxData.teamId,
          new_team_id: bboxData.newTeamId,
        };
      } else if (bboxData.applyAllPlayerId) {
        params.value = {
          object_tracker_run_id: bboxData.bytetrackRunId,
          player_id: bboxData.playerId,
          new_player_id: bboxData.newPlayerId,
          team_id: bboxData.teamId?.id ?? bboxData.teamId,
          new_team_id: bboxData.newTeamId,
          update_all_player_id: bboxData.applyAllPlayerId,
        };
      } else if (bboxData.applyAllTeamId) {
        params.value = {
          object_tracker_run_id: bboxData.bytetrackRunId,
          team_id: bboxData.teamId?.id ?? bboxData.teamId,
          new_team_id: bboxData.newTeamId,
          update_all_team_id: bboxData.applyAllTeamId,
        };
      }

      try {
        const res = await axios.post(
          `${config.API_LOCATION}/position_data/bboxes/edit`,
          params.value
        );
        if (res.data.status === "ok") {
          // Route the refresh to whichever plugin run was actually edited, so the
          // merged view (VideoPlayer overlay + TopView) reflects the change without
          // dropping the other run's data.
          if (bboxData.bytetrackRunId === bboxBallPluginRunId.value) {
            topViewStore.refreshBallBboxData(res.data.entry.bboxes, res.data.entry.meta_data);
          } else if (topViewStore.teamClusteringRunId || topViewStore.reidRunId) {
            // The response is un-merged data: patch the edit onto the merged copy instead (docs/components/frontend/data-stores.md, Merges).
            topViewStore.applyLocalBboxEdit(bboxDataAsDisplayed);
          } else {
            bboxMetaData.value = res.data.entry.meta_data ?? null;
            topViewStore.transformBBoxToPositionDataTopView(
              calibrationAssetStore.calibrationAssetId,
              bboxPluginRunId.value,
              res.data.entry.bboxes
            );
          }

          if (bboxData.applyAllPlayerId || bboxData.applyAllTeamId) {
            bboxDataUpdateSuccess.value = true;
          } else {
            bboxDataSingleUpdateSuccess.value = true;
          }
        }
      } finally {
        isLoading.value = false;
      }
    };

    const deleteBboxData = async (bboxDataAsDisplayed) => {
      if (isLoading.value) return;
      const bboxData = translatePlayerId(bboxDataAsDisplayed);
      isLoading.value = true;
      const params = ref({});

      if (!bboxData.applyAllPlayerId && !bboxData.applyAllTeamId) {
        params.value = {
          object_tracker_run_id: bboxData.bytetrackRunId,
          bbox_id: bboxData.bboxId,
        };
      } else if (bboxData.applyAllPlayerId) {
        params.value = {
          object_tracker_run_id: bboxData.bytetrackRunId,
          player_id: bboxData.playerId,
          delete_all_player_id: bboxData.applyAllPlayerId,
        };
      } else if (bboxData.applyAllTeamId) {
        params.value = {
          object_tracker_run_id: bboxData.bytetrackRunId,
          team_id: bboxData.teamId?.id ?? bboxData.teamId,
          delete_all_team_id: bboxData.applyAllTeamId,
        };
      }

      try {
        const res = await axios.post(
          `${config.API_LOCATION}/position_data/bboxes/delete`,
          params.value
        );
        if (res.data.status === "ok") {
          if (bboxData.bytetrackRunId === bboxBallPluginRunId.value) {
            topViewStore.refreshBallBboxData(res.data.entry.bboxes, res.data.entry.meta_data);
          } else if (topViewStore.teamClusteringRunId || topViewStore.reidRunId) {
            // See the matching branch in updateBboxData above for why the merged copy is
            // patched locally instead of being replaced by the server's raw response.
            topViewStore.applyLocalBboxDelete(bboxDataAsDisplayed);
          } else {
            bboxMetaData.value = res.data.entry.meta_data ?? null;
            topViewStore.transformBBoxToPositionDataTopView(
              calibrationAssetStore.calibrationAssetId,
              bboxPluginRunId.value,
              res.data.entry.bboxes
            );
          }

          if (bboxData.applyAllPlayerId || bboxData.applyAllTeamId) {
            bboxDataDeleteSuccess.value = true;
          } else {
            bboxDataSingleDeleteSuccess.value = true;
          }
        }
      } finally {
        isLoading.value = false;
      }
    };

    // Persists a full, client-computed bboxes array as the new data for a tracker run --
    // used by topViewStore.mergeTeamAssignment to permanently bake a team_clustering merge
    // into the run itself (see that function's comment for why: team_clustering writes into
    // its own separate plugin run and never touches the tracker's stored data on its own).
    const replaceBboxData = async (objectTrackerRunId, bboxesJson) => {
      const res = await axios.post(`${config.API_LOCATION}/position_data/bboxes/replace`, {
        object_tracker_run_id: objectTrackerRunId,
        bboxes: bboxesJson,
      });
      return res.data;
    };

    const showBoundingBox = ref(false);
    const viewBoundingBox = () => {
      showBoundingBox.value = !showBoundingBox.value;
    };

    // Video-overlay player-id label, independent of topViewStore.showPlayerId; on by default.
    const showPlayerId = ref(true);
    const viewPlayerId = () => {
      showPlayerId.value = !showPlayerId.value;
    };

    // Which entity kinds render on the video overlay. Mirrors topViewStore's
    // visibleEntityKinds/toggleEntityKind (same defaults), but kept as its own state for the
    // same reason as showPlayerId above.
    const visibleEntityKinds = ref({ player: true, ref: false, ball: true, rest: false });
    const toggleEntityKind = (kind) => {
      visibleEntityKinds.value = {
        ...visibleEntityKinds.value,
        [kind]: !visibleEntityKinds.value[kind],
      };
    };

    const bboxDataUpdateSuccess = ref(false);
    const bboxDataSingleUpdateSuccess = ref(false);
    const bboxDataDeleteSuccess = ref(false);
    const bboxDataSingleDeleteSuccess = ref(false);

    return {
      loadBboxData,
      updateBboxData,
      deleteBboxData,
      replaceBboxData,
      bboxDataActive,
      bboxMetaData,
      bboxDataLoaded,
      bboxDataInterpolated,
      bboxPluginRunId,
      bboxBallDataActive,
      bboxBallMetaData,
      bboxBallPluginRunId,
      bboxReidMapping,
      bboxDataTopView,
      showBoundingBox,
      viewBoundingBox,
      showPlayerId,
      viewPlayerId,
      visibleEntityKinds,
      toggleEntityKind,
      bboxDataUpdateSuccess,
      bboxDataSingleUpdateSuccess,
      bboxDataDeleteSuccess,
      bboxDataSingleDeleteSuccess,
    };
  },
  {
    // Only the ids needed to redo the tracker load on a reload (see
    // position_data.js's restoreFromCache) — the heavy bbox/meta data itself
    // is re-fetched from the backend, same as manual position data.
    persist: {
      pick: ["bboxPluginRunId", "bboxBallPluginRunId"],
      storage: sessionStorage,
    },
  }
);
