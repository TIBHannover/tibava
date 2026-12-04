<template>
  <v-card :class="['d-flex', 'flex-column']" style="text-align: center" flat color="transparent">
    <v-dialog v-model="dialog" width="700">
      <v-card>
        <v-toolbar color="primary">
          <v-toolbar-title class="text-h6">
            {{ $t("modal.video.upload.title") }}
          </v-toolbar-title>

          <template #append>
            <v-btn icon="mdi-close" @click="dialog = false" variant="plain" color="grey" />
          </template>
        </v-toolbar>

        <v-card-text class="pt-4 scrollable-content" data-tour="modal-video-upload">
          <v-form v-if="canUpload">
            <div class="text-center d-flex justify-center mb-2">
              <div class="storage-bar-container">
                <div class="storage-bar-fill" :style="{ width: progressPercentage + '%' }">
                  {{ sizeInWords(usedStorageSize) }} / {{ sizeInWords(maxStorageSize) }}
                </div>
              </div>
            </div>

            <v-text-field
              v-model="video.title"
              :counter="120"
              persistent-counter
              variant="underlined"
              :label="$t('modal.video.upload.video_title')"
              required
              clearable
              clear-icon="mdi-close-circle-outline"
              prepend-icon="mdi-pencil"
            />

            <v-file-input
              v-model="video.file"
              :rules="[validateFile]"
              :label="$t('modal.video.upload.file')"
              :accept="VIDEO_EXTENSIONS.join(',')"
              prepend-icon="mdi-movie-filter"
              class="mt-2"
              density="comfortable"
              show-size
              :hint="
                $t('modal.video.upload.hint', { maxSize: sizeInWords(userStore.maxVideoSize) })
              "
              persistent-hint
              variant="underlined"
            />

            <v-select
              v-model="video.sport"
              :items="sportOptions"
              item-title="title"
              item-value="value"
              prepend-icon="mdi-run"
              :label="$t('modal.video.upload.sport')"
              density="compact"
              variant="outlined"
              class="mt-6"
            />

            <v-row dense>
              <v-col cols="6">
                <v-text-field
                  v-model.number="video.fieldLength"
                  type="number"
                  step="any"
                  :label="$t('modal.video.upload.field_length')"
                  prepend-icon="mdi-ruler"
                  clearable
                  min="1"
                  density="comfortable"
                  hide-spin-buttons
                  variant="underlined"
                />
              </v-col>

              <v-col cols="6">
                <v-text-field
                  v-model.number="video.fieldWidth"
                  type="number"
                  step="any"
                  :label="$t('modal.video.upload.field_width')"
                  prepend-icon="mdi-ruler"
                  clearable
                  min="1"
                  density="comfortable"
                  hide-spin-buttons
                  variant="underlined"
                />
              </v-col>
            </v-row>

            <v-alert
              v-if="!video.fieldLength || !video.fieldWidth"
              type="warning"
              density="compact"
              border="start"
              variant="tonal"
              icon="mdi-alert-circle-outline"
              style="font-size: 0.8rem"
            >
              <span v-if="!video.sport">
                {{ $t("modal.video.upload.field_warning_no_sport") }}
              </span>
              <span v-else-if="sportDefaults">
                {{
                  $t("modal.video.upload.field_warning", {
                    defaultLength: sportDefaults.length,
                    defaultWidth: sportDefaults.width,
                  })
                }}
              </span>
              <span v-else>
                {{ $t("modal.video.upload.field_warning_no_sport") }}
              </span>
            </v-alert>
            <div v-else class="mt-n6" />

            <v-divider class="my-4 mx-16" />

            <v-select
              v-model="video.division"
              :items="divisions"
              item-title="title"
              item-value="value"
              :label="$t('modal.video.upload.division')"
              density="compact"
              variant="outlined"
            />

            <v-row dense>
              <v-col cols="5">
                <v-select
                  v-model="video.currentPosition"
                  :items="positions"
                  :label="$t('modal.video.upload.position')"
                  density="compact"
                  variant="outlined"
                />
              </v-col>
              <v-col cols="2" class="d-flex justify-center mt-2">
                <span>{{ $t("modal.video.upload.out_of") }}</span>
              </v-col>
              <v-col cols="5">
                <v-select
                  v-model="video.totalNumberofTeams"
                  :items="totalTeamsOptions"
                  :label="$t('modal.video.upload.total_teams')"
                  density="compact"
                  variant="outlined"
                />
              </v-col>
            </v-row>

            <v-select
              v-model="video.ageGroup"
              :items="ageGroups"
              item-title="title"
              item-value="value"
              :label="$t('modal.video.upload.age_group')"
              density="compact"
              variant="outlined"
            />

            <v-divider class="mb-6 mx-16" />

            <div
              v-if="isUploading"
              class="d-flex align-center mt-n1 ml-16"
              style="max-width: calc(100% - 128px); gap: 10px"
            >
              <v-progress-linear v-model="uploadingProgress" class="flex-grow-1" />
              <span
                v-if="uploadEtaText"
                class="text-caption text-medium-emphasis text-no-wrap"
              >
                {{ uploadEtaText }}
              </span>
            </div>
            <div v-else class="mt-n6" />

            <v-checkbox v-model="checkbox" required class="ml-n2">
              <template #label>
                <i18n-t keypath="terms_of_use.confirmation" tag="span">
                  <template #title>
                    <router-link
                      to="/terms-of-use"
                      target="_blank"
                      class="text-primary terms-of-use-link"
                    >
                      {{ $t("terms_of_use.title") }}
                    </router-link>
                  </template>
                </i18n-t>
              </template>
            </v-checkbox>

            <v-btn
              class="mr-4 mt-n4"
              :disabled="disabled"
              @click="uploadVideo"
              data-tour="upload-video"
            >
              {{ $t("button.upload") }}
            </v-btn>
          </v-form>

          <div v-else class="text-center my-4">
            <span class="text-error">
              {{ $t("modal.video.upload.upload_denied") }}
            </span>
          </div>
        </v-card-text>
      </v-card>
    </v-dialog>
  </v-card>
