<template>
  <v-dialog v-model="dialog" width="80%" style="height: 85vh">
    <v-card>
      <v-toolbar color="primary">
        <v-toolbar-title class="text-h6">
          {{ $t("modal.plugin.title") }}
        </v-toolbar-title>

        <template #append>
          <v-btn icon="mdi-close" @click="dialog = false" variant="plain" color="grey" />
        </template>
      </v-toolbar>

      <v-card-text style="overflow: hidden">
        <v-row>
          <v-col cols="3" class="ml-n3" data-tour="plugin-panel">
            <v-text-field
              v-model="searchPlugin"
              :label="$t('modal.plugin.search')"
              class="searchField"
              variant="solo-filled"
              hide-details
              clearable
              clear-icon="mdi-close-circle-outline"
            />

            <v-treeview
              v-model="activeNode"
              class="mt-2 pr-4"
              fluid
              open-on-click
              :items="pluginsSorted"
              :search="searchPlugin"
              v-model:opened="opened"
              item-value="id"
              item-title="name"
              style="cursor: pointer; overflow-y: auto; height: 55vh"
            >
              <template #prepend="{ item }">
                <v-icon v-if="!item.children || item.children.length === 0">
                  {{ item.icon }}
                </v-icon>
              </template>
              <template #item="{ item, props: itemProps }">
                <v-list-item
                  v-bind="itemProps"
                  :data-tour="
                    item.id === 703
                      ? 'plugin-kpi-computation'
                      : item.id === 702
                      ? 'plugin-calibration-dlt'
                      : undefined
                  "
                />
              </template>
            </v-treeview>
          </v-col>

          <v-divider vertical />

          <v-col cols="9" data-tour="plugin-details">
            <div
              v-if="!selected"
              class="text-h4 text-grey font-weight-light"
              style="display: flex; justify-content: center; align-items: center; height: 60vh"
            >
              {{ $t("modal.plugin.search") }}
            </div>

            <v-card v-else :key="selected.id" class="mx-auto" style="height: 60vh" flat>
              <v-card-title class="mb-0">{{ selected.name }}</v-card-title>

              <v-card-text style="flex-grow: 1; overflow-y: auto; max-height: 50vh">
                <div style="padding-bottom: 2em" v-html="selected.description" />

                <Parameters
                  :parameters="selected.parameters"
                  :videoIds="videoIds"
                  @create-calibration="onCreateCalibration"
                  @select-calibration="onSelectCalibration"
                />

                <v-expansion-panels
                  v-if="selected.optional_parameters && selected.optional_parameters.length > 0"
                  class="mt-4"
                  data-tour="kpi-advanced-options"
                >
                  <v-expansion-panel>
                    <v-expansion-panel-title expand-icon="mdi-menu-down">
                      {{ $t("modal.plugin.advanced_options") }}
                    </v-expansion-panel-title>

                    <v-expansion-panel-text>
                      <Parameters :parameters="selected.optional_parameters" :videoIds="videoIds" />
                    </v-expansion-panel-text>
                  </v-expansion-panel>
                </v-expansion-panels>
              </v-card-text>
            </v-card>

            <v-row>
              <v-spacer />
              <v-btn
                v-if="selected"
                @click="
                  runPlugin(selected.plugin, selected.parameters, selected.optional_parameters)
                "
                data-tour="kpi-run-plugin"
              >
                {{ $t("button.run_plugin") }}
              </v-btn>
            </v-row>
          </v-col>
        </v-row>
      </v-card-text>
    </v-card>
  </v-dialog>

  <ModalCalibrationAssetCreate v-if="showCalibrationCreate" v-model="showCalibrationCreate" />
</template>

<script setup>
import { ref, computed, watch, onMounted, onBeforeUnmount } from "vue";
import { useI18n } from "vue-i18n";
import { usePluginRunStore } from "@/stores/plugin_run";
import { usePlayerStore } from "@/stores/player";
import { useTutorialStore } from "@/stores/tutorial";
import { useCalibrationAssetStore } from "@/stores/calibration_asset";
import { usePositionDataStore } from "@/stores/position_data";
import {
  DEFAULT_PLAYER_DETECTOR,
  OBJECT_TRACKER_TRACKER_ITEMS,
  PLAYER_OBJECT_TRACKER_DETECTOR_ITEMS,
  deepEiouTrackerFields,
  defaultObjectTrackerFps,
  reidPresetField,
  setGroupedValue,
  objectTrackerClasses,
  watchObjectTrackerSelection,
  ballDetectorField,
} from "@/composables/usePluginParams";
import Parameters from "./Parameters.vue";
import ModalCalibrationAssetCreate from "@/components/calibration-asset/ModalCalibrationAssetCreate.vue";

const pluginRunStore = usePluginRunStore();
const playerStore = usePlayerStore();
const positionDataStore = usePositionDataStore();
const tutorialStore = useTutorialStore();
const calibrationAssetStore = useCalibrationAssetStore();

