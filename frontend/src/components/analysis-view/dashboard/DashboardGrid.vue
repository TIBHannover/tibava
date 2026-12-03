<template>
  <div class="dashboard-grid-viewport">
    <div class="dashboard-grid" :class="{ 'dashboard-grid--editing': dashboardStore.editMode }">
      <div
        v-for="cell in allCells"
        :key="cell.id"
        class="dashboard-grid-item"
        :style="itemStyle(cell)"
      >
        <div
          class="dashboard-grid-cell-wrapper"
          :class="{ 'dashboard-grid-cell-wrapper--drop-target': cell.id === dragOverCellId }"
          :draggable="dashboardStore.editMode"
          :ref="(el) => setAnchorWrapperRef(el, cell)"
          @dragstart="onDragStart($event, cell.id)"
          @dragend="onDragEnd"
          @dragover="onDragOverCell($event, cell.id)"
          @drop="onDrop($event)"
        >
          <DashboardCell
            :cell="cell"
            :row-idx="realRowIdx(cell.id)"
            :is-loading="isLoading"
            :constrained="isConstrainedCell(cell)"
          />
          <!-- Overlay only — the real card underneath stays mounted the whole
               time, so the drag source is never removed from the DOM (that
               cancels native HTML5 drag) and no widget state is lost. -->
          <div v-if="cell.id === draggedCellId" class="dashboard-grid-ghost-overlay" />
        </div>
      </div>

      <div
        v-for="slot in addSlots"
        :key="slot.key"
        class="dashboard-grid-item"
        :style="{ gridRow: slot.rowIdx + 1, gridColumn: `${slot.colStart} / span ${slot.width}` }"
        @dragover.prevent="onDragOverAddSlot(slot.rowIdx)"
        @drop="onDropAddSlot($event, slot.rowIdx)"
      >
        <AddWidgetCard :row-idx="slot.rowIdx" :dragging="isDragging" />
      </div>
    </div>
  </div>
</template>

<script setup>
import { ref, reactive, computed, onBeforeUnmount } from "vue";
import { useDashboardLayoutStore, previewReorderedLayout } from "@/stores/dashboard_layout";
import DashboardCell from "@/components/analysis-view/dashboard/DashboardCell.vue";
import AddWidgetCard from "@/components/analysis-view/dashboard/AddWidgetCard.vue";

const props = defineProps({
  isLoading: { type: Boolean, default: false },
});

const dashboardStore = useDashboardLayoutStore();

const allCells = computed(() => dashboardStore.layout.rows.flatMap((row) => row.cells));

function computeSlots(rows) {
  const map = new Map();
  rows.forEach((row, rowIdx) => {
    let col = 1;
    row.cells.forEach((cell) => {
      map.set(cell.id, { rowIdx, colStart: col, width: cell.width });
      col += cell.width;
    });
  });
  return map;
}

const realSlots = computed(() => computeSlots(dashboardStore.layout.rows));
function realRowIdx(cellId) {
  return realSlots.value.get(cellId)?.rowIdx ?? 0;
}

// --- Row heights defer to the video's natural size (docs/components/frontend/analysis-view.md, Dashboard grid) ---
function isVideoCell(cell) {
  return cell.kind === "video";
}

const videoCells = computed(() =>
  dashboardStore.layout.rows.flatMap((row) => row.cells.filter(isVideoCell))
);

const cellNaturalHeights = reactive({}); // cellId -> measured px height
const cellResizeObservers = new Map(); // cellId -> ResizeObserver

function setAnchorWrapperRef(el, cell) {
  const existing = cellResizeObservers.get(cell.id);
  if (existing) {
    existing.disconnect();
    cellResizeObservers.delete(cell.id);
  }
  if (!el || !isVideoCell(cell)) return;
  const ro = new ResizeObserver((entries) => {
    const h = entries[0]?.contentRect?.height;
    if (!h) return;
    // Next frame: writing here would re-trigger layout within this ResizeObserver cycle.
    requestAnimationFrame(() => {
      cellNaturalHeights[cell.id] = h;
    });
  });
  ro.observe(el);
  cellResizeObservers.set(cell.id, ro);
}

onBeforeUnmount(() => {
  cellResizeObservers.forEach((ro) => ro.disconnect());
  cellResizeObservers.clear();
});

