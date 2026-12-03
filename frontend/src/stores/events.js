import { defineStore } from "pinia";
import { ref, computed, watch } from "vue";
import { useTopViewStore } from "@/stores/top_view";
import { usePlayerStore } from "@/stores/player";
import { usePositionDataStore } from "@/stores/position_data";
import { useUploadTracker } from "@/composables/useUploadTracker";

// Placeholder event types for a future action-spotting pipeline (docs/components/frontend/data-stores.md, Event data); labels from i18n.
export const EVENT_TYPE_META = {
  goal: { icon: "mdi-soccer", color: "#2e7d32" },
  shot_on_target: { icon: "mdi-target", color: "#1565c0" },
  shot_off_target: { icon: "mdi-target-variant", color: "#78909c" },
  foul: { icon: "mdi-whistle", color: "#e65100" },
  card_yellow: { icon: "mdi-square", color: "#f9a825" },
  card_red: { icon: "mdi-square", color: "#c62828" },
  corner: { icon: "mdi-flag", color: "#00838f" },
  offside: { icon: "mdi-flag-outline", color: "#4527a0" },
  substitution: { icon: "mdi-swap-horizontal", color: "#6a1b9a" },
};
export const EVENT_TYPE_IDS = Object.keys(EVENT_TYPE_META);

// The KPI columns in EventsList.vue -- toggleable from TabWindowEvents.vue's display
// settings menu (see visibleKpiColumns below) the same way event types are, and
// individually sortable (see sortColumn/setSort below) alongside Time. Order here is
// also the table's column order.
export const KPI_COLUMN_META = {
  xg: { labelKey: "visualization.events.table.xg" },
  xsuccess: { labelKey: "visualization.events.table.xsuccess" },
  vaep: { labelKey: "visualization.events.table.vaep" },
  ximpact: { labelKey: "visualization.events.table.ximpact" },
};
export const KPI_COLUMN_IDS = Object.keys(KPI_COLUMN_META);

// No real detector exists yet, so there's no point mocking a full 90 minutes of events --
// the dummy generator only ever covers the first two minutes of the video (or, absent any
// position data to size a window against -- see eventsData below -- this fixed fallback).
const DUMMY_WINDOW_MS = 2 * 60 * 1000;

// Dummy rosters (team_id 3 / 4) so event data works standalone, without position data.
const FALLBACK_TEAM_IDS = [3, 4];
function fallbackPlayerList() {
  const players = [];
  for (const teamId of FALLBACK_TEAM_IDS) {
    for (let n = 1; n <= 11; n++) {
      players.push({ playerId: `${teamId}_${n}`, teamId });
    }
  }
  return players;
}