const props = defineProps({
  modelValue: {
    type: Boolean,
    default: false,
  },
  videoIds: Array,
});

const emit = defineEmits();

const { t } = useI18n();
const dialog = ref(props.modelValue);
const searchPlugin = ref(null);
const activeNode = ref([]);
const showCalibrationCreate = ref(false);

const onCreateCalibration = () => {
  showCalibrationCreate.value = true;
};

const onSelectCalibration = () => {
  dialog.value = false;
  calibrationAssetStore.calibrationMode = true;
};

watch(showCalibrationCreate, (newVal, oldVal) => {
  if (oldVal && !newVal && calibrationAssetStore.calibrationAssetObjects.length > 0) {
    dialog.value = false;
    calibrationAssetStore.calibrationMode = true;
  }
});

const plugins = ref([
  {
    id: 5,
    name: t("modal.plugin.groups.shot"),
    children: [
      {
        name: t("modal.plugin.thumbnail.plugin_name"),
        description: t("modal.plugin.thumbnail.plugin_description"),
        icon: "mdi-image-multiple",
        plugin: "thumbnail",
        id: 502,
        parameters: [],
        optional_parameters: [],
      },
    ],
  },
  {
    id: 6,
    name: t("modal.plugin.groups.aggregation"),
    children: [
      {
        name: t("modal.plugin.aggregation.plugin_name"),
        description: t("modal.plugin.aggregation.plugin_description"),
        icon: "mdi-sigma",
        plugin: "aggregate_scalar",
        id: 601,
        parameters: [
          {
            field: "text_field",
            name: "timeline",
            value: t("modal.plugin.aggregation.timeline_name"),
            text: t("modal.plugin.timeline_name"),
          },
          {
            field: "select_scalar_timelines",
            name: "timeline_ids",
            text: t("modal.plugin.scalar_timeline_name"),
            hint: t("modal.plugin.scalar_timeline_hint"),
          },
          {
            field: "buttongroup",
            text: t("modal.plugin.aggregation.method"),
            name: "aggregation",
            value: 0,
            buttons: [
              t("modal.plugin.aggregation.logical_or"),
              t("modal.plugin.aggregation.logical_and"),
              t("modal.plugin.aggregation.mean"),
              t("modal.plugin.aggregation.prod"),
            ],
          },
        ],
        optional_parameters: [],
      },
      {
        name: t("modal.plugin.invert.plugin_name"),
        description: t("modal.plugin.invert.plugin_description"),
        icon: "mdi-numeric-negative-1",
        plugin: "invert_scalar",
        id: 602,
        parameters: [
          {
            field: "text_field",
            name: "timeline",
            value: t("modal.plugin.invert.timeline_name"),
            text: t("modal.plugin.timeline_name"),
          },
          {
            field: "select_scalar_timeline",
            name: "scalar_timeline_id",
            text: t("modal.plugin.scalar_timeline_name"),
            hint: t("modal.plugin.scalar_timeline_hint"),
          },
        ],
        optional_parameters: [],
      },
    ],
  },
  {
    id: 7,
    name: t("modal.plugin.groups.tracking"),
    children: [
      {
        name: t("modal.plugin.object_tracker.plugin_name"),
        description: t("modal.plugin.object_tracker.plugin_description"),
        icon: "mdi-radar",
        plugin: "object_tracker",
        id: 704,
        parameters: [
          {
            field: "select_options",
            name: "tracking_target",
            value: "player",
            items: [
              {
                title: t("modal.plugin.object_tracker.tracking_target_player"),
                value: "player",
              },
              { title: t("modal.plugin.object_tracker.tracking_target_ball"), value: "ball" },
            ],
            text: t("modal.plugin.object_tracker.tracking_target"),
          },
          {
            field: "select_options",
            name: "detector",
            value: DEFAULT_PLAYER_DETECTOR,
            items: PLAYER_OBJECT_TRACKER_DETECTOR_ITEMS,
            text: t("modal.plugin.object_tracker.detector"),
          },
          {
            field: "select_options",
            name: "tracker",
            value: "deep_eiou",
            items: OBJECT_TRACKER_TRACKER_ITEMS,
            text: t("modal.plugin.object_tracker.tracker"),
          },
          ballDetectorField(t),
          {
            field: "slider",
            min: 1,
            max: 30,
            value: defaultObjectTrackerFps(playerStore.videoFPS),
            step: 1,
            name: "fps",
            text: t("modal.plugin.fps"),
          },
        ],
        optional_parameters: [
          {
            field: "slider",
            min: 0,
            max: 1,
            value: 0.2,
            step: 0.05,
            name: "confidence_threshold",
            text: t("modal.plugin.object_tracker.confidence_threshold"),
            group: "detector_params",
          },
          {
            field: "slider",
            min: 1,
            max: 16,
            value: 1,
            step: 1,
            name: "batch_size",
            text: t("modal.plugin.object_tracker.batch_size"),
            group: "detector_params",
          },
          {
            field: "slider",
            min: 0,
            max: 1,
            value: 0.65,
            step: 0.05,
            name: "nms_thresh",
            text: t("modal.plugin.object_tracker.nms_thresh"),
            group: "detector_params",
          },
          {
            field: "slider",
            min: 0,
            max: 1,
            value: 0.3,
            step: 0.05,
            name: "iou",
            text: t("modal.plugin.object_tracker.iou"),
            group: "detector_params",
            hidden: true,
          },
          {
            field: "checkbox",
            value: false,
            name: "agnostic_nms",
            text: t("modal.plugin.object_tracker.agnostic_nms"),
            group: "detector_params",
            hidden: true,
          },
          {
            field: "checkbox",
            value: true,
            name: "fp16",
            text: t("modal.plugin.object_tracker.fp16"),
            group: "detector_params",
          },
          {
            field: "checkbox",
            value: true,
            name: "half",
            text: t("modal.plugin.object_tracker.half"),
            group: "detector_params",
            hidden: true,
          },
          {
            field: "checkbox",
            value: true,
            name: "decode",
            text: t("modal.plugin.object_tracker.decode"),
            group: "detector_params",
          },
          {
            field: "slider",
            min: 1,
            max: 10,
            value: 1,
            step: 1,
            name: "num_classes",
            text: t("modal.plugin.object_tracker.num_classes"),
            group: "detector_params",
          },
          {
            field: "slider",
            min: 1,
            max: 300,
            value: 100,
            step: 1,
            name: "max_det",
            text: t("modal.plugin.object_tracker.max_det"),
            group: "detector_params",
            hidden: true,
          },
          {
            field: "slider",
            min: 320,
            max: 1920,
            value: 1280, // set per RF-DETR preset (usePluginParams DETECTOR_PARAM_DEFAULTS)
            step: 32,
            name: "resolution",
            text: t("modal.plugin.object_tracker.resolution"),
            group: "detector_params",
            hidden: true,
          },
          {
            field: "checkbox",
            value: false,
            name: "verbose",
            text: t("modal.plugin.object_tracker.verbose"),
            group: "detector_params",
            hidden: true,
          },
          {
            field: "slider",
            min: 0,
            max: 1,
            value: 0.4,
            step: 0.05,
            name: "track_thresh",
            text: t("modal.plugin.object_tracker.track_thresh"),
            group: "tracker_params",
          },
          {
            field: "slider",
            min: 1,
            max: 600,
            value: 300,
            step: 10,
            name: "track_buffer",
            text: t("modal.plugin.object_tracker.track_buffer"),
            group: "tracker_params",
          },
          {
            field: "slider",
            min: 0,
            max: 1,
            value: 0.8,
            step: 0.05,
            name: "match_thresh",
            text: t("modal.plugin.object_tracker.match_thresh"),
            group: "tracker_params",
          },
          {
            field: "checkbox",
            value: false,
            name: "mot20",
            text: t("modal.plugin.object_tracker.mot20"),
            group: "tracker_params",
          },
          {
            field: "slider",
            min: 0,
            max: 10,
            value: 5.0,
            step: 0.1,
            name: "aspect_ratio_thresh",
            text: t("modal.plugin.object_tracker.aspect_ratio_thresh"),
            group: "tracker_params",
          },
          {
            field: "slider",
            min: 0,
            max: 500,
            value: 0,
            step: 10,
            name: "min_box_area",
            text: t("modal.plugin.object_tracker.min_box_area"),
            group: "tracker_params",
          },
          ...deepEiouTrackerFields(t),
        ],
      },
      {
        name: t("modal.plugin.team_clustering.plugin_name"),
        description: t("modal.plugin.team_clustering.plugin_description"),
        icon: "mdi-account-group",
        plugin: "team_clustering",
        id: 705,
        parameters: [
          {
            field: "select_object_tracker_run",
            name: "object_tracker_id",
            value: "",
            text: t("modal.plugin.team_clustering.object_tracker_id"),
            hint: t("modal.plugin.team_clustering.object_tracker_id_hint"),
            no_data_text: "modal.plugin.team_clustering.object_tracker_run_none",
          },
          {
            field: "select_options",
            name: "clustering_algo",
            value: "KMEANS",
            items: [
              { title: "K-Means", value: "KMEANS" },
              { title: "HDBSCAN", value: "HDBSCAN" },
            ],
            text: t("modal.plugin.team_clustering.clustering_algo"),
          },
          {
            field: "slider",
            min: 2,
            max: 16,
            value: 2,
            step: 1,
            name: "K",
            text: t("modal.plugin.team_clustering.K"),
          },
        ],
        optional_parameters: [
          reidPresetField(t, "modal.plugin.team_clustering.reid_preset"),
          {
            field: "slider",
            min: 1,
            max: 50,
            value: 2,
            step: 1,
            name: "min_samples_per_track",
            text: t("modal.plugin.team_clustering.min_samples_per_track"),
          },
          {
            field: "slider",
            min: 5,
            max: 100,
            value: 15,
            step: 1,
            name: "max_samples_per_track",
            text: t("modal.plugin.team_clustering.max_samples_per_track"),
          },
          {
            field: "slider",
            min: 1,
            max: 100,
            value: 3,
            step: 1,
            name: "min_cluster_size",
            text: t("modal.plugin.team_clustering.min_cluster_size"),
          },
          {
            field: "slider",
            min: 12,
            max: 500,
            value: 12,
            step: 4,
            name: "min_pixels",
            text: t("modal.plugin.team_clustering.min_pixels"),
          },
          {
            field: "checkbox",
            value: false,
            name: "use_illumination_norm",
            text: t("modal.plugin.team_clustering.use_illumination_norm"),
          },
          {
            field: "checkbox",
            value: false,
            name: "use_central_band",
            text: t("modal.plugin.team_clustering.use_central_band"),
          },
          {
            field: "checkbox",
            value: false,
            name: "use_torso_crop",
            text: t("modal.plugin.team_clustering.use_torso_crop"),
          },
          {
            field: "checkbox",
            value: false,
            name: "use_green_mask",
            text: t("modal.plugin.team_clustering.use_green_mask"),
          },
          {
            field: "checkbox",
            value: false,
            name: "use_gray_mask",
            text: t("modal.plugin.team_clustering.use_gray_mask"),
          },
          {
            field: "checkbox",
            value: true,
            name: "two_channel",
            text: t("modal.plugin.team_clustering.two_channel"),
          },
          {
            field: "checkbox",
            value: false,
            name: "use_pca",
            text: t("modal.plugin.team_clustering.use_pca"),
          },
          {
            field: "slider",
            min: 2,
            max: 128,
            value: 16,
            step: 1,
            name: "pca_components",
            text: t("modal.plugin.team_clustering.pca_components"),
            hidden: true,
          },
          {
            field: "select_options",
            name: "metric",
            value: "euclidean",
            items: [
              { title: "Euclidean", value: "euclidean" },
              { title: "Cosine", value: "cosine" },
            ],
            text: t("modal.plugin.team_clustering.metric"),
            hidden: true,
          },
          {
            field: "slider",
            min: 0.01,
            max: 0.99,
            value: 0.5,
            step: 0.01,
            name: "cluster_selection_epsilon",
            text: t("modal.plugin.team_clustering.cluster_selection_epsilon"),
            hidden: true,
          },
          {
            field: "slider",
            min: 1,
            max: 100,
            value: 10,
            step: 1,
            name: "n_init",
            text: t("modal.plugin.team_clustering.n_init"),
            hidden: false,
          },
          {
            field: "slider",
            min: 0,
            max: 9999,
            value: 42,
            step: 1,
            name: "random_state",
            text: t("modal.plugin.team_clustering.random_state"),
            hidden: false,
          },
          {
            field: "slider",
            min: 4,
            max: 64,
            value: 16,
            step: 1,
            name: "hist_h_bins",
            text: t("modal.plugin.team_clustering.hist_h_bins"),
            hidden: true,
          },
          {
            field: "slider",
            min: 1,
            max: 32,
            value: 4,
            step: 1,
            name: "hist_s_bins",
            text: t("modal.plugin.team_clustering.hist_s_bins"),
            hidden: true,
          },
          {
            field: "slider",
            min: 1,
            max: 32,
            value: 4,
            step: 1,
            name: "hist_v_bins",
            text: t("modal.plugin.team_clustering.hist_v_bins"),
            hidden: true,
          },
          {
            field: "slider",
            min: 6,
            max: 200,
            value: 12,
            step: 1,
            name: "min_crop_w",
            text: t("modal.plugin.team_clustering.min_crop_w"),
            hidden: true,
          },
          {
            field: "slider",
            min: 12,
            max: 400,
            value: 24,
            step: 1,
            name: "min_crop_h",
            text: t("modal.plugin.team_clustering.min_crop_h"),
            hidden: true,
          },
          {
            field: "slider",
            min: 5,
            max: 512,
            value: 128,
            step: 1,
            name: "crop_size_x",
            text: t("modal.plugin.team_clustering.crop_size_x"),
            hidden: true,
          },
          {
            field: "slider",
            min: 5,
            max: 512,
            value: 256,
            step: 1,
            name: "crop_size_y",
            text: t("modal.plugin.team_clustering.crop_size_y"),
            hidden: true,
          },
          {
            field: "slider",
            min: 0,
            max: 0.8,
            value: 0,
            step: 0.05,
            name: "crop_x1_offset",
            text: t("modal.plugin.team_clustering.crop_x1_offset"),
            hidden: true,
          },
          {
            field: "slider",
            min: 0,
            max: 0.8,
            value: 0,
            step: 0.05,
            name: "crop_y1_offset",
            text: t("modal.plugin.team_clustering.crop_y1_offset"),
            hidden: true,
          },
          {
            field: "slider",
            min: 0,
            max: 0.8,
            value: 0,
            step: 0.05,
            name: "crop_x2_offset",
            text: t("modal.plugin.team_clustering.crop_x2_offset"),
            hidden: true,
          },
          {
            field: "slider",
            min: 0,
            max: 0.8,
            value: 0,
            step: 0.05,
            name: "crop_y2_offset",
            text: t("modal.plugin.team_clustering.crop_y2_offset"),
            hidden: true,
          },
        ],
      },
      {
        name: t("modal.plugin.osnet_reid.plugin_name"),
        description: t("modal.plugin.osnet_reid.plugin_description"),
        icon: "mdi-account-search",
        plugin: "osnet_reid",
        id: 706,
        parameters: [
          {
            field: "select_object_tracker_run",
            name: "object_tracker_id",
            value: "",
            text: t("modal.plugin.osnet_reid.object_tracker_id"),
            hint: t("modal.plugin.osnet_reid.object_tracker_id_hint"),
            no_data_text: "modal.plugin.team_clustering.object_tracker_run_none",
          },
          {
            field: "select_options",
            name: "gallery_mode",
            value: "protos",
            items: [
              { title: t("modal.plugin.osnet_reid.gallery_mode_protos"), value: "protos" },
              { title: t("modal.plugin.osnet_reid.gallery_mode_tracks"), value: "tracks" },
            ],
            text: t("modal.plugin.osnet_reid.gallery_mode"),
          },
          {
            field: "select_options",
            name: "model_name",
            value: "osnet_x1_0",
            items: [
              { title: "OSNet x1.0", value: "osnet_x1_0" },
              { title: "OSNet-IBN x1.0", value: "osnet_ibn_x1_0" },
              { title: "OSNet-AIN x1.0", value: "osnet_ain_x1_0" },
            ],
            text: t("modal.plugin.osnet_reid.model_name"),
          },
        ],
        // no checkpoint parameter: the backend picks the file from model_name
        optional_parameters: [
          {
            field: "slider",
            min: 0.6,
            max: 0.9,
            value: 0.72,
            step: 0.01,
            name: "match_thresh",
            text: t("modal.plugin.osnet_reid.match_thresh"),
          },
          {
            field: "slider",
            min: 0.85,
            max: 0.95,
            value: 0.85,
            step: 0.01,
            name: "update_threshold",
            text: t("modal.plugin.osnet_reid.update_threshold"),
          },
          {
            field: "slider",
            min: 0.98,
            max: 0.99,
            value: 0.98,
            step: 0.001,
            name: "ema_alpha",
            text: t("modal.plugin.osnet_reid.ema_alpha"),
          },
          {
            field: "slider",
            min: 0.05,
            max: 0.08,
            value: 0.06,
            step: 0.005,
            name: "margin",
            text: t("modal.plugin.osnet_reid.margin"),
          },
          {
            field: "slider",
            min: 0.65,
            max: 0.8,
            value: 0.7,
            step: 0.01,
            name: "prototype_weight",
            text: t("modal.plugin.osnet_reid.prototype_weight"),
          },
          {
            field: "slider",
            min: 0.2,
            max: 0.35,
            value: 0.3,
            step: 0.01,
            name: "cache_weight",
            text: t("modal.plugin.osnet_reid.cache_weight"),
          },
          {
            field: "slider",
            min: 8,
            max: 12,
            value: 10,
            step: 1,
            name: "cache_size",
            text: t("modal.plugin.osnet_reid.cache_size"),
          },
          {
            field: "slider",
            min: 90,
            max: 300,
            value: 120,
            step: 10,
            name: "max_missed",
            text: t("modal.plugin.osnet_reid.max_missed"),
          },
          {
            field: "slider",
            min: 5,
            max: 512,
            value: 128,
            step: 1,
            name: "crop_size_x",
            text: t("modal.plugin.osnet_reid.crop_size_x"),
            hidden: true,
          },
          {
            field: "slider",
            min: 5,
            max: 512,
            value: 256,
            step: 1,
            name: "crop_size_y",
            text: t("modal.plugin.osnet_reid.crop_size_y"),
            hidden: true,
          },
          {
            field: "slider",
            min: 0,
            max: 0.8,
            value: 0,
            step: 0.05,
            name: "crop_x1_offset",
            text: t("modal.plugin.osnet_reid.crop_x1_offset"),
            hidden: true,
          },
          {
            field: "slider",
            min: 0,
            max: 0.8,
            value: 0,
            step: 0.05,
            name: "crop_y1_offset",
            text: t("modal.plugin.osnet_reid.crop_y1_offset"),
            hidden: true,
          },
          {
            field: "slider",
            min: 0,
            max: 0.8,
            value: 0,
            step: 0.05,
            name: "crop_x2_offset",
            text: t("modal.plugin.osnet_reid.crop_x2_offset"),
            hidden: true,
          },
          {
            field: "slider",
            min: 0,
            max: 0.8,
            value: 0,
            step: 0.05,
            name: "crop_y2_offset",
            text: t("modal.plugin.osnet_reid.crop_y2_offset"),
            hidden: true,
          },
        ],
      },
      {
        name: t("modal.plugin.calibration_static_dlt.plugin_name"),
        description: t("modal.plugin.calibration_static_dlt.plugin_description"),
        icon: "mdi-camera-enhance",
        plugin: "calibration_static_dlt",
        id: 702,
        parameters: [
          {
            field: "select_calibration",
            // field: "text_field",
            name: "calibration_id",
            value: "",
            text: t("modal.plugin.calibration_static_dlt.calibration_id"),
            hint: t("modal.plugin.calibration_static_dlt.calibration_id_hint"),
          },
        ],
        optional_parameters: [],
      },
      {
        name: t("modal.plugin.calibration_lens_solve.plugin_name"),
        description: t("modal.plugin.calibration_lens_solve.plugin_description"),
        icon: "mdi-camera-iris",
        plugin: "calibration_lens_solve",
        id: 707,
        parameters: [
          {
            field: "select_calibration",
            name: "calibration_id",
            value: "",
            text: t("modal.plugin.calibration_static_dlt.calibration_id"),
            hint: t("modal.plugin.calibration_lens_solve.calibration_id_hint"),
          },
        ],
        optional_parameters: [
          {
            field: "slider",
            min: 2,
            max: 20,
            value: 8,
            step: 1,
            name: "num_frames",
            text: t("modal.plugin.calibration_lens_solve.num_frames"),
            hint: t("modal.plugin.calibration_lens_solve.num_frames_hint"),
          },
        ],
      },
      {
        name: t("modal.plugin.kpi_computation.plugin_name"),
        description: t("modal.plugin.kpi_computation.plugin_description"),
        icon: "mdi-chart-line",
        plugin: "kpi_computation",
        id: 703,
        parameters: [
          {
            field: "select_options",
            name: "format",
            value: "kinexon",
            items: [
              ...positionDataStore.provider.map((p) => ({ title: p.name, value: p.id })),
              { title: "SportVid", value: "sportvid" },
            ],
            text: t("modal.plugin.kpi_computation.format"),
            dataTour: "kpi-format",
          },
          {
            field: "select_tracking_data",
            name: "tracking_data_id",
            value: "",
            text: t("modal.plugin.kpi_computation.tracking_data_id"),
            hint: t("modal.plugin.kpi_computation.tracking_data_id_hint"),
            format_filter: "kinexon",
            dataTour: "kpi-tracking-data",
          },
          {
            field: "select_object_tracker_run",
            name: "object_tracker_run_id",
            value: "",
            text: t("modal.plugin.kpi_computation.object_tracker_run_id"),
            hint: t("modal.plugin.kpi_computation.object_tracker_run_id_hint"),
            hidden: true,
            dataTour: "kpi-bytetrack-run",
          },
          {
            field: "select_calibration",
            name: "calibration_id",
            value: "",
            text: t("modal.plugin.kpi_computation.calibration_id"),
            hint: t("modal.plugin.kpi_computation.calibration_id_hint"),
            hidden: true,
            dlt: true,
            dataTour: "kpi-calibration",
          },
        ],
        optional_parameters: [
          {
            field: "select_options",
            name: "filter_type",
            value: "",
            items: [
              { title: t("modal.plugin.kpi_computation.filter_none"), value: "" },
              {
                title: t("modal.plugin.kpi_computation.filter_butterworth"),
                value: "butterworth_lowpass",
              },
              { title: t("modal.plugin.kpi_computation.filter_savgol"), value: "savgol_lowpass" },
            ],
            text: t("modal.plugin.kpi_computation.filter_type"),
            dataTour: "kpi-filter-type",
          },
          {
            field: "slider",
            name: "order",
            value: 3,
            min: 1,
            max: 10,
            step: 1,
            text: t("modal.plugin.kpi_computation.order"),
            hidden: true,
          },
          {
            field: "slider",
            name: "Wn",
            value: 1.0,
            min: 0.01,
            max: 10.0,
            step: 0.01,
            text: t("modal.plugin.kpi_computation.Wn"),
            hidden: true,
          },
          {
            field: "slider",
            name: "window_length",
            value: 5,
            min: 3,
            max: 51,
            step: 2,
            text: t("modal.plugin.kpi_computation.window_length"),
            hidden: true,
          },
          {
            field: "slider",
            name: "poly_order",
            value: 3,
            min: 1,
            max: 10,
            step: 1,
            text: t("modal.plugin.kpi_computation.poly_order"),
            hidden: true,
          },
        ],
      },
    ],
  },
]);