// The single shared reference height every non-solo cell is capped to.
// null before the video's first measurement lands, or if it's been removed
// from the dashboard entirely — other cells fall back to their own natural
// size in that case, same as when they're alone in a row.
const anchorHeight = computed(() => {
  const heights = videoCells.value.map((c) => cellNaturalHeights[c.id]).filter((h) => h > 0);
  return heights.length ? Math.max(...heights) : null;
});

function sharesRow(cell) {
  return (dashboardStore.layout.rows[realRowIdx(cell.id)]?.cells.length ?? 0) > 1;
}

// Only meaningful outside edit mode — while editing, widgets render as
// WidgetPlaceholder (not their real, potentially-tall content), so there's
// nothing to cap yet.
function isConstrainedCell(cell) {
  if (dashboardStore.editMode || cell.kind !== "group") return false;
  return sharesRow(cell) && anchorHeight.value != null;
}

const draggedCellId = ref(null);
// Set synchronously (unlike draggedCellId below, which is deliberately
// deferred for the drag-image snapshot) so anything driven by "is a whole
// cell being dragged right now" — like hiding the add-slot's "+" — updates
// immediately everywhere, not just once the cursor reaches some target.
const wholeCellDragActive = ref(false);
const dragOverTargetIndex = ref(null);
// Whether the current hover target is "beside an existing cell" (true) or a
// brand-new empty row (false) — the shrinkToFit option moveCell gets on drop,
// and what the live preview below renders.
const dragOverShrink = ref(false);
// Set instead of dragOverShrink when hovering the *center* of an existing
// cell — the forceFullWidth option moveCell gets on drop, so the dragged
// cell takes over that whole row in one gesture instead of landing at half
// width and needing a separate manual expand afterwards.
const dragOverFullWidth = ref(false);
// Which existing cell (if any) the cursor is currently over — for the hover
// highlight.
const dragOverCellId = ref(null);

const previewLayout = computed(() => {
  if (!draggedCellId.value || dragOverTargetIndex.value === null) return null;
  return previewReorderedLayout(
    dashboardStore.layout,
    draggedCellId.value,
    dragOverTargetIndex.value,
    { shrinkToFit: dragOverShrink.value, forceFullWidth: dragOverFullWidth.value }
  );
});

const displayRows = computed(() => previewLayout.value?.rows ?? dashboardStore.layout.rows);
const displaySlots = computed(() => computeSlots(displayRows.value));

// Whether a whole cell or a tab is currently being dragged — used to keep
// add-slots available as drop targets regardless of availableWidgetIds, and
// to hide their "+" affordance in that case (it's a drop target then, not
// an "add a new widget" button).
const isDragging = computed(() => wholeCellDragActive.value || !!dashboardStore.draggedTab);

const addSlots = computed(() => {
  if (!dashboardStore.editMode) return [];
  // Hide the empty add-slot when nothing is left to place, unless a drag is on (it is a drop target).
  if (dashboardStore.availableWidgetIds.length === 0 && !isDragging.value) return [];
  const slots = [];
  displayRows.value.forEach((row, rowIdx) => {
    const used = row.cells.reduce((sum, cell) => sum + cell.width, 0);
    if (used < 2) {
      slots.push({ key: `add-${rowIdx}`, rowIdx, colStart: used + 1, width: 2 - used });
    }
  });
  // Every existing row is full — offer a brand-new row instead of capping
  // the dashboard at whatever rows already exist.
  if (slots.length === 0) {
    slots.push({
      key: `add-${displayRows.value.length}`,
      rowIdx: displayRows.value.length,
      colStart: 1,
      width: 2,
    });
  }
  return slots;
});

function itemStyle(cell) {
  const slot = displaySlots.value.get(cell.id);
  if (!slot) return {};
  const style = {
    gridRow: slot.rowIdx + 1,
    gridColumn: `${slot.colStart} / span ${slot.width}`,
  };

  if (!dashboardStore.editMode) {
    if (isVideoCell(cell)) {
      style.alignSelf = "start";
    } else if ((cell.kind === "topview" || cell.kind === "group") && sharesRow(cell)) {
      if (anchorHeight.value) style.maxHeight = `${anchorHeight.value}px`;
    }
  }

  return style;
}

function flatCells() {
  return dashboardStore.layout.rows.flatMap((row) => row.cells);
}

// Flat-list insertion index for an add-slot sitting at the end of `rowIdx`
// (or for a brand-new row past the current last one) — the sum of all
// cells in rows up to and including it, row-major order.
function insertIndexForRow(rowIdx) {
  const rows = dashboardStore.layout.rows;
  let idx = 0;
  for (let i = 0; i <= rowIdx && i < rows.length; i++) {
    idx += rows[i].cells.length;
  }
  return idx;
}