// Small dependency-free seeded PRNG (mulberry32) so the mocked events stay stable across
// reloads/re-renders for the same video instead of reshuffling every time.
function mulberry32(seed) {
  return function () {
    seed |= 0;
    seed = (seed + 0x6d2b79f5) | 0;
    let t = Math.imul(seed ^ (seed >>> 15), 1 | seed);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}
function hashSeed(str) {
  let h = 0;
  for (let i = 0; i < str.length; i++) {
    h = (Math.imul(31, h) + str.charCodeAt(i)) | 0;
  }
  return h;
}

// Builds a stable mock event list for a given event data set -- seeded off that set's own id
// (rather than the video id, as an earlier version of this did) so switching between several
// uploaded/selected sets in the same video actually looks different, and so events stay put
// across reloads/re-renders for the same selection. See eventsStore.eventsData for the caller.
function _dummyEventsForSeed(seedStr, players, windowEnd) {
  if (!players.length) return [];

  const rand = mulberry32(hashSeed(String(seedStr)));
  const count = 10 + Math.floor(rand() * 8); // 10-17 events
  const events = [];
  for (let i = 0; i < count; i++) {
    const type = EVENT_TYPE_IDS[Math.floor(rand() * EVENT_TYPE_IDS.length)];
    const player = players[Math.floor(rand() * players.length)];
    // VAEP-style action value -- goals swing a match's win probability far more than
    // routine actions, so they get a visibly higher (and much wider) value range.
    const vaep =
      type === "goal"
        ? Math.round((0.1 + rand() * 0.5) * 1000) / 1000 // 0.100 - 0.600
        : Math.round((0.001 + rand() * 0.079) * 1000) / 1000; // 0.001 - 0.080
    // Placeholder values: xG for shots only, xSuccess and xImpact for every event type.
    const isShot = type === "goal" || type === "shot_on_target" || type === "shot_off_target";
    const xg = isShot ? Math.round((0.05 + rand() * 0.85) * 100) / 100 : null; // 0.05 - 0.90
    const xsuccess = Math.round((0.5 + rand() * 0.5) * 100) / 100; // 0.50 - 1.00
    const ximpact =
      type === "goal"
        ? Math.round((-0.05 + rand() * 0.7) * 1000) / 1000 // -0.050 - 0.650
        : Math.round((-0.02 + rand() * 0.07) * 1000) / 1000; // -0.020 - 0.050
    events.push({
      id: `${seedStr}-${i}`,
      event_type: type,
      timestamp: Math.round(rand() * windowEnd),
      player_id: player.playerId,
      team_id: player.teamId,
      vaep,
      xg,
      xsuccess,
      ximpact,
      x: Math.round(rand() * 100) / 100,
      y: Math.round(rand() * 100) / 100,
    });
  }
  events.sort((a, b) => a.timestamp - b.timestamp);
  return events;
}

export const useEventsStore = defineStore(
  "events",
  () => {
    const topViewStore = useTopViewStore();
    const playerStore = usePlayerStore();
    const positionDataStore = usePositionDataStore();

    // Mirrors positionDataStore.positionDataList -- the "manually uploaded" event data sets a
    // user has added via ModalEventDataUpload (EventDataMenu.vue's "Upload event data"), picked
    // from later via ModalEventDataSelect. No backend endpoint exists yet (see uploadEventDataSet
    // below), so this is a plain client-side list rather than something fetched from the API.
    const eventDataSets = ref([]);
    // Which of eventDataSets (if any) is currently loaded -- drives eventsData below, same role
    // positionDataStore.positionDataId plays for position data. null until the user has actually
    // picked one via ModalEventDataSelect.
    const selectedEventDataSetId = ref(null);
    const hasEventData = computed(() => selectedEventDataSetId.value != null);

    // Stand-in for a future TYPE_EVENTS result (docs/components/frontend/data-stores.md, Event data).
    const eventsData = computed(() => {
      if (!selectedEventDataSetId.value) return [];
      const players = topViewStore.precomputedPlayerList.length
        ? topViewStore.precomputedPlayerList
        : fallbackPlayerList();
      const keys = topViewStore.sortedFrameKeys;
      const windowEnd = keys.length
        ? Math.min(keys[keys.length - 1], DUMMY_WINDOW_MS)
        : DUMMY_WINDOW_MS;
      return _dummyEventsForSeed(selectedEventDataSetId.value, players, windowEnd);
    });

    const selectedEventTypes = ref([...EVENT_TYPE_IDS]);
    // null = not yet initialized -- TabWindowEvents seeds this with "everyone selected" on
    // first use, same pattern as visualizationStore.kpiSelectedPlayerIds.
    const selectedPlayerIds = ref(null);

    // Which KPI columns TabWindowEvents' display settings menu has switched on -- all by
    // default. Unlike selectedEventTypes, allowed to go empty (hiding a column is just a
    // display preference, not a filter that could leave the table showing nothing).
    const visibleKpiColumns = ref([...KPI_COLUMN_IDS]);

    // Column the table is sorted by -- null means the natural (chronological) order
    // eventsData/filteredEvents already come in. Only Time ("timestamp") and the KPI
    // columns are sortable (see EventsList.vue); Event/Player/Team aren't.
    const sortColumn = ref(null);
    const sortDir = ref("asc");

    // Client-side entry instead of an upload (no endpoint yet); the progress plumbing is ready for one.
    const {
      isUploading: isUploadingEventData,
      progress: eventUploadProgress,
      etaSeconds: eventUploadEtaSeconds,
      start: startEventUpload,
      finish: finishEventUpload,
      onUploadProgress: onEventUploadProgress,
    } = useUploadTracker();

    function uploadEventDataSet({ title, format }) {
      const id = `manual-${Date.now()}-${Math.floor(Math.random() * 1e6)}`;
      eventDataSets.value = [
        ...eventDataSets.value,
        { id, title: title?.trim() || id, format: format ?? null, createdAt: new Date().toISOString() },
      ];
      return id;
    }

    function deleteEventDataSet(id) {
      eventDataSets.value = eventDataSets.value.filter((d) => d.id !== id);
      if (selectedEventDataSetId.value === id) {
        selectedEventDataSetId.value = null;
      }
    }

    // Clears the selection only, keeping eventDataSets (unlike resetEventData).
    function deselectEventData() {
      selectedEventDataSetId.value = null;
      selectedPlayerIds.value = null;
      pinnedEventId.value = null;
    }

    // Clears per-video event data when AnalysisView unmounts; display preferences stay.
    function resetEventData() {
      eventDataSets.value = [];
      deselectEventData();
    }

    // Backdoor for as long as there's neither a real detector nor a reason to make someone
    // fill out the upload form just to see mocked events (see ModalEventDataSelect.vue's empty
    // state, the only place this is called from) -- reuses the same demo entry on repeat clicks
    // instead of piling up a new "Demo events" row in eventDataSets every time.
    function loadDemoEventData() {
      let demo = eventDataSets.value.find((d) => d.format === "demo");
      if (!demo) {
        const id = `demo-${Date.now()}`;
        demo = { id, title: "Demo events", format: "demo", createdAt: new Date().toISOString() };
        eventDataSets.value = [...eventDataSets.value, demo];
      }
      selectEventDataSet(demo.id);
    }

    function selectEventDataSet(id) {
      selectedEventDataSetId.value = id;
      // Seed the shared time range from this data set while no position data has set one.
      const range = positionDataStore.selectedTimeRange;
      if (range.start === 0 && range.end === 0) {
        const timestamps = eventsData.value.map((e) => e.timestamp);
        const end = timestamps.length ? Math.max(...timestamps) + 5000 : DUMMY_WINDOW_MS;
        positionDataStore.selectedTimeRange = { start: 0, end };
      }
    }

    const filteredEvents = computed(() => {
      const typeSet = new Set(selectedEventTypes.value);
      const playerFilter = selectedPlayerIds.value;
      return eventsData.value.filter((e) => {
        if (!typeSet.has(e.event_type)) return false;
        if (playerFilter && !playerFilter.includes(e.player_id)) return false;
        return true;
      });
    });

    // Chronological index of the next event at/after the playback time; nextEventId is the table-order form.
    const nextEventIndex = computed(() => {
      const t = playerStore.currentTime;
      return filteredEvents.value.findIndex((e) => e.timestamp >= t);
    });

    // Pins the highlight to the clicked event during jumpToEvent's lead-in; cleared once playback reaches the next event.
    const pinnedEventId = ref(null);
    watch([() => playerStore.currentTime, filteredEvents], ([t, events]) => {
      const pinnedId = pinnedEventId.value;
      if (pinnedId == null) return;
      const idx = events.findIndex((e) => e.id === pinnedId);
      if (idx < 0) {
        // Pinned event dropped out of the filtered list (e.g. its type got deselected) --
        // nothing sensible left to keep it pinned to.
        pinnedEventId.value = null;
        return;
      }
      const eventAfterPinned = events[idx + 1];
      if (eventAfterPinned && t >= eventAfterPinned.timestamp) {
        pinnedEventId.value = null;
      }
    });

    const nextEventId = computed(() => {
      if (pinnedEventId.value != null) return pinnedEventId.value;
      const idx = nextEventIndex.value;
      return idx >= 0 ? filteredEvents.value[idx]?.id ?? null : null;
    });

    // The list actually rendered in EventsList.vue -- filteredEvents (chronological)
    // unless the user's clicked a sortable column header into a non-default order. Nulls
    // (e.g. xg on non-shot events) always sort last regardless of direction, rather than
    // clustering at whichever end the numeric comparison would otherwise put them.
    const sortedEvents = computed(() => {
      if (!sortColumn.value) return filteredEvents.value;
      const col = sortColumn.value;
      const dir = sortDir.value === "asc" ? 1 : -1;
      return [...filteredEvents.value].sort((a, b) => {
        const av = a[col];
        const bv = b[col];
        if (av == null && bv == null) return 0;
        if (av == null) return 1;
        if (bv == null) return -1;
        return (av - bv) * dir;
      });
    });

    // Cycles asc -> desc -> back to the natural chronological order on a third click of
    // the same header; clicking a different sortable header always starts it at asc.
    function setSort(column) {
      if (sortColumn.value !== column) {
        sortColumn.value = column;
        sortDir.value = "asc";
      } else if (sortDir.value === "asc") {
        sortDir.value = "desc";
      } else {
        sortColumn.value = null;
        sortDir.value = "asc";
      }
    }

    function toggleEventType(type) {
      if (selectedEventTypes.value.includes(type)) {
        if (selectedEventTypes.value.length > 1) {
          selectedEventTypes.value = selectedEventTypes.value.filter((t) => t !== type);
        }
      } else {
        selectedEventTypes.value = [...selectedEventTypes.value, type];
      }
    }

    function toggleKpiColumn(id) {
      if (visibleKpiColumns.value.includes(id)) {
        visibleKpiColumns.value = visibleKpiColumns.value.filter((c) => c !== id);
      } else {
        visibleKpiColumns.value = [...visibleKpiColumns.value, id];
      }
    }

    function jumpToEvent(event, leadMs = 3000) {
      pinnedEventId.value = event.id;
      playerStore.setTargetTime(Math.max(0, event.timestamp - leadMs));
    }

    // Releases jumpToEvent's pin on a manual seek elsewhere; call it alongside setTargetTime.
    function clearPinnedEvent() {
      pinnedEventId.value = null;
    }

    return {
      eventDataSets,
      selectedEventDataSetId,
      hasEventData,
      eventsData,
      selectedEventTypes,
      selectedPlayerIds,
      visibleKpiColumns,
      sortColumn,
      sortDir,
      filteredEvents,
      sortedEvents,
      nextEventIndex,
      nextEventId,
      uploadEventDataSet,
      isUploadingEventData,
      eventUploadProgress,
      eventUploadEtaSeconds,
      startEventUpload,
      finishEventUpload,
      onEventUploadProgress,
      deleteEventDataSet,
      selectEventDataSet,
      loadDemoEventData,
      deselectEventData,
      resetEventData,
      toggleEventType,
      toggleKpiColumn,
      setSort,
      jumpToEvent,
      clearPinnedEvent,
    };
  },
  {
    persist: {
      pick: [
        "eventDataSets",
        "selectedEventDataSetId",
        "selectedEventTypes",
        "selectedPlayerIds",
        "visibleKpiColumns",
        "sortColumn",
        "sortDir",
      ],
      storage: sessionStorage,
    },
  }
);