</template>

<script setup>
import { ref, computed, watch } from "vue";
import { useI18n } from "vue-i18n";
import { getEtaDisplay } from "@/plugins/time";
import { useVideoUploadStore } from "@/stores/video_upload";
import { useUserStore } from "@/stores/user";
import { useTopViewStore } from "@/stores/top_view";
import { useTutorialStore } from "@/stores/tutorial";

const videoUploadStore = useVideoUploadStore();
const userStore = useUserStore();
const topViewStore = useTopViewStore();
const tutorialStore = useTutorialStore();

const props = defineProps({
  modelValue: {
    type: Boolean,
    default: false,
  },
});
const emit = defineEmits();

const { t } = useI18n();

// keep in sync with VIDEO_EXTENSIONS in backend/utils/upload.py
const VIDEO_EXTENSIONS = [".mp4", ".m4v", ".mov", ".mkv", ".webm", ".avi", ".mts", ".m2ts", ".ogv"];

const video = ref({
  title: null,
  file: null,
  sport: null,
  fieldLength: null,
  fieldWidth: null,
  division: null,
  currentPosition: null,
  totalNumberofTeams: null,
  ageGroup: null,
});

const sportOptions = computed(() =>
  topViewStore.sports.map((s) => ({ title: s.title, value: s.key }))
);

const SPORT_FIELD_DEFAULTS = {
  soccer:     { length: 105, width: 68 },
  handball:   { length: 40,  width: 20 },
  basketball: { length: 28,  width: 15 },
  climbing:   { length: 15,  width: 15 },
};

const sportDefaults = computed(() => SPORT_FIELD_DEFAULTS[video.value.sport] ?? null);

// plugins the user can pick to run after the upload (thumbnail and camera motion always run)
const analysers = ref([]);
const selectedAnalysers = ref(analysers.value.filter((a) => !a.disabled).map((a) => a.model));
watch(
  analysers,
  (list) => {
    selectedAnalysers.value = list.filter((a) => !a.disabled).map((a) => a.model);
  },
  { immediate: true }
);