function onDragStart(event, cellId) {
  wholeCellDragActive.value = true;
  dragOverTargetIndex.value = null;
  event.dataTransfer.effectAllowed = "move";
  event.dataTransfer.setData("text/plain", cellId);
  // Deferred so the browser's drag snapshot shows the real card, not the ghost overlay.
  setTimeout(() => {
    draggedCellId.value = cellId;
  }, 0);
}

// Dwell time before a new hover target is applied, so boundary jitter doesn't reflow the grid (docs/components/frontend/analysis-view.md, Dashboard grid).
const HOVER_DWELL_MS = 100;
let hoverSwitchTimer = null;
let pendingHoverKey = null;
let appliedHoverKey = null;
function cancelPendingHoverSwitch() {
  if (hoverSwitchTimer !== null) {
    clearTimeout(hoverSwitchTimer);
    hoverSwitchTimer = null;
  }
  pendingHoverKey = null;
}
function resetHoverTracking() {
  cancelPendingHoverSwitch();
  appliedHoverKey = null;
}
// `apply` runs once `key` has been the resolved target continuously for
// HOVER_DWELL_MS — never sooner, and never at all if the cursor moves off
// it (or back to the already-applied key) before then.
function requestHoverSwitch(key, apply) {
  if (key === appliedHoverKey) {
    cancelPendingHoverSwitch();
    return;
  }
  if (key === pendingHoverKey) return;
  cancelPendingHoverSwitch();
  pendingHoverKey = key;
  hoverSwitchTimer = setTimeout(() => {
    hoverSwitchTimer = null;
    pendingHoverKey = null;
    appliedHoverKey = key;
    apply();
  }, HOVER_DWELL_MS);
}

function onDragEnd() {
  draggedCellId.value = null;
  wholeCellDragActive.value = false;
  dragOverTargetIndex.value = null;
  dragOverShrink.value = false;
  dragOverFullWidth.value = false;
  dragOverCellId.value = null;
  resetHoverTracking();
}

// Hover zones of a cell: left / right edge insert beside it, the middle takes over its whole row.
const EDGE_ZONE = 0.3;

function onDragOverCell(event, cellId) {
  // Reacts to a whole-cell drag *or* a tab being dragged over another card
  // (to insert it as a new cell there, pushing others aside) — a tab
  // dropped precisely on a group cell's own pill list is handled separately
  // by that cell's onTabRowDrop (and stops propagation before it gets here).
  if (!draggedCellId.value && !dashboardStore.draggedTab) return;
  // Always keep the zone valid (preventDefault) so the browser still fires
  // `drop` here.
  event.preventDefault();
  if (draggedCellId.value === cellId) return;

  const rect = event.currentTarget.getBoundingClientRect();
  const relX = rect.width > 0 ? (event.clientX - rect.left) / rect.width : 0.5;
  const idx = flatCells().findIndex((c) => c.id === cellId);

  let zone, targetIdx;
  if (relX < EDGE_ZONE) {
    zone = "left";
    targetIdx = idx;
  } else if (relX > 1 - EDGE_ZONE) {
    zone = "right";
    targetIdx = idx + 1;
  } else {
    zone = "full";
    const slot = realSlots.value.get(cellId);
    targetIdx = insertIndexForRow((slot?.rowIdx ?? 1) - 1);
  }

  requestHoverSwitch(`cell:${zone}:${cellId}`, () => {
    dragOverTargetIndex.value = targetIdx;
    dragOverCellId.value = cellId;
    dragOverShrink.value = zone !== "full";
    dragOverFullWidth.value = zone === "full";
  });
}

function onDrop(event) {
  event.preventDefault();
  if (dashboardStore.draggedTab) {
    const { cellId: sourceCellId, widgetId } = dashboardStore.draggedTab;
    if (dragOverTargetIndex.value !== null) {
      dashboardStore.moveWidgetToNewCell(sourceCellId, widgetId, dragOverTargetIndex.value);
    }
    dashboardStore.endTabDrag();
    dragOverTargetIndex.value = null;
    dragOverCellId.value = null;
    resetHoverTracking();
    return;
  }
  const draggedId = draggedCellId.value || event.dataTransfer.getData("text/plain");
  if (draggedId && dragOverTargetIndex.value !== null) {
    // Dropped directly onto an existing cell — either beside it (shrinking
    // a full-width cell so it actually lands there) or, if the center zone
    // was hovered, forcing the dragged cell to full width instead.
    dashboardStore.moveCell(draggedId, dragOverTargetIndex.value, {
      shrinkToFit: dragOverShrink.value,
      forceFullWidth: dragOverFullWidth.value,
    });
  }
  draggedCellId.value = null;
  wholeCellDragActive.value = false;
  dragOverTargetIndex.value = null;
  dragOverShrink.value = false;
  dragOverFullWidth.value = false;
  dragOverCellId.value = null;
  resetHoverTracking();
}