// Toggle visibility of filter hyperparameters for kpi_computation based on selected filter_type
const kpiOptionalParams = computed(() => {
  const group = plugins.value.find((g) => g.id === 7);
  const plugin = group?.children.find((p) => p.id === 703);
  return plugin?.optional_parameters || [];
});

watch(
  () => kpiOptionalParams.value.find((p) => p.name === "filter_type")?.value,
  (filterType) => {
    for (const p of kpiOptionalParams.value) {
      if (p.name === "order" || p.name === "Wn") {
        p.hidden = filterType !== "butterworth_lowpass";
      } else if (p.name === "window_length" || p.name === "poly_order") {
        p.hidden = filterType !== "savgol_lowpass";
      }
    }
  },
  { immediate: true }
);

// Toggle tracking_data_id / object_tracker_run_id visibility based on format
const kpiParams = computed(() => {
  const group = plugins.value.find((g) => g.id === 7);
  const plugin = group?.children.find((p) => p.id === 703);
  return plugin?.parameters || [];
});

watch(
  () => kpiParams.value.find((p) => p.name === "format")?.value,
  (fmt) => {
    const trackingParam = kpiParams.value.find((p) => p.name === "tracking_data_id");
    const bytetrackParam = kpiParams.value.find((p) => p.name === "object_tracker_run_id");
    const calibrationParam = kpiParams.value.find((p) => p.name === "calibration_id");
    if (trackingParam) {
      trackingParam.hidden = fmt === "sportvid";
      trackingParam.format_filter = fmt !== "sportvid" ? fmt : null;
      trackingParam.value = "";
    }
    if (bytetrackParam) bytetrackParam.hidden = fmt !== "sportvid";
    if (calibrationParam) calibrationParam.hidden = fmt !== "sportvid";
  },
  { immediate: true }
);

