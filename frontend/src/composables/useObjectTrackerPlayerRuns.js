import { computed } from "vue";
import { usePlayerStore } from "@/stores/player";
import { usePluginRunStore } from "@/stores/plugin_run";
import { usePluginRunResultStore } from "@/stores/plugin_run_result";

// Finished player-tracking object_tracker (or legacy bytetrack) runs of the current video, no "bboxes_ball" runs.
// Same check as usePositionDataStatus.js's isBallTrackerRun; keep them in sync.
const formatLocalDate = (dateString) => {
  if (!dateString) return "";
  let isoString = dateString.replace(" ", "T");
  if (!isoString.endsWith("Z")) {
    isoString += "Z";
  }
  const date = new Date(isoString);
  const isoDate = date.toISOString().slice(0, 10);
  const localTime = date.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
  return `${isoDate} ${localTime}`;
};

export function useObjectTrackerPlayerRuns() {
  const playerStore = usePlayerStore();
  const pluginRunStore = usePluginRunStore();
  const pluginRunResultStore = usePluginRunResultStore();

  const isBallTrackerRun = (pluginRunId) =>
    pluginRunResultStore.forPluginRun(pluginRunId).some((r) => r.name === "bboxes_ball");

  const objectTrackerPlayerRuns = computed(() => {
    return pluginRunStore
      .forVideo(playerStore.videoId)
      .filter((e) => ["bytetrack", "object_tracker"].includes(e.type) && e.status === "DONE")
      .map((e) => ({ id: e.id, name: formatLocalDate(e.date) }))
      .filter((e) => !isBallTrackerRun(e.id));
  });

  return { objectTrackerPlayerRuns, formatLocalDate };
}
