# Analysis view (`frontend/src/components/analysis-view/`)

The dashboard of cards on a video's analysis page: video player, top view, tab windows (KPI, heatmap, events). Code: `frontend/src/components/analysis-view/`, `composables/usePictureInPicture.js`, `stores/dashboard_layout.js`.

## Dashboard grid

`dashboard/DashboardGrid.vue`, row-height coupling: everything defers to the video's size.

The video is the one anchor: it always renders at exactly the size it would have on its own (`VideoPlayer`'s viewport-driven max-height), never stretched by a neighbouring top view or widget, in whichever row it ends up. That size is also the one reference `TopView` and every tab-window widget defer to: a cell gets its own natural / max size only when it is alone in its row (plain CSS Grid auto-row sizing); as soon as it shares a row with anything else (the video, or another widget, e.g. KPI next to the heatmap) it is capped to the video's height and scrolls its content internally. `TopView` already ties its content height to the video when position data is loaded (`topViewStore`), so this cap mainly matters for its "no data selected" placeholder and for widget / widget pairings.

- The video gets `align-self: start`, so the grid's row stretch never applies to it, however tall its row is; that keeps its rendered height natural. A `ResizeObserver` feeds that height back in as the cap of every other non-solo cell.
- `TopView` must **not** get the same `align-self` override: it has to stay stretchable so it fills up to the video's height when they share a row (that is what makes its "no data" placeholder match the video's size), instead of sitting at its own, much shorter, natural height.
- The cap is written one frame after the observer callback: writing reactive state in the callback can trigger a re-layout within the same `ResizeObserver` cycle (the widget's max-height reacting, in turn nudging the grid), which produces the benign but noisy "loop completed with undelivered notifications".

### Dragging cells

- No custom drag image: cards render at natural size in edit mode (no CSS-transform scaling), so the browser's default snapshot of the dragged wrapper matches the on-screen size. The snapshot is taken synchronously right after `dragstart`, before any queued macrotask, so the state change that shows the ghost overlay is deferred; the snapshot then holds the real card content.
- **Dwell time**: switching the *applied* hover target (and so the reflow) waits for a dwell time, restarted every time a `dragover` resolves to a *different* target, and dropped if the cursor returns to the applied target first. Two `dragover` events a few ms apart for a cursor right on the boundary between two hit zones (sub-pixel jitter, or the browser's periodic `dragover` ticks) used to flip the target back and forth on every tick, reflowing the grid each time (flicker), and a drop could land on whichever target happened to be applied at that instant.
- **Hover zones**: an existing cell is split into three horizontal zones. Its left and right edges target "insert beside it, on that side"; the middle targets "take over this cell's whole row", so a group cell can be dropped at full width in one gesture instead of landing at half width and needing a manual expand.
- The empty add-slot is hidden when nothing is left to place, except while a cell or a tab is being dragged: then it must stay as a drop target (a dragged-out tab isn't removed until it is dropped).
- `stores/dashboard_layout.js`: `moveCell(cellId, targetIndex)` interprets `targetIndex` against the flat, row-major order *before* removal, then repacks rows and widths. `shrinkToFit` narrows a full-width group cell to width 1 first (a drop beside an existing cell, so it lands there instead of claiming a row); `forceFullWidth` widens it to width 2 (a drop on the middle of a cell). The video can be moved like any tile but not removed. A pure variant computes the same result without mutating `layout`, for the live drag preview.

`dashboard/DashboardCell.vue`: Vuetify's `v-card` sets `overflow: hidden` (for its rounded corners / elevation), which also clips the tab switcher's overlay, most of which sits above the card's top edge. The clipping is lifted only for cells that render the switcher.

## Picture-in-picture

`composables/usePictureInPicture.js`: a floating, draggable and resizable panel for a card's main visual (video, top-view pitch, …). It owns only the panel's own state (position / size, open / closed, drag and resize handling). The component using it is responsible for:

- teleporting its DOM into the panel via `<Teleport to="body" :disabled="!isPip">`, styled with `panelStyle`;
- calling `open(rootEl, contentEl)` right before switching to PiP, and binding `lastCardContentHeight` as a fixed height on whatever placeholder replaces its content in the card, so the card doesn't grow or shrink when the content leaves. `rootEl` is the teleported node (measured for the placeholder's height); `contentEl` is the element whose aspect ratio drives the panel's *initial* size (defaults to `rootEl`; pass something more precise, e.g. a `<video>` rather than its wrapper, when the two differ);
- re-measuring its content through `measure(el)` (on `loadedmetadata`, resize, `fullscreenchange`, …) and writing the result to its own shared store *only* when not in PiP. `measure()` keeps the PiP-local `contentSize` (read while floating) up to date on its own, so resizing the panel never leaks into layout state other cards read;
- marking every clickable element (list items, canvas, controls, …) with a `pip-no-drag` class, so a press there clicks instead of also dragging the panel;
- passing an `onResize` callback that re-measures its content; it is called after a resize drag and when PiP is entered or exited.

In the cards: `VideoPlayer`'s `videoSize` (what all overlays, i.e. bbox ellipses and calibration markers, read for pixel positioning) and `TopView`'s `topViewSize` (what the canvas drawing reads) mirror the shared `videoStore.videoSize` / `topViewStore.topViewSize` while docked, and fall back to the panel-local `pip.contentSize` while floating. `updateVideoSize` / `updateTopViewSize` write to the store only while docked.

`TopView`'s canvas isn't uniformly clickable: `onCanvasMouseMove` hit-tests the markers and shows a hand cursor only over one (`canvasHoverHit`). So instead of a blanket `.pip-no-drag` on the canvas (which would block dragging over empty pitch too), panel dragging defers to the same per-pixel hit-test.

## Cards

- `TopView.vue` renders its own header stack above the pitch (it used to be injected by `DashboardCell`), like the tab-window widgets, so lining its pitch up with theirs is a matter of matching this component's spacing.
- `TopView.vue`, `TabWindowHeatmap.vue`: the pitch `<img>` exists only once position data has loaded (behind a `v-else`). On a reload that can happen well after `onMounted`, so attaching the `ResizeObserver` there could silently do nothing. Watching the template ref instead reacts whenever the element appears or disappears.
- `TabWindowKPI.vue`: `fullscreenchange` is document-wide and also fires when another card exits fullscreen; then `fullscreenElement` is null, and so is the ref of whichever KPI root isn't mounted (the view modes are exclusive). The handler therefore checks for a non-null `fullscreenElement` first, or `null === null` would mark the KPI card fullscreen.
- `kpi/KpiChart.vue`: Plotly's `newPlot` / `react` / `relayout` / `Plots.resize` return promises that reject asynchronously on drawing errors; a `try/catch` around an un-awaited call never sees them. Every call is awaited (or has `.catch`). `.react` can reject and leave the graph div broken on some trace-shape changes (e.g. switching between position-data sources with very different trace counts, manual upload ↔ object tracker); every later call on that div then throws "emit is not a function". The chart recovers by tearing the plot down and rebuilding it.
- `kpi/ZoneSelectorPicker.vue` measures with `clientWidth` / `clientHeight`, not `getBoundingClientRect()`: the picker lives in a `v-menu` whose open transition applies `transform: scale(...)`. The `<img>` `load` event can fire mid-transition, and the scaled size would be baked into `am` / `pitchSize` for good, since the `ResizeObserver` ignores ancestor transforms and never fires again. That caused a blurry, oversized selection outline and collapsed band buttons.
- `events/EventsList.vue`: Marker (a 3 px bar), Time (fixed timecode format) and Event (a fixed set of translated labels) have bounded content and fixed widths. Every other column (team / player names, KPI values with varying formatting) is measured from its content; each width starts at, and never shrinks below, the column's old fixed width. The measurement clones an already-rendered element matching the column's selector, so the probe carries its exact classes and scoped-style attribute, forces it into a shrink-to-fit box, and takes the widest rendered width across the values and the header label.

## Entity overlays

`cards/VideoPlayer.vue`.

- The toggle bar for visible entity kinds and the per-entity toggles use the roster shared with `TopView` (`topViewStore.precomputed*List`), but the selection (`includedEntities`) and the kind filter (`bboxesStore.visibleEntityKinds`) are this card's own. Likewise the player-id label has its own flag (`bboxesStore.showPlayerId`, on by default), independent of `topViewStore.showPlayerId`: the two cards render separate overlays.
- Inclusion keys are namespaced by *kind* (ball / ref / player), not by `team_id`. Team ids 1 (rest) and 3+ (teams) share the same person id space on the backend (`_compute_meta_data` in `bounding_boxes.py`), so a player's key must survive a team change. Otherwise a per-frame team edit (the "Bbox" tab of `ModalBboxUpdate.vue`, which touches one frame) gives that frame's box a `team_id` that the aggregate-built `includedEntities` never learned (`precomputedPlayerList` has one team per player for the whole video), and the box silently disappears from `visibleBboxPositions`.

### Player ellipse

An ellipse arc under the player with a SoccerNet-style opening (-45°..235°, the gap at the top so the line doesn't cut through the player). The geometry depends only on the box's own width and height, with no position-dependent correction term (which made the old formula drift for boxes high up in the frame):

- `rx` = full box width (the ellipse is twice as wide as the box), so limbs poking past a tight box still end up inside;
- `sideHeight` fixes where the ellipse's widest points sit, relative to the box height;
- `bellyDrop` makes it rounder: the belly radius `ry` is larger than `sideHeight`, so the bottom bulges below the box's bottom edge, while `cy` (derived from `sideHeight`, not `ry`) keeps the sides fixed.

The player-id label is anchored to the ellipse's lowest rendered point (box bottom + `bellyDrop`), not the box bottom. A fixed offset from the box edge would overlap the ellipse on tall boxes and leave a large gap on tiny ones; this way `labelGap` is a constant pixel distance below the ellipse.

## Analysis page

`views/AnalysisView.vue`: after a reload the previously selected position / KPI data is re-fetched (its id is persisted in sessionStorage, `position_data.js`). This is not awaited: it re-runs the same chunked backend load as a manual selection, which can take a while on a big dataset, and the KPI / heatmap tabs show their own spinner (`posdataWorkerStore.isLoading`) meanwhile.

`views/VideoView.vue`:

- Only videos seen going through `PROCESSING` in this session keep the "still processing" look until their automatic thumbnail arrives, so a card doesn't flash an empty placeholder after upload. Videos that loaded already `DONE` show normally: "thumbnail about to arrive" can't be told apart from "predates thumbnails and never gets one", so forcing the look on them would get stuck.
- The per-card position-data / metrics status follows `ModalStatus`'s derivation, keyed by any video id. Manually uploaded tracking data is checked via `video.has_tracking_data` (a server-side aggregate, `Video.to_dict()`), since `position_data.js` only fetches for the open video.