const objectTrackerParams = computed(() => {
  const group = plugins.value.find((g) => g.id === 7);
  const plugin = group?.children.find((p) => p.id === 704);
  return plugin?.parameters || [];
});

const objectTrackerOptionalParams = computed(() => {
  const group = plugins.value.find((g) => g.id === 7);
  const plugin = group?.children.find((p) => p.id === 704);
  return plugin?.optional_parameters || [];
});

watchObjectTrackerSelection(objectTrackerParams, objectTrackerOptionalParams);

const teamClusteringParams = computed(() => {
  const group = plugins.value.find((g) => g.id === 7);
  const plugin = group?.children.find((p) => p.id === 705);
  return plugin?.parameters || [];
});

const teamClusteringOptionalParams = computed(() => {
  const group = plugins.value.find((g) => g.id === 7);
  const plugin = group?.children.find((p) => p.id === 705);
  return plugin?.optional_parameters || [];
});

// Only relevant for HDBSCAN: distance metric and cluster-selection epsilon.
const HDBSCAN_ONLY_PARAMS = ["metric", "cluster_selection_epsilon"];
// Only relevant for K-Means: number of initializations and the random seed.
const KMEANS_ONLY_PARAMS = ["n_init", "random_state"];

watch(
  () => teamClusteringParams.value.find((p) => p.name === "clustering_algo")?.value,
  (algo) => {
    for (const p of teamClusteringOptionalParams.value) {
      if (HDBSCAN_ONLY_PARAMS.includes(p.name)) p.hidden = algo !== "HDBSCAN";
      if (KMEANS_ONLY_PARAMS.includes(p.name)) p.hidden = algo !== "KMEANS";
    }
  },
  { immediate: true }
);

