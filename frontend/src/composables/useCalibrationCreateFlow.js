import { ref, watch } from "vue";
import { useCalibrationAssetStore } from "@/stores/calibration_asset";

// Shared "create calibration" flow for hosts of Parameters.vue's select_calibration field: new asset, then the calibration editor.
export function useCalibrationCreateFlow(dialog) {
  const calibrationAssetStore = useCalibrationAssetStore();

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

  return { showCalibrationCreate, onCreateCalibration, onSelectCalibration };
}
