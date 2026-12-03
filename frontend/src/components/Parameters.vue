<template>
  <div>
    <template v-for="parameter in parameters">
      <v-text-field
        v-model="parameter.value"
        :label="parameter.text"
        :rules="getRules(parameter)"
        v-if="parameter.field == 'text_field'"
        :key="parameter.name"
      ></v-text-field>

      <v-select
        v-model="parameter.value"
        :items="parameter.items"
        :label="parameter.text"
        :rules="getRules(parameter)"
        v-if="parameter.field == 'select_options'"
        :key="parameter.name"
      ></v-select>

      <v-select
        v-model="parameter.value"
        :items="shot_timelines"
        :label="parameter.text"
        :hint="parameter.hint"
        :rules="getRules(parameter)"
        item-text="name"
        item-value="ids"
        v-if="parameter.field == 'select_timeline' && shot_timelines.length > 0"
        :key="parameter.name"
        persistent-hint
      ></v-select>

      <v-select
        v-model="parameter.value"
        :items="scalar_timelines"
        :label="parameter.text"
        :hint="parameter.hint"
        :rules="getRules(parameter)"
        item-text="name"
        item-value="ids"
        v-if="
          parameter.field == 'select_scalar_timelines' &&
          scalar_timelines.length > 0
        "
        :key="parameter.name"
        multiple
        persistent-hint
      ></v-select>

      <v-select
        v-model="parameter.value"
        :items="scalar_timelines"
        :label="parameter.text"
        :hint="parameter.hint"
        :rules="getRules(parameter)"
        item-text="name"
        item-value="ids"
        v-if="
          parameter.field == 'select_scalar_timeline' &&
          scalar_timelines.length > 0
        "
        :key="parameter.name"
        persistent-hint
      ></v-select>

      <div v-if="parameter.field == 'slider'" :key="parameter.name">
        <v-row v-if="parameter.hint_left && parameter.hint_right">
          <v-col cols="3" style="display: flex; justify-content: flex-end">{{
            parameter.hint_left
          }}</v-col>
          <v-col cols="6">
            <v-slider
              v-model="parameter.value"
              :min="parameter.min"
              :max="parameter.max"
              :step="parameter.step"
              :value="parameter.default"
              :disabled="parameter.disabled"
              :hint="parameter.hint"
              thumb-label="always"
              persistent-hint
            >
            </v-slider>
          </v-col>
          <v-col cols="3">{{ parameter.hint_right }}</v-col>
        </v-row>
        <v-slider
          v-else
          v-model="parameter.value"
          :label="parameter.text"
          :min="parameter.min"
          :max="parameter.max"
          :step="parameter.step"
          :value="parameter.default"
          :disabled="parameter.disabled"
          :hint="parameter.hint"
          thumb-label="always"
          persistent-hint
        >
        </v-slider>
      </div>

      <div v-if="parameter.field == 'buttongroup'" :key="parameter.name">
        <p>
          {{ parameter.text }}
        </p>
        <v-btn-toggle
          v-model="parameter.value"
          :label="parameter.text"
          tile
          group
          mandatory
        >
          <v-btn v-for="button in parameter.buttons" :key="button">
            {{ button }}
          </v-btn>
        </v-btn-toggle>
      </div>

      <div v-if="parameter.field == 'image_input'" :key="parameter.name">
        <v-file-input
          v-model="parameter.file"
          :label="parameter.text"
          :hint="parameter.hint"
          :rules="getRules(parameter)"
          accept="image/jpeg, image/png, image/webp, .jpg, .jpeg, .png, .webp"
          persistent-hint
          filled
          prepend-icon=" mdi-camera"
        >
        </v-file-input>
      </div>

      <div v-if="parameter.field == 'csv_input'" :key="parameter.name">
        <v-file-input
          v-model="parameter.file"
          :label="parameter.text"
          :hint="parameter.hint"
          :rules="getRules(parameter)"
          accept="text/csv"
          persistent-hint
          filled
          prepend-icon=" mdi-file-delimited-outline"
        >
        </v-file-input>
      </div>

      <div v-if="parameter.field == 'checkbox'" :key="parameter.name">
        <v-checkbox
          v-model="parameter.value"
          :label="parameter.text"
          :hint="parameter.hint"
          hide-details
        >
        </v-checkbox>
      </div>
    </template>
  </div>
</template>

<script>
import { mapStores } from "pinia";
import { useTimelineStore } from "../store/timeline";
import { usePluginRunResultStore } from "../store/plugin_run_result";

export default {
  props: {
    parameters: { type: Array, default: () => [] },
    videoIds: { type: Array, default: () => [] },
    requiredByDefault: { type: Boolean, default: false },
  },
  methods: {
    isRequired(parameter) {
      return parameter.required !== undefined
        ? parameter.required
        : this.requiredByDefault;
    },
    formatLabel(parameter) {
      return this.isRequired(parameter)
        ? `${parameter.text} *`
        : parameter.text;
    },
    getRules(parameter) {
      if (!this.isRequired(parameter)) return [];
      return [
        (v) => {
          if (Array.isArray(v)) {
            return v.length > 0 || "This field is required";
          }
          return (
            (v !== null && v !== undefined && v !== "") ||
            "This field is required"
          );
        },
      ];
    },
    groupTimelines(timelines) {
      let timelinesGroups = {};
      for (const timeline of timelines) {
        if (!(timeline.name in timelinesGroups)) {
          timelinesGroups[timeline.name] = {
            name: timeline.name,
            ids: {
              timeline_ids: [],
              video_ids: [],
            },
          };
        } else if (
          timelinesGroups[timeline.name].ids.video_ids.indexOf(
            timeline.video_id
          ) >= 0
        ) {
          continue;
        }
        timelinesGroups[timeline.name].ids.timeline_ids.push(timeline.id);
        timelinesGroups[timeline.name].ids.video_ids.push(timeline.video_id);
      }
      return Object.values(timelinesGroups).filter(
        (t) => t.ids.video_ids.length == this.videoIds.length
      );
    },
  },
  computed: {
    shot_timelines() {
      let timelines = this.timelineStore.all.filter(
        (timeline) =>
          timeline.type == "ANNOTATION" &&
          this.videoIds.indexOf(timeline.video_id) >= 0
      );
      return this.groupTimelines(timelines);
    },
    scalar_timelines() {
      // this.timelineStore.all.filter((t) => t.type === "PLUGIN_RESULT").forEach(element => {
      //   console.log(element.name)
      //   console.log(element.plugin)
      // });
      let timelines = this.timelineStore.all.filter(
        (t) =>
          t.type === "PLUGIN_RESULT" &&
          t.plugin &&
          t.plugin.type == "SCALAR" &&
          this.videoIds.indexOf(t.video_id) >= 0
      );
      timelines = this.groupTimelines(timelines);

      return timelines;
    },
    ...mapStores(useTimelineStore, usePluginRunResultStore),
  },
};
</script>