watch(
  () => teamClusteringOptionalParams.value.find((p) => p.name === "use_pca")?.value,
  (usePca) => {
    const pcaComponentsParam = teamClusteringOptionalParams.value.find(
      (p) => p.name === "pca_components"
    );
    if (pcaComponentsParam) pcaComponentsParam.hidden = !usePca;
  },
  { immediate: true }
);

const osnetReidParams = computed(() => {
  const group = plugins.value.find((g) => g.id === 7);
  const plugin = group?.children.find((p) => p.id === 706);
  return plugin?.parameters || [];
});

const osnetReidOptionalParams = computed(() => {
  const group = plugins.value.find((g) => g.id === 7);
  const plugin = group?.children.find((p) => p.id === 706);
  return plugin?.optional_parameters || [];
});

// Only relevant for gallery_mode "protos" (ProtoGallery): prototype/cache-based matching
// hyperparameters. "tracks" mode (Gallery) only uses match_thresh & max_missed.
const PROTOS_ONLY_PARAMS = [
  "update_threshold",
  "ema_alpha",
  "cache_size",
  "margin",
  "prototype_weight",
  "cache_weight",
];

watch(
  () => osnetReidParams.value.find((p) => p.name === "gallery_mode")?.value,
  (galleryMode) => {
    for (const p of osnetReidOptionalParams.value) {
      if (PROTOS_ONLY_PARAMS.includes(p.name)) p.hidden = galleryMode !== "protos";
    }
  },
  { immediate: true }
);