const dialog = ref(props.modelValue);
watch(
  () => dialog.value,
  (value) => {
    emit("update:modelValue", value);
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

const DIVISION_KEYS = ["liga_1", "liga_2", "liga_3", "liga_4", "liga_5", "liga_6", "liga_7", "liga_8", "liga_9", "liga_10", "other"];
const divisions = computed(() =>
  DIVISION_KEYS.map((key) => ({ title: t(`modal.video.upload.divisions.${key}`), value: key }))
);
const positions = ref(Array.from({ length: 20 }, (_, i) => String(i + 1)));
const totalTeamsOptions = computed(() => {
  const pos = Number(video.value.currentPosition);
  if (!pos || pos < 1) return positions.value;
  return positions.value.filter((p) => Number(p) >= pos);
});
watch(
  () => video.value.currentPosition,
  (pos) => {
    if (pos && video.value.totalNumberofTeams && Number(video.value.totalNumberofTeams) < Number(pos)) {
      video.value.totalNumberofTeams = pos;
    }
  }
);
const AGE_GROUP_KEYS = ["men", "u19_male", "u17_male", "women", "u19_female", "u17_female", "other"];
const ageGroups = computed(() =>
  AGE_GROUP_KEYS.map((key) => ({ title: t(`modal.video.upload.age_groups.${key}`), value: key }))
);

const isUploading = computed(() => videoUploadStore.isUploading);
const uploadingProgress = computed(() => videoUploadStore.progress);
const uploadEtaText = computed(() => {
  const display = getEtaDisplay(videoUploadStore.uploadEtaSeconds);
  return display ? t("progress.eta", { time: display }) : "";
});

const checkbox = ref(false);
const fileValid = ref(false);

const maxStorageSize = computed(() => userStore.maxStorageSize);
const usedStorageSize = computed(() => userStore.usedStorageSize);
const remainingStorageSize = computed(() => userStore.remainingStorageSize);
const canUpload = computed(() => {
  return remainingStorageSize.value > 0;
});
const disabled = computed(() => {
  const v = video.value;
  return (
    !checkbox.value ||
    !fileValid.value ||
    uploadingProgress.value !== 0 ||
    !v.title ||
    !v.file ||
    !v.sport ||
    !v.division ||
    !v.currentPosition ||
    !v.totalNumberofTeams ||
    !v.ageGroup
  );
});

watch(disabled, (val) => {
  if (tutorialStore.isTutorialRunning && tutorialStore.currentTutorialId === "upload-video") {
    tutorialStore.uploadFormReady = !val;
  }
});

const sizeInWords = (size) => {
  if (size === null || size === undefined) return "0 B";

  const units = ["B", "kB", "MB", "GB", "TB"];
  let i = 0;
  let s = size;

  while (s >= 1024 && i < units.length - 1) {
    s = s / 1024;
    i++;
  }

  return Math.round(s * 100) / 100 + units[i];
};

const validateFile = (file) => {
  if (Array.isArray(file)) {
    file = file[0];
  }

  if (!file || !file.name) {
    fileValid.value = false;
    return t("modal.video.upload.validate.file_required", {
      maxSize: sizeInWords(userStore.maxVideoSize),
    });
  }
  if (file.size > userStore.maxVideoSize) {
    fileValid.value = false;
    return t("modal.video.upload.validate.file_exceeds", {
      maxSize: sizeInWords(userStore.maxVideoSize),
    });
  }
  if (!VIDEO_EXTENSIONS.some((ext) => file.name.toLowerCase().endsWith(ext))) {
    fileValid.value = false;
    return t("modal.video.upload.validate.file_format_invalid");
  }

  fileValid.value = true;
  return true;
};

const uploadVideo = async () => {
  const params = {
    video: video.value,
    analyser: selectedAnalysers.value,
  };

  await videoUploadStore.upload(params);
  dialog.value = false;
  fileValid.value = false;
};

const progressPercentage = computed(() => {
  if (!maxStorageSize.value) return 0;
  return Math.min(100, Math.max(0, (remainingStorageSize.value / maxStorageSize.value) * 100));
});
</script>

<style scoped>
.terms-of-use-link {
  font-weight: bold;
  text-decoration: none;
}

.terms-of-use-link:hover {
  text-decoration: underline;
}

.span-border {
  border: 1px solid #ccc;
  padding: 10px;
  margin-bottom: 10px;
  border-radius: 4px;
}

.scrollable-content {
  max-height: 500px;
  overflow-y: auto;
}

.storage-bar-container {
  width: 80%;
  background-color: #e0e0e0;
  border-radius: 8px;
  overflow: hidden;
  height: 40px;
}

.storage-bar-fill {
  background-color: rgba(var(--v-theme-primary));
  color: white;
  font-weight: bold;
  display: flex;
  justify-content: center;
  align-items: center;
  height: 100%;
  transition: width 0.3s ease;
  white-space: nowrap;
  overflow: hidden;
}
</style>