function onDragOverAddSlot(rowIdx) {
  if (!draggedCellId.value) return;
  requestHoverSwitch(`row:${rowIdx}`, () => {
    dragOverTargetIndex.value = insertIndexForRow(rowIdx);
    // An add-slot is never an existing cell.
    dragOverCellId.value = null;
    // Only an existing (partially filled) row has a cell to sit beside —
    // the brand-new-row slot is empty, so nothing to shrink for.
    dragOverShrink.value = rowIdx < dashboardStore.layout.rows.length;
    dragOverFullWidth.value = false;
  });
}

function onDropAddSlot(event, rowIdx) {
  event.preventDefault();
  if (dashboardStore.draggedTab) {
    const { cellId: sourceCellId, widgetId } = dashboardStore.draggedTab;
    dashboardStore.removeWidget(sourceCellId, widgetId);
    dashboardStore.addGroupWidget(rowIdx, widgetId);
    dashboardStore.endTabDrag();
    resetHoverTracking();
    return;
  }
  const draggedId = draggedCellId.value || event.dataTransfer.getData("text/plain");
  if (draggedId) {
    // Only shrink-to-fit when the slot belongs to an existing (partially
    // filled) row — the brand-new-row slot has nothing to sit beside.
    const isNewRow = rowIdx >= dashboardStore.layout.rows.length;
    dashboardStore.moveCell(draggedId, insertIndexForRow(rowIdx), { shrinkToFit: !isNewRow });
  }
  draggedCellId.value = null;
  wholeCellDragActive.value = false;
  dragOverTargetIndex.value = null;
  dragOverShrink.value = false;
  dragOverFullWidth.value = false;
  dragOverCellId.value = null;
  resetHoverTracking();
}
</script>

<style scoped>
.dashboard-grid-viewport {
  width: 100%;
}

.dashboard-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  /* `auto`, not `1fr` — without a definite height on this grid container
     (it just grows to fit its content), CSS Grid ties all `1fr` auto-rows
     together via a shared flex-fraction: the tallest row's content ends up
     stretching *every* row to match, even ones with nothing to do with it
     (e.g. the video/topview row getting pulled taller by an unrelated,
     much-taller widget row below). `auto` sizes each row purely to its own
     content again, with the 340px floor as the only constraint shared
     across rows. */
  grid-auto-rows: minmax(340px, auto);
  gap: 16px;
}

/* A fixed (not scaled-to-fit-the-viewport) shrink while arranging — with any
   number of rows now possible, keeping cards full-size would mean at most
   ~2 rows fit on screen at once. Narrowing the grid's own width and
   shrinking the row height keeps each card's proportions closer to a
   landscape rectangle, like outside edit mode, instead of just flattening
   it (full width, shorter height). */
.dashboard-grid--editing {
  width: 65%;
  margin: 0 auto;
  grid-auto-rows: minmax(250px, 1fr);
  gap: 10px;
}

.dashboard-grid-item {
  min-width: 0;
  min-height: 0;
  display: flex;
  flex-direction: column;
  transition: grid-row 0.15s ease, grid-column 0.15s ease;
}

.dashboard-grid-cell-wrapper {
  position: relative;
  flex: 1 1 auto;
  display: flex;
  flex-direction: column;
  min-height: 0;
}

.dashboard-grid-cell-wrapper--drop-target {
  outline: 3px solid rgb(var(--v-theme-primary));
  outline-offset: -3px;
  border-radius: 8px;
}

.dashboard-grid-ghost-overlay {
  position: absolute;
  inset: 0;
  z-index: 10;
  pointer-events: none;
  border: 3px dashed rgb(var(--v-theme-primary));
  border-radius: 8px;
  /* Fully opaque — this covers the real (still-mounted) card underneath so
     the slot reads as genuinely empty while it's picked up or hovered as
     a drop target, instead of a tinted preview of its content. */
  background: rgb(var(--v-theme-surface));
}
</style>