// Only offer plugins the backend can run now (deployed Ray plugins); null = unknown,
// show everything.
const availablePlugins = ref(null);
const pluginsSorted = computed(() => {
  const available = availablePlugins.value ? new Set(availablePlugins.value) : null;
  return plugins.value
    .map((group) =>
      available ? { ...group, children: group.children.filter((p) => available.has(p.plugin)) } : group
    )
    .filter((group) => group.children.length > 0)
    .sort((a, b) => a.name.localeCompare(b.name));
});

const selected = computed(() => {
  if (!activeNode.value.length) return undefined;

  const id = activeNode.value[0];
  if (id < 100) return undefined;

  let plugin_group = plugins.value.find((group) => group.id === parseInt(id / 100));
  let plugin = plugin_group?.children.find((plugin) => plugin.id === id);

  return plugin;
});

const runPlugin = async (plugin, parameters, optional_parameters) => {
  parameters = [...parameters, ...optional_parameters];

  if (plugin === "object_tracker") {
    const trackingTargetIndex = parameters.findIndex((e) => e.name === "tracking_target");
    if (trackingTargetIndex >= 0) {
      const target = parameters[trackingTargetIndex].value;
      const detector = parameters.find((e) => e.name === "detector")?.value;
      parameters.splice(trackingTargetIndex, 1);

      const classes = objectTrackerClasses(target, detector);
      if (classes) {
        parameters.push({ name: "classes", value: classes, group: "detector_params" });
      }
    }
  }

  // `hidden`: not applicable here, dropped from the submission (backend defaults apply); `group`: bundled into one nested object.
  const grouped = {};
  const ungrouped = [];
  for (const e of parameters) {
    if (e.hidden) continue;
    if (e.group) {
      setGroupedValue(grouped, e);
    } else {
      ungrouped.push(e);
    }
  }

  parameters = ungrouped.map((e) => {
    if ("file" in e) {
      return { name: e.name, file: e.file };
    } else {
      return { name: e.name, value: e.value };
    }
  });
  for (const [name, value] of Object.entries(grouped)) {
    parameters.push({ name, value });
  }

  for (const video of props.videoIds) {
    const video_params = [];
    for (const param of parameters) {
      if (param.name === "shot_timeline_id" || param.name == "scalar_timeline_id") {
        video_params.push({
          name: param.name,
          value: param.value.timeline_ids[param.value.video_ids.indexOf(video)],
        });
      } else if (param.name === "timeline_ids") {
        video_params.push({
          name: param.name,
          value: param.value.map((t) => t.timeline_ids[t.video_ids.indexOf(video)]),
        });
      } else {
        video_params.push(param);
      }
    }

    pluginRunStore.submit({ plugin, parameters: video_params, videoId: video }).then(() => {
      dialog.value = false;
    });
  }
};

watch(
  () => dialog.value,
  (value) => {
    emit("update:modelValue", value);
    if (!value) {
      window.dispatchEvent(new Event("plugin-overview-closed"));
    }
  }
);

watch(
  () => props.modelValue,
  (value) => {
    if (value) {
      dialog.value = true;
    }
  }
);

const opened = ref([]);
watch(
  () => tutorialStore.currentStepId,
  (stepId) => {
    if (stepId === "modal-plugin-select") {
      opened.value = [7];
    }
  }
);
watch(
  () => tutorialStore.tutorialActivePluginId,
  (pluginId) => {
    if (pluginId !== null) {
      const groupId = Math.floor(pluginId / 100);
      if (!opened.value.includes(groupId)) {
        opened.value = [...opened.value, groupId];
      }
      activeNode.value = [pluginId];
    }
  }
);
watch(
  () => tutorialStore.tutorialPluginGroupOpen,
  (groupId) => {
    if (groupId !== null && !opened.value.includes(groupId)) {
      opened.value = [...opened.value, groupId];
    }
  }
);

onMounted(async () => {
  // window.dispatchEvent(new Event("plugin-overview-mounted"));
  tutorialStore.modalPluginVisible = true;
  document
    .querySelector("#v-list-group--id-7")
    ?.parentElement.setAttribute("data-tour", "plugin-object-tracking-overview");
  availablePlugins.value = await pluginRunStore.fetchAvailable();
});

onBeforeUnmount(() => {
  tutorialStore.modalPluginVisible = false;
});
</script>
