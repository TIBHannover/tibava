import { defineStore } from "pinia";
import { ref, computed, watch } from "vue";
import axios from "../plugins/axios";
import config from "../../app.config";
import { useTopViewStore } from "./top_view";
import { usePlayerStore } from "@/stores/player";

export const useCalibrationAssetStore = defineStore(
  "calibration_asset",
  () => {
    const topViewStore = useTopViewStore();
    const playerStore = usePlayerStore();

    const isLoading = ref(false);
    const calibrationMode = ref(false);

    const calibrationAssetType = ref("marker");
    const setCalibrationAssetType = (type) => {
      calibrationAssetType.value = type;
    };

    const calibrationSport = ref("soccer");

    const calibrationAssetObjects = ref([]);
    const sportTemplates = {
      soccer: {
        marker: [
          {
            name: "Corner-top-left",
            id: "1",
            active: false,
            compAreaCoordsRel: [{ x: 0, y: 1, z: 0 }],
            videoCoordsRel: [{ x: null, y: null, z: null }],
          },
          {
            name: "Corner-top-right",
            id: "2",
            active: false,
            compAreaCoordsRel: [{ x: 1, y: 1, z: 0 }],
            videoCoordsRel: [{ x: null, y: null, z: null }],
          },
          {
            name: "Corner-bottom-left",
            id: "3",
            active: false,
            compAreaCoordsRel: [{ x: 0, y: 0, z: 0 }],
            videoCoordsRel: [{ x: null, y: null, z: null }],
          },
          {
            name: "Corner-bottom-right",
            id: "4",
            active: false,
            compAreaCoordsRel: [{ x: 1, y: 0, z: 0 }],
            videoCoordsRel: [{ x: null, y: null, z: null }],
          },
          {
            name: "Midline-top",
            id: "5",
            active: false,
            compAreaCoordsRel: [{ x: 0.5, y: 1, z: 0 }],
            videoCoordsRel: [{ x: null, y: null, z: null }],
          },
          {
            name: "Midline-bottom",
            id: "6",
            active: false,
            compAreaCoordsRel: [{ x: 0.5, y: 0, z: 0 }],
            videoCoordsRel: [{ x: null, y: null, z: null }],
          },
          {
            name: "Kick-off",
            id: "7",
            active: false,
            compAreaCoordsRel: [{ x: 0.5, y: 0.5, z: 0 }],
            videoCoordsRel: [{ x: null, y: null, z: null }],
          },
          {
            name: "Kick-off-circle-top",
            id: "8",
            active: false,
            compAreaCoordsRel: [{ x: 0.5, y: 0.6325, z: 0 }],
            videoCoordsRel: [{ x: null, y: null, z: null }],
          },
          {
            name: "Kick-off-circle-bottom",
            id: "9",
            active: false,
            compAreaCoordsRel: [{ x: 0.5, y: 0.3675, z: 0 }],
            videoCoordsRel: [{ x: null, y: null, z: null }],
          },
          {
            name: "Penalty-left",
            id: "10",
            active: false,
            compAreaCoordsRel: [{ x: 0.105, y: 0.5, z: 0 }],
            videoCoordsRel: [{ x: null, y: null, z: null }],
          },
          {
            name: "Penalty-area-left-corner-top",
            id: "11",
            active: false,
            compAreaCoordsRel: [{ x: 0.1575, y: 0.7975, z: 0 }],
            videoCoordsRel: [{ x: null, y: null, z: null }],
          },
          {
            name: "Penalty-area-left-corner-bottom",
            id: "12",
            active: false,
            compAreaCoordsRel: [{ x: 0.1575, y: 0.2025, z: 0 }],
            videoCoordsRel: [{ x: null, y: null, z: null }],
          },
          {
            name: "Goal-line-left-penalty-area-top",
            id: "13",
            active: false,
            compAreaCoordsRel: [{ x: 0, y: 0.7975, z: 0 }],
            videoCoordsRel: [{ x: null, y: null, z: null }],
          },
          {
            name: "Goal-line-left-penalty-area-bottom",
            id: "14",
            active: false,
            compAreaCoordsRel: [{ x: 0, y: 0.2025, z: 0 }],
            videoCoordsRel: [{ x: null, y: null, z: null }],
          },
          {
            name: "Penalty-arc-left-top",
            id: "15",
            active: false,
            compAreaCoordsRel: [{ x: 0.1575, y: 0.605, z: 0 }],
            videoCoordsRel: [{ x: null, y: null, z: null }],
          },
          {
            name: "Penalty-arc-left-bottom",
            id: "16",
            active: false,
            compAreaCoordsRel: [{ x: 0.1575, y: 0.395, z: 0 }],
            videoCoordsRel: [{ x: null, y: null, z: null }],
          },
          {
            name: "Penalty-right",
            id: "17",
            active: false,
            compAreaCoordsRel: [{ x: 0.895, y: 0.5, z: 0 }],
            videoCoordsRel: [{ x: null, y: null, z: null }],
          },
          {
            name: "Penalty-area-right-corner-top",
            id: "18",
            active: false,
            compAreaCoordsRel: [{ x: 0.8425, y: 0.7975, z: 0 }],
            videoCoordsRel: [{ x: null, y: null, z: null }],
          },
          {
            name: "Penalty-area-right-corner-bottom",
            id: "19",
            active: false,
            compAreaCoordsRel: [{ x: 0.8425, y: 0.2025, z: 0 }],
            videoCoordsRel: [{ x: null, y: null, z: null }],
          },
          {
            name: "Goal-line-right-penalty-area-top",
            id: "20",
            active: false,
            compAreaCoordsRel: [{ x: 1, y: 0.7975, z: 0 }],
            videoCoordsRel: [{ x: null, y: null, z: null }],
          },
          {
            name: "Goal-line-right-penalty-area-bottom",
            id: "21",
            active: false,
            compAreaCoordsRel: [{ x: 1, y: 0.2025, z: 0 }],
            videoCoordsRel: [{ x: null, y: null, z: null }],
          },
          {
            name: "Penalty-arc-right-top",
            id: "22",
            active: false,
            compAreaCoordsRel: [{ x: 0.8425, y: 0.605, z: 0 }],
            videoCoordsRel: [{ x: null, y: null, z: null }],
          },
          {
            name: "Penalty-arc-right-bottom",
            id: "23",
            active: false,
            compAreaCoordsRel: [{ x: 0.8425, y: 0.395, z: 0 }],
            videoCoordsRel: [{ x: null, y: null, z: null }],
          },
          {
            name: "Goal-area-left-corner-top",
            id: "24",
            active: false,
            compAreaCoordsRel: [{ x: 0.05, y: 0.635, z: 0 }],
            videoCoordsRel: [{ x: null, y: null, z: null }],
          },
          {
            name: "Goal-area-left-corner-bottom",
            id: "25",
            active: false,
            compAreaCoordsRel: [{ x: 0.05, y: 0.365, z: 0 }],
            videoCoordsRel: [{ x: null, y: null, z: null }],
          },
          {
            name: "Goal-line-left-goal-area-top",
            id: "26",
            active: false,
            compAreaCoordsRel: [{ x: 0, y: 0.635, z: 0 }],
            videoCoordsRel: [{ x: null, y: null, z: null }],
          },
          {
            name: "Goal-line-left-goal-area-bottom",
            id: "27",
            active: false,
            compAreaCoordsRel: [{ x: 0, y: 0.365, z: 0 }],
            videoCoordsRel: [{ x: null, y: null, z: null }],
          },
          {
            name: "Goal-area-right-corner-top",
            id: "28",
            active: false,
            compAreaCoordsRel: [{ x: 0.95, y: 0.635, z: 0 }],
            videoCoordsRel: [{ x: null, y: null, z: null }],
          },
          {
            name: "Goal-area-right-corner-bottom",
            id: "29",
            active: false,
            compAreaCoordsRel: [{ x: 0.95, y: 0.365, z: 0 }],
            videoCoordsRel: [{ x: null, y: null, z: null }],
          },
          {
            name: "Goal-line-right-goal-area-top",
            id: "30",
            active: false,
            compAreaCoordsRel: [{ x: 1, y: 0.635, z: 0 }],
            videoCoordsRel: [{ x: null, y: null, z: null }],
          },
          {
            name: "Goal-line-right-goal-area-bottom",
            id: "31",
            active: false,
            compAreaCoordsRel: [{ x: 1, y: 0.365, z: 0 }],
            videoCoordsRel: [{ x: null, y: null, z: null }],
          },
          // where the goal posts stand on the goal line (7.32 m apart)
          {
            name: "Goal-post-left-top",
            id: "32",
            active: false,
            compAreaCoordsRel: [{ x: 0, y: 0.5538, z: 0 }],
            videoCoordsRel: [{ x: null, y: null, z: null }],
          },
          {
            name: "Goal-post-left-bottom",
            id: "33",
            active: false,
            compAreaCoordsRel: [{ x: 0, y: 0.4462, z: 0 }],
            videoCoordsRel: [{ x: null, y: null, z: null }],
          },
          {
            name: "Goal-post-right-top",
            id: "34",
            active: false,
            compAreaCoordsRel: [{ x: 1, y: 0.5538, z: 0 }],
            videoCoordsRel: [{ x: null, y: null, z: null }],
          },
          {
            name: "Goal-post-right-bottom",
            id: "35",
            active: false,
            compAreaCoordsRel: [{ x: 1, y: 0.4462, z: 0 }],
            videoCoordsRel: [{ x: null, y: null, z: null }],
          },
        ],
        segment: [
          {
            name: "Sideline-top-left",
            id: "1",
            active: false,
            compAreaCoordsRel: [
              { x: 0, y: 1, z: 0 },
              { x: 0.5, y: 1, z: 0 },
            ],
            videoCoordsRel: [
              { x: null, y: null, z: null },
              { x: null, y: null, z: null },
            ],
          },
          {
            name: "Sideline-top-right",
            id: "2",
            active: false,
            compAreaCoordsRel: [
              { x: 0.5, y: 1, z: 0 },
              { x: 1, y: 1, z: 0 },
            ],
            videoCoordsRel: [
              { x: null, y: null, z: null },
              { x: null, y: null, z: null },
            ],
          },
          {
            name: "Sideline-bottom-left",
            id: "3",
            active: false,
            compAreaCoordsRel: [
              { x: 0, y: 0, z: 0 },
              { x: 0.5, y: 0, z: 0 },
            ],
            videoCoordsRel: [
              { x: null, y: null, z: null },
              { x: null, y: null, z: null },
            ],
          },
          {
            name: "Sideline-bottom-right",
            id: "4",
            active: false,
            compAreaCoordsRel: [
              { x: 0.5, y: 0, z: 0 },
              { x: 1, y: 0, z: 0 },
            ],
            videoCoordsRel: [
              { x: null, y: null, z: null },
              { x: null, y: null, z: null },
            ],
          },
          {
            name: "Sideline-left",
            id: "5",
            active: false,
            compAreaCoordsRel: [
              { x: 0, y: 1, z: 0 },
              { x: 0, y: 0, z: 0 },
            ],
            videoCoordsRel: [
              { x: null, y: null, z: null },
              { x: null, y: null, z: null },
            ],
          },
          {
            name: "Sideline-right",
            id: "6",
            active: false,
            compAreaCoordsRel: [
              { x: 1, y: 1, z: 0 },
              { x: 1, y: 0, z: 0 },
            ],
            videoCoordsRel: [
              { x: null, y: null, z: null },
              { x: null, y: null, z: null },
            ],
          },
          {
            name: "Midline",
            id: "7",
            active: false,
            compAreaCoordsRel: [
              { x: 0.5, y: 1, z: 0 },
              { x: 0.5, y: 0, z: 0 },
            ],
            videoCoordsRel: [
              { x: null, y: null, z: null },
              { x: null, y: null, z: null },
            ],
          },
          {
            name: "Kick-off-circle-left",
            id: "8",
            active: false,
            compAreaCoordsRel: [
              { x: 0.5, y: 0.64, z: 0 },
              { x: 0.436, y: 0.598, z: 0 },
              { x: 0.41, y: 0.5, z: 0 },
              { x: 0.436, y: 0.402, z: 0 },
              { x: 0.5, y: 0.36, z: 0 },
            ],
            videoCoordsRel: [
              { x: null, y: null, z: null },
              { x: null, y: null, z: null },
            ],
          },
          {
            name: "Kick-off-circle-right",
            id: "9",
            active: false,
            compAreaCoordsRel: [
              { x: 0.5, y: 0.64, z: 0 },
              { x: 0.564, y: 0.598, z: 0 },
              { x: 0.59, y: 0.5, z: 0 },
              { x: 0.564, y: 0.402, z: 0 },
              { x: 0.5, y: 0.36, z: 0 },
            ],
            videoCoordsRel: [
              { x: null, y: null, z: null },
              { x: null, y: null, z: null },
            ],
          },
          {
            name: "Penalty-area-left-top",
            id: "10",
            active: false,
            compAreaCoordsRel: [
              { x: 0, y: 0.7975, z: 0 },
              { x: 0.1575, y: 0.7975, z: 0 },
            ],
            videoCoordsRel: [
              { x: null, y: null, z: null },
              { x: null, y: null, z: null },
            ],
          },
          {
            name: "Penalty-area-left-bottom",
            id: "11",
            active: false,
            compAreaCoordsRel: [
              { x: 0, y: 0.2025, z: 0 },
              { x: 0.1575, y: 0.2025, z: 0 },
            ],
            videoCoordsRel: [
              { x: null, y: null, z: null },
              { x: null, y: null, z: null },
            ],
          },
          {
            name: "Penalty-area-left-main",
            id: "12",
            active: false,
            compAreaCoordsRel: [
              { x: 0.1575, y: 0.7975, z: 0 },
              { x: 0.1575, y: 0.2025, z: 0 },
            ],
            videoCoordsRel: [
              { x: null, y: null, z: null },
              { x: null, y: null, z: null },
            ],
          },
          {
            name: "Penalty-area-left-circle",
            active: false,
            compAreaCoordsRel: [
              { x: 0.1575, y: 0.61, z: 0 },
              { x: 0.1825, y: 0.565, z: 0 },
              { x: 0.1925, y: 0.5, z: 0 },
              { x: 0.1825, y: 0.435, z: 0 },
              { x: 0.1575, y: 0.39, z: 0 },
            ],
            videoCoordsRel: [
              { x: null, y: null, z: null },
              { x: null, y: null, z: null },
            ],
          },
          {
            name: "Penalty-area-right-top",
            id: "14",
            active: false,
            compAreaCoordsRel: [
              { x: 0.8425, y: 0.7975, z: 0 },
              { x: 1, y: 0.7975, z: 0 },
            ],
            videoCoordsRel: [
              { x: null, y: null, z: null },
              { x: null, y: null, z: null },
            ],
          },
          {
            name: "Penalty-area-right-bottom",
            id: "15",
            active: false,
            compAreaCoordsRel: [
              { x: 0.8425, y: 0.2025, z: 0 },
              { x: 1, y: 0.2025, z: 0 },
            ],
            videoCoordsRel: [
              { x: null, y: null, z: null },
              { x: null, y: null, z: null },
            ],
          },
          {
            name: "Penalty-area-right-main",
            id: "16",
            active: false,
            compAreaCoordsRel: [
              { x: 0.8425, y: 0.7975, z: 0 },
              { x: 0.8425, y: 0.2025, z: 0 },
            ],
            videoCoordsRel: [
              { x: null, y: null, z: null },
              { x: null, y: null, z: null },
            ],
          },
          {
            name: "Penalty-area-right-circle",
            id: "17",
            active: false,
            compAreaCoordsRel: [
              { x: 0.8425, y: 0.61, z: 0 },
              { x: 0.8175, y: 0.565, z: 0 },
              { x: 0.8075, y: 0.5, z: 0 },
              { x: 0.8175, y: 0.435, z: 0 },
              { x: 0.8425, y: 0.39, z: 0 },
            ],
            videoCoordsRel: [
              { x: null, y: null, z: null },
              { x: null, y: null, z: null },
            ],
          },
          {
            name: "Goal-area-left-top",
            id: "18",
            active: false,
            compAreaCoordsRel: [
              { x: 0, y: 0.635, z: 0 },
              { x: 0.05, y: 0.635, z: 0 },
            ],
            videoCoordsRel: [
              { x: null, y: null, z: null },
              { x: null, y: null, z: null },
            ],
          },
          {
            name: "Goal-area-left-bottom",
            id: "19",
            active: false,
            compAreaCoordsRel: [
              { x: 0, y: 0.365, z: 0 },
              { x: 0.05, y: 0.365, z: 0 },
            ],
            videoCoordsRel: [
              { x: null, y: null, z: null },
              { x: null, y: null, z: null },
            ],
          },
          {
            name: "Goal-area-left-main",
            id: "20",
            active: false,
            compAreaCoordsRel: [
              { x: 0.05, y: 0.635, z: 0 },
              { x: 0.05, y: 0.365, z: 0 },
            ],
            videoCoordsRel: [
              { x: null, y: null, z: null },
              { x: null, y: null, z: null },
            ],
          },
          {
            name: "Goal-area-right-top",
            id: "21",
            active: false,
            compAreaCoordsRel: [
              { x: 0.95, y: 0.635, z: 0 },
              { x: 1, y: 0.635, z: 0 },
            ],
            videoCoordsRel: [
              { x: null, y: null, z: null },
              { x: null, y: null, z: null },
            ],
          },
          {
            name: "Goal-area-right-bottom",
            id: "22",
            active: false,
            compAreaCoordsRel: [
              { x: 0.95, y: 0.365, z: 0 },
              { x: 1, y: 0.365, z: 0 },
            ],
            videoCoordsRel: [
              { x: null, y: null, z: null },
              { x: null, y: null, z: null },
            ],
          },
          {
            name: "Goal-area-right-main",
            id: "23",
            active: false,
            compAreaCoordsRel: [
              { x: 0.95, y: 0.635, z: 0 },
              { x: 0.95, y: 0.365, z: 0 },
            ],
            videoCoordsRel: [
              { x: null, y: null, z: null },
              { x: null, y: null, z: null },
            ],
          },
        ],
      },
      handball: {
        marker: [
          {
            name: "Corner-top-left",
            id: "1",
            active: false,
            compAreaCoordsRel: [{ x: 0, y: 1, z: 0 }],
            videoCoordsRel: [{ x: null, y: null, z: null }],
          },
          {
            name: "Corner-top-right",
            id: "2",
            active: false,
            compAreaCoordsRel: [{ x: 1, y: 1, z: 0 }],
            videoCoordsRel: [{ x: null, y: null, z: null }],
          },
          {
            name: "Corner-bottom-left",
            id: "3",
            active: false,
            compAreaCoordsRel: [{ x: 0, y: 0, z: 0 }],
            videoCoordsRel: [{ x: null, y: null, z: null }],
          },
          {
            name: "Corner-bottom-right",
            id: "4",
            active: false,
            compAreaCoordsRel: [{ x: 1, y: 0, z: 0 }],
            videoCoordsRel: [{ x: null, y: null, z: null }],
          },
          {
            name: "Midline-top",
            id: "5",
            active: false,
            compAreaCoordsRel: [{ x: 0.5, y: 1, z: 0 }],
            videoCoordsRel: [{ x: null, y: null, z: null }],
          },
          {
            name: "Midline-bottom",
            id: "6",
            active: false,
            compAreaCoordsRel: [{ x: 0.5, y: 0, z: 0 }],
            videoCoordsRel: [{ x: null, y: null, z: null }],
          },
          {
            name: "Centre-circle-top",
            id: "8",
            active: false,
            compAreaCoordsRel: [{ x: 0.5, y: 0.65, z: 0 }],
            videoCoordsRel: [{ x: null, y: null, z: null }],
          },
          {
            name: "Centre-circle-bottom",
            id: "9",
            active: false,
            compAreaCoordsRel: [{ x: 0.5, y: 0.35, z: 0 }],
            videoCoordsRel: [{ x: null, y: null, z: null }],
          },
          {
            name: "7-m-line-left",
            id: "10",
            active: false,
            compAreaCoordsRel: [{ x: 0.175, y: 0.5, z: 0 }],
            videoCoordsRel: [{ x: null, y: null, z: null }],
          },
          {
            name: "7-m-line-right",
            id: "11",
            active: false,
            compAreaCoordsRel: [{ x: 0.825, y: 0.5, z: 0 }],
            videoCoordsRel: [{ x: null, y: null, z: null }],
          },
          {
            name: "4-m-line-right",
            id: "12",
            active: false,
            compAreaCoordsRel: [{ x: 0.1, y: 0.5, z: 0 }],
            videoCoordsRel: [{ x: null, y: null, z: null }],
          },
          {
            name: "4-m-line-right",
            id: "13",
            active: false,
            compAreaCoordsRel: [{ x: 0.9, y: 0.5, z: 0 }],
            videoCoordsRel: [{ x: null, y: null, z: null }],
          },
          {
            name: "Goal-area-line-left-top",
            id: "14",
            active: false,
            compAreaCoordsRel: [{ x: 0, y: 0.875, z: 0 }],
            videoCoordsRel: [{ x: null, y: null, z: null }],
          },
          {
            name: "Goal-area-line-left-bottom",
            id: "15",
            active: false,
            compAreaCoordsRel: [{ x: 0, y: 0.125, z: 0 }],
            videoCoordsRel: [{ x: null, y: null, z: null }],
          },
          {
            name: "Goal-area-line-right-top",
            id: "16",
            active: false,
            compAreaCoordsRel: [{ x: 1, y: 0.875, z: 0 }],
            videoCoordsRel: [{ x: null, y: null, z: null }],
          },
          {
            name: "Goal-area-line-right-bottom",
            id: "17",
            active: false,
            compAreaCoordsRel: [{ x: 1, y: 0.125, z: 0 }],
            videoCoordsRel: [{ x: null, y: null, z: null }],
          },
          {
            name: "Free-throw-line-left-top",
            id: "18",
            active: false,
            compAreaCoordsRel: [{ x: 0.0775, y: 1, z: 0 }],
            videoCoordsRel: [{ x: null, y: null, z: null }],
          },
          {
            name: "Free-throw-line-left-bottom",
            id: "19",
            active: false,
            compAreaCoordsRel: [{ x: 0.0775, y: 0, z: 0 }],
            videoCoordsRel: [{ x: null, y: null, z: null }],
          },
          {
            name: "Free-throw-line-right-top",
            id: "20",
            active: false,
            compAreaCoordsRel: [{ x: 0.9225, y: 1, z: 0 }],
            videoCoordsRel: [{ x: null, y: null, z: null }],
          },
          {
            name: "Free-throw-line-right-bottom",
            id: "21",
            active: false,
            compAreaCoordsRel: [{ x: 0.9225, y: 0, z: 0 }],
            videoCoordsRel: [{ x: null, y: null, z: null }],
          },
        ],
        segment: [
          {
            name: "Sideline-top-left",
            id: "1",
            active: false,
            compAreaCoordsRel: [
              { x: 0, y: 1, z: 0 },
              { x: 0.5, y: 1, z: 0 },
            ],
            videoCoordsRel: [
              { x: null, y: null, z: null },
              { x: null, y: null, z: null },
            ],
          },
          {
            name: "Sideline-top-right",
            id: "2",
            active: false,
            compAreaCoordsRel: [
              { x: 0.5, y: 1, z: 0 },
              { x: 1, y: 1, z: 0 },
            ],
            videoCoordsRel: [
              { x: null, y: null, z: null },
              { x: null, y: null, z: null },
            ],
          },
          {
            name: "Sideline-bottom-left",
            id: "3",
            active: false,
            compAreaCoordsRel: [
              { x: 0, y: 0, z: 0 },
              { x: 0.5, y: 0, z: 0 },
            ],
            videoCoordsRel: [
              { x: null, y: null, z: null },
              { x: null, y: null, z: null },
            ],
          },
          {
            name: "Sideline-bottom-right",
            id: "4",
            active: false,
            compAreaCoordsRel: [
              { x: 0.5, y: 0, z: 0 },
              { x: 1, y: 0, z: 0 },
            ],
            videoCoordsRel: [
              { x: null, y: null, z: null },
              { x: null, y: null, z: null },
            ],
          },
          {
            name: "Sideline-left",
            id: "5",
            active: false,
            compAreaCoordsRel: [
              { x: 0, y: 1, z: 0 },
              { x: 0, y: 0, z: 0 },
            ],
            videoCoordsRel: [
              { x: null, y: null, z: null },
              { x: null, y: null, z: null },
            ],
          },
          {
            name: "Sideline-right",
            id: "6",
            active: false,
            compAreaCoordsRel: [
              { x: 1, y: 1, z: 0 },
              { x: 1, y: 0, z: 0 },
            ],
            videoCoordsRel: [
              { x: null, y: null, z: null },
              { x: null, y: null, z: null },
            ],
          },
          {
            name: "Midline-top",
            id: "7",
            active: false,
            compAreaCoordsRel: [
              { x: 0.5, y: 1, z: 0 },
              { x: 0.5, y: 0.65, z: 0 },
            ],
            videoCoordsRel: [
              { x: null, y: null, z: null },
              { x: null, y: null, z: null },
            ],
          },
          {
            name: "Midline-bottom",
            id: "8",
            active: false,
            compAreaCoordsRel: [
              { x: 0.5, y: 0.35, z: 0 },
              { x: 0.5, y: 0, z: 0 },
            ],
            videoCoordsRel: [
              { x: null, y: null, z: null },
              { x: null, y: null, z: null },
            ],
          },
          {
            name: "Centre-circle-left",
            id: "9",
            active: false,
            compAreaCoordsRel: [
              { x: 0.5, y: 0.65, z: 0 },
              { x: 0.447, y: 0.6061, z: 0 },
              { x: 0.425, y: 0.5, z: 0 },
              { x: 0.447, y: 0.3939, z: 0 },
              { x: 0.5, y: 0.35, z: 0 },
            ],
            videoCoordsRel: [
              { x: null, y: null, z: null },
              { x: null, y: null, z: null },
            ],
          },
          {
            name: "Centre-circle-right",
            id: "10",
            active: false,
            compAreaCoordsRel: [
              { x: 0.5, y: 0.65, z: 0 },
              { x: 0.553, y: 0.6061, z: 0 },
              { x: 0.575, y: 0.5, z: 0 },
              { x: 0.553, y: 0.3939, z: 0 },
              { x: 0.5, y: 0.35, z: 0 },
            ],
            videoCoordsRel: [
              { x: null, y: null, z: null },
              { x: null, y: null, z: null },
            ],
          },
          {
            name: "Goal-area-left-circle",
            id: "11",
            active: false,
            compAreaCoordsRel: [
              { x: 0, y: 0.875, z: 0 },
              { x: 0.106, y: 0.787, z: 0 },
              { x: 0.15, y: 0.575, z: 0 },
              { x: 0.15, y: 0.425, z: 0 },
              { x: 0.106, y: 0.213, z: 0 },
              { x: 0, y: 0.125, z: 0 },
            ],
            videoCoordsRel: [
              { x: null, y: null, z: null },
              { x: null, y: null, z: null },
            ],
          },
          {
            name: "Goal-area-right-circle",
            id: "12",
            active: false,
            compAreaCoordsRel: [
              { x: 1, y: 0.875, z: 0 },
              { x: 0.894, y: 0.787, z: 0 },
              { x: 0.85, y: 0.575, z: 0 },
              { x: 0.85, y: 0.425, z: 0 },
              { x: 0.894, y: 0.213, z: 0 },
              { x: 1, y: 0.125, z: 0 },
            ],
            videoCoordsRel: [
              { x: null, y: null, z: null },
              { x: null, y: null, z: null },
            ],
          },
          {
            name: "Free-throw-area-left-circle",
            id: "13",
            active: false,
            compAreaCoordsRel: [
              { x: 0.0775, y: 1, z: 0 },
              { x: 0.195, y: 0.8, z: 0 },
              { x: 0.225, y: 0.575, z: 0 },
              { x: 0.225, y: 0.425, z: 0 },
              { x: 0.195, y: 0.2, z: 0 },
              { x: 0.0775, y: 0, z: 0 },
            ],
            videoCoordsRel: [
              { x: null, y: null, z: null },
              { x: null, y: null, z: null },
            ],
          },
          {
            name: "Free-throw-area-right-circle",
            id: "14",
            active: false,
            compAreaCoordsRel: [
              { x: 0.9225, y: 1, z: 0 },
              { x: 0.805, y: 0.8, z: 0 },
              { x: 0.775, y: 0.575, z: 0 },
              { x: 0.775, y: 0.425, z: 0 },
              { x: 0.805, y: 0.2, z: 0 },
              { x: 0.9225, y: 0, z: 0 },
            ],
            videoCoordsRel: [
              { x: null, y: null, z: null },
              { x: null, y: null, z: null },
            ],
          },
        ],
      },
      basketball: {
        marker: [
          {
            name: "Corner-top-left",
            id: "1",
            active: false,
            compAreaCoordsRel: [{ x: 0, y: 1, z: 0 }],
            videoCoordsRel: [{ x: null, y: null, z: null }],
          },
          {
            name: "Corner-top-right",
            id: "2",
            active: false,
            compAreaCoordsRel: [{ x: 1, y: 1, z: 0 }],
            videoCoordsRel: [{ x: null, y: null, z: null }],
          },
          {
            name: "Corner-bottom-left",
            id: "3",
            active: false,
            compAreaCoordsRel: [{ x: 0, y: 0, z: 0 }],
            videoCoordsRel: [{ x: null, y: null, z: null }],
          },
          {
            name: "Corner-bottom-right",
            id: "4",
            active: false,
            compAreaCoordsRel: [{ x: 1, y: 0, z: 0 }],
            videoCoordsRel: [{ x: null, y: null, z: null }],
          },
          {
            name: "Midline-top",
            id: "5",
            active: false,
            compAreaCoordsRel: [{ x: 0.5, y: 1, z: 0 }],
            videoCoordsRel: [{ x: null, y: null, z: null }],
          },
          {
            name: "Midline-bottom",
            id: "6",
            active: false,
            compAreaCoordsRel: [{ x: 0.5, y: 0, z: 0 }],
            videoCoordsRel: [{ x: null, y: null, z: null }],
          },
          {
            name: "Centre-circle-top",
            id: "7",
            active: false,
            compAreaCoordsRel: [{ x: 0.5, y: 0.62, z: 0 }],
            videoCoordsRel: [{ x: null, y: null, z: null }],
          },
          {
            name: "Centre-circle-bottom",
            id: "8",
            active: false,
            compAreaCoordsRel: [{ x: 0.5, y: 0.38, z: 0 }],
            videoCoordsRel: [{ x: null, y: null, z: null }],
          },
          {
            name: "3-point-break-mark-top-left",
            id: "9",
            active: false,
            compAreaCoordsRel: [{ x: 0.29, y: 1, z: 0 }],
            videoCoordsRel: [{ x: null, y: null, z: null }],
          },
          {
            name: "3-point-break-mark-top-right",
            id: "10",
            active: false,
            compAreaCoordsRel: [{ x: 0.71, y: 1, z: 0 }],
            videoCoordsRel: [{ x: null, y: null, z: null }],
          },
          {
            name: "3-point-break-mark-bottom-left",
            id: "11",
            active: false,
            compAreaCoordsRel: [{ x: 0.29, y: 0, z: 0 }],
            videoCoordsRel: [{ x: null, y: null, z: null }],
          },
          {
            name: "3-point-break-mark-bottom-right",
            id: "12",
            active: false,
            compAreaCoordsRel: [{ x: 0.71, y: 0, z: 0 }],
            videoCoordsRel: [{ x: null, y: null, z: null }],
          },
          {
            name: "3-point-line-left-top-left",
            id: "13",
            active: false,
            compAreaCoordsRel: [{ x: 0, y: 0.94, z: 0 }],
            videoCoordsRel: [{ x: null, y: null, z: null }],
          },
          {
            name: "3-point-line-left-top-right",
            id: "14",
            active: false,
            compAreaCoordsRel: [{ x: 0.15, y: 0.94, z: 0 }],
            videoCoordsRel: [{ x: null, y: null, z: null }],
          },
          {
            name: "3-point-line-left-bottom-left",
            id: "15",
            active: false,
            compAreaCoordsRel: [{ x: 0, y: 0.06, z: 0 }],
            videoCoordsRel: [{ x: null, y: null, z: null }],
          },
          {
            name: "3-point-line-left-bottom-right",
            id: "16",
            active: false,
            compAreaCoordsRel: [{ x: 0.15, y: 0.06, z: 0 }],
            videoCoordsRel: [{ x: null, y: null, z: null }],
          },
          {
            name: "3-point-line-right-top-left",
            id: "17",
            active: false,
            compAreaCoordsRel: [{ x: 0.85, y: 0.94, z: 0 }],
            videoCoordsRel: [{ x: null, y: null, z: null }],
          },
          {
            name: "3-point-line-right-top-right",
            id: "18",
            active: false,
            compAreaCoordsRel: [{ x: 1, y: 0.94, z: 0 }],
            videoCoordsRel: [{ x: null, y: null, z: null }],
          },
          {
            name: "3-point-line-right-bottom-left",
            id: "19",
            active: false,
            compAreaCoordsRel: [{ x: 0.85, y: 0.06, z: 0 }],
            videoCoordsRel: [{ x: null, y: null, z: null }],
          },
          {
            name: "3-point-line-right-bottom-right",
            id: "20",
            active: false,
            compAreaCoordsRel: [{ x: 1, y: 0.06, z: 0 }],
            videoCoordsRel: [{ x: null, y: null, z: null }],
          },
          {
            name: "key-left-top-left",
            id: "21",
            active: false,
            compAreaCoordsRel: [{ x: 0, y: 0.66, z: 0 }],
            videoCoordsRel: [{ x: null, y: null, z: null }],
          },
          {
            name: "key-left-top-right",
            id: "22",
            active: false,
            compAreaCoordsRel: [{ x: 0.2025, y: 0.66, z: 0 }],
            videoCoordsRel: [{ x: null, y: null, z: null }],
          },
          {
            name: "key-left-bottom-left",
            id: "23",
            active: false,
            compAreaCoordsRel: [{ x: 0, y: 0.34, z: 0 }],
            videoCoordsRel: [{ x: null, y: null, z: null }],
          },
          {
            name: "key-left-bottom-right",
            id: "24",
            active: false,
            compAreaCoordsRel: [{ x: 0.2025, y: 0.34, z: 0 }],
            videoCoordsRel: [{ x: null, y: null, z: null }],
          },
          {
            name: "key-right-top-left",
            id: "25",
            active: false,
            compAreaCoordsRel: [{ x: 0.7975, y: 0.66, z: 0 }],
            videoCoordsRel: [{ x: null, y: null, z: null }],
          },
          {
            name: "key-right-top-right",
            id: "26",
            active: false,
            compAreaCoordsRel: [{ x: 1, y: 0.66, z: 0 }],
            videoCoordsRel: [{ x: null, y: null, z: null }],
          },
          {
            name: "key-right-bottom-left",
            id: "27",
            active: false,
            compAreaCoordsRel: [{ x: 0.7975, y: 0.34, z: 0 }],
            videoCoordsRel: [{ x: null, y: null, z: null }],
          },
          {
            name: "key-right-bottom-right",
            id: "28",
            active: false,
            compAreaCoordsRel: [{ x: 1, y: 0.34, z: 0 }],
            videoCoordsRel: [{ x: null, y: null, z: null }],
          },
        ],
        segment: [
          {
            name: "Sideline-top-left",
            id: "1",
            active: false,
            compAreaCoordsRel: [
              { x: 0, y: 1, z: 0 },
              { x: 0.5, y: 1, z: 0 },
            ],
            videoCoordsRel: [
              { x: null, y: null, z: null },
              { x: null, y: null, z: null },
            ],
          },
          {
            name: "Sideline-top-right",
            id: "2",
            active: false,
            compAreaCoordsRel: [
              { x: 0.5, y: 1, z: 0 },
              { x: 1, y: 1, z: 0 },
            ],
            videoCoordsRel: [
              { x: null, y: null, z: null },
              { x: null, y: null, z: null },
            ],
          },
          {
            name: "Sideline-bottom-left",
            id: "3",
            active: false,
            compAreaCoordsRel: [
              { x: 0, y: 0, z: 0 },
              { x: 0.5, y: 0, z: 0 },
            ],
            videoCoordsRel: [
              { x: null, y: null, z: null },
              { x: null, y: null, z: null },
            ],
          },
          {
            name: "Sideline-bottom-right",
            id: "4",
            active: false,
            compAreaCoordsRel: [
              { x: 0.5, y: 0, z: 0 },
              { x: 1, y: 0, z: 0 },
            ],
            videoCoordsRel: [
              { x: null, y: null, z: null },
              { x: null, y: null, z: null },
            ],
          },
          {
            name: "Sideline-left",
            id: "5",
            active: false,
            compAreaCoordsRel: [
              { x: 0, y: 1, z: 0 },
              { x: 0, y: 0, z: 0 },
            ],
            videoCoordsRel: [
              { x: null, y: null, z: null },
              { x: null, y: null, z: null },
            ],
          },
          {
            name: "Sideline-right",
            id: "6",
            active: false,
            compAreaCoordsRel: [
              { x: 1, y: 1, z: 0 },
              { x: 1, y: 0, z: 0 },
            ],
            videoCoordsRel: [
              { x: null, y: null, z: null },
              { x: null, y: null, z: null },
            ],
          },
          {
            name: "Midline-top",
            id: "7",
            active: false,
            compAreaCoordsRel: [
              { x: 0.5, y: 1, z: 0 },
              { x: 0.5, y: 0.62, z: 0 },
            ],
            videoCoordsRel: [
              { x: null, y: null, z: null },
              { x: null, y: null, z: null },
            ],
          },
          {
            name: "Midline-bottom",
            id: "8",
            active: false,
            compAreaCoordsRel: [
              { x: 0.5, y: 0.38, z: 0 },
              { x: 0.5, y: 0, z: 0 },
            ],
            videoCoordsRel: [
              { x: null, y: null, z: null },
              { x: null, y: null, z: null },
            ],
          },
          {
            name: "Centre-circle-left",
            id: "9",
            active: false,
            compAreaCoordsRel: [
              { x: 0.5, y: 0.62, z: 0 },
              { x: 0.455, y: 0.5761, z: 0 },
              { x: 0.4375, y: 0.5, z: 0 },
              { x: 0.455, y: 0.4239, z: 0 },
              { x: 0.5, y: 0.38, z: 0 },
            ],
            videoCoordsRel: [
              { x: null, y: null, z: null },
              { x: null, y: null, z: null },
            ],
          },
          {
            name: "Centre-circle-right",
            id: "10",
            active: false,
            compAreaCoordsRel: [
              { x: 0.5, y: 0.62, z: 0 },
              { x: 0.545, y: 0.5761, z: 0 },
              { x: 0.5625, y: 0.5, z: 0 },
              { x: 0.545, y: 0.4239, z: 0 },
              { x: 0.5, y: 0.38, z: 0 },
            ],
            videoCoordsRel: [
              { x: null, y: null, z: null },
              { x: null, y: null, z: null },
            ],
          },
          {
            name: "3-point-line-left-top",
            id: "11",
            active: false,
            compAreaCoordsRel: [
              { x: 0, y: 0.94, z: 0 },
              { x: 0.15, y: 0.94, z: 0 },
            ],
            videoCoordsRel: [
              { x: null, y: null, z: null },
              { x: null, y: null, z: null },
            ],
          },
          {
            name: "3-point-line-left-bottom",
            id: "12",
            active: false,
            compAreaCoordsRel: [
              { x: 0, y: 0.06, z: 0 },
              { x: 0.15, y: 0.06, z: 0 },
            ],
            videoCoordsRel: [
              { x: null, y: null, z: null },
              { x: null, y: null, z: null },
            ],
          },
          {
            name: "3-point-line-left-circle",
            id: "13",
            active: false,
            compAreaCoordsRel: [
              { x: 0.15, y: 0.94, z: 0 },
              { x: 0.2775, y: 0.72, z: 0 },
              { x: 0.3075, y: 0.5, z: 0 },
              { x: 0.2775, y: 0.28, z: 0 },
              { x: 0.15, y: 0.06, z: 0 },
            ],
            videoCoordsRel: [
              { x: null, y: null, z: null },
              { x: null, y: null, z: null },
            ],
          },
          {
            name: "3-point-line-right-top",
            id: "14",
            active: false,
            compAreaCoordsRel: [
              { x: 0.85, y: 0.94, z: 0 },
              { x: 1, y: 0.94, z: 0 },
            ],
            videoCoordsRel: [
              { x: null, y: null, z: null },
              { x: null, y: null, z: null },
            ],
          },
          {
            name: "3-point-line-right-bottom",
            id: "15",
            active: false,
            compAreaCoordsRel: [
              { x: 0.85, y: 0.06, z: 0 },
              { x: 1, y: 0.06, z: 0 },
            ],
            videoCoordsRel: [
              { x: null, y: null, z: null },
              { x: null, y: null, z: null },
            ],
          },
          {
            name: "3-point-line-right-circle",
            id: "16",
            active: false,
            compAreaCoordsRel: [
              { x: 0.85, y: 0.94, z: 0 },
              { x: 0.7225, y: 0.72, z: 0 },
              { x: 0.6925, y: 0.5, z: 0 },
              { x: 0.7225, y: 0.28, z: 0 },
              { x: 0.85, y: 0.06, z: 0 },
            ],
            videoCoordsRel: [
              { x: null, y: null, z: null },
              { x: null, y: null, z: null },
            ],
          },
          {
            name: "Key-left-top",
            id: "17",
            active: false,
            compAreaCoordsRel: [
              { x: 0, y: 0.66, z: 0 },
              { x: 0.2025, y: 0.66, z: 0 },
            ],
            videoCoordsRel: [
              { x: null, y: null, z: null },
              { x: null, y: null, z: null },
            ],
          },
          {
            name: "Key-left-bottom",
            id: "18",
            active: false,
            compAreaCoordsRel: [
              { x: 0, y: 0.34, z: 0 },
              { x: 0.2025, y: 0.34, z: 0 },
            ],
            videoCoordsRel: [
              { x: null, y: null, z: null },
              { x: null, y: null, z: null },
            ],
          },
          {
            name: "Key-left-right",
            id: "19",
            active: false,
            compAreaCoordsRel: [
              { x: 0.2025, y: 0.66, z: 0 },
              { x: 0.2025, y: 0.34, z: 0 },
            ],
            videoCoordsRel: [
              { x: null, y: null, z: null },
              { x: null, y: null, z: null },
            ],
          },
          {
            name: "Key-left-circle",
            id: "20",
            active: false,
            compAreaCoordsRel: [
              { x: 0.2025, y: 0.615, z: 0 },
              { x: 0.2525, y: 0.5575, z: 0 },
              { x: 0.2625, y: 0.5, z: 0 },
              { x: 0.2525, y: 0.4425, z: 0 },
              { x: 0.2025, y: 0.385, z: 0 },
            ],
            videoCoordsRel: [
              { x: null, y: null, z: null },
              { x: null, y: null, z: null },
            ],
          },
          {
            name: "Key-right-top",
            id: "21",
            active: false,
            compAreaCoordsRel: [
              { x: 0.7975, y: 0.66, z: 0 },
              { x: 1, y: 0.66, z: 0 },
            ],
            videoCoordsRel: [
              { x: null, y: null, z: null },
              { x: null, y: null, z: null },
            ],
          },
          {
            name: "Key-right-bottom",
            id: "22",
            active: false,
            compAreaCoordsRel: [
              { x: 0.7975, y: 0.34, z: 0 },
              { x: 1, y: 0.34, z: 0 },
            ],
            videoCoordsRel: [
              { x: null, y: null, z: null },
              { x: null, y: null, z: null },
            ],
          },
          {
            name: "Key-right-left",
            id: "23",
            active: false,
            compAreaCoordsRel: [
              { x: 0.7975, y: 0.66, z: 0 },
              { x: 0.7975, y: 0.34, z: 0 },
            ],
            videoCoordsRel: [
              { x: null, y: null, z: null },
              { x: null, y: null, z: null },
            ],
          },
          {
            name: "Key-right-circle",
            id: "24",
            active: false,
            compAreaCoordsRel: [
              { x: 0.7975, y: 0.615, z: 0 },
              { x: 0.7475, y: 0.5575, z: 0 },
              { x: 0.7375, y: 0.5, z: 0 },
              { x: 0.7475, y: 0.4425, z: 0 },
              { x: 0.7975, y: 0.385, z: 0 },
            ],
            videoCoordsRel: [
              { x: null, y: null, z: null },
              { x: null, y: null, z: null },
            ],
          },
        ],
      },
      climbing: {
        marker: [
          {
            name: "Corner-top-left",
            id: "1",
            active: false,
            compAreaCoordsRel: [{ x: 0, y: 1, z: 0 }],
            videoCoordsRel: [{ x: null, y: null, z: null }],
          },
          {
            name: "Corner-top-right",
            id: "2",
            active: false,
            compAreaCoordsRel: [{ x: 1, y: 1, z: 0 }],
            videoCoordsRel: [{ x: null, y: null, z: null }],
          },
          {
            name: "Corner-bottom-left",
            id: "3",
            active: false,
            compAreaCoordsRel: [{ x: 0, y: 0, z: 0 }],
            videoCoordsRel: [{ x: null, y: null, z: null }],
          },
          {
            name: "Corner-bottom-right",
            id: "4",
            active: false,
            compAreaCoordsRel: [{ x: 1, y: 0, z: 0 }],
            videoCoordsRel: [{ x: null, y: null, z: null }],
          },
        ],
        segment: [
          {
            name: "Border-top",
            id: "1",
            active: false,
            compAreaCoordsRel: [
              { x: 0, y: 1, z: 0 },
              { x: 1, y: 1, z: 0 },
            ],
            videoCoordsRel: [
              { x: null, y: null, z: null },
              { x: null, y: null, z: null },
            ],
          },
          {
            name: "Border-bottom",
            id: "2",
            active: false,
            compAreaCoordsRel: [
              { x: 0, y: 0, z: 0 },
              { x: 1, y: 0, z: 0 },
            ],
            videoCoordsRel: [
              { x: null, y: null, z: null },
              { x: null, y: null, z: null },
            ],
          },
          {
            name: "Border-left",
            id: "3",
            active: false,
            compAreaCoordsRel: [
              { x: 0, y: 0, z: 0 },
              { x: 0, y: 1, z: 0 },
            ],
            videoCoordsRel: [
              { x: null, y: null, z: null },
              { x: null, y: null, z: null },
            ],
          },
          {
            name: "Border-right",
            id: "4",
            active: false,
            compAreaCoordsRel: [
              { x: 1, y: 0, z: 0 },
              { x: 1, y: 1, z: 0 },
            ],
            videoCoordsRel: [
              { x: null, y: null, z: null },
              { x: null, y: null, z: null },
            ],
          },
        ],
      },
    };
    const currentTemplate = computed(() => {
      const templates = sportTemplates[calibrationSport.value] ?? sportTemplates.soccer;
      return calibrationAssetType.value === "marker" ? templates.marker : templates.segment;
    });

    const PALETTE = [
      // Tableau 20 (industry standard for categorical data viz)
      "#4E79A7",
      "#F28E2B",
      "#E15759",
      "#76B7B2",
      "#59A14F",
      "#EDC948",
      "#B07AA1",
      "#FF9DA7",
      "#9C755F",
      "#BAB0AC",
      "#A0CBE8",
      "#FFBE7D",
      "#FF9D9A",
      "#86BCB6",
      "#8CD17D",
      "#F1CE63",
      "#D4A6C8",
      "#FABFD2",
      "#D7B5A6",
      "#79706E",
      // ColorBrewer Set1 + Set2
      "#e41a1c",
      "#377eb8",
      "#4daf4a",
      "#984ea3",
      "#ff7f00",
      "#a65628",
      "#f781bf",
      "#66c2a5",
      "#fc8d62",
      "#8da0cb",
      "#e78ac3",
      "#a6d854",
      "#ffd92f",
      "#e5c494",
      // D3 category10 extras + ColorBrewer Dark2
      "#1b9e77",
      "#d95f02",
      "#7570b3",
      "#e7298a",
      "#66a61e",
      "#e6ab02",
      "#a6761d",
      "#393b79",
      "#637939",
      "#8c6d31",
      "#843c39",
      "#7b4173",
      "#5254a3",
      "#636363",
      "#f0027f",
      "#bf5b17",
      "#386cb0",
      "#beaed4",
      "#7fc97f",
      "#fdc086",
    ];
    const objectColorMap = computed(() => {
      const map = {};
      calibrationAssetObjects.value.forEach((obj, i) => {
        map[obj.id] = PALETTE[i % PALETTE.length];
      });
      return map;
    });

    // ----------------------------------------------------------------------------------------
    // Annotated frames
    //
    // Clicks per annotated frame: { [frame key]: { [object id]: [{x, y, z}, ...] } }, key = player time in whole ms;
    // UNKNOWN_FRAME for assets saved before times were recorded (docs/components/frontend/data-stores.md, Calibration frames).
    const UNKNOWN_FRAME = "unknown";
    const frameKey = (time) =>
      time === null || time === undefined ? UNKNOWN_FRAME : String(Math.round(time));
    const frameAnnotations = ref({});
    const activeFrameKey = ref(UNKNOWN_FRAME);

    const isPlaced = (points) =>
      Array.isArray(points) && points.some((p) => p && p.x !== null && p.y !== null);
    // the shape an unplaced object has: one null point per point of its pitch geometry
    const emptyCoords = (object) =>
      (object.compAreaCoordsRel?.length ? object.compAreaCoordsRel : [null]).map(() => ({
        x: null,
        y: null,
        z: null,
      }));
    const clonePoints = (points) => points.map((p) => ({ ...p }));

    // frames -> objects: the only writer of videoCoordsRel
    const applyFrameToObjects = () => {
      const frame = frameAnnotations.value[activeFrameKey.value] ?? {};
      calibrationAssetObjects.value.forEach((object) => {
        const points = frame[object.id];
        object.videoCoordsRel = isPlaced(points) ? clonePoints(points) : emptyCoords(object);
      });
    };
    const setActiveFrame = (key) => {
      if (activeFrameKey.value === key) return;
      // Scrubbing between two frames that carry no clicks leaves the objects as they are (already
      // empty), so playback doesn't rewrite every object on every frame.
      const touched = frameAnnotations.value[activeFrameKey.value] || frameAnnotations.value[key];
      activeFrameKey.value = key;
      if (touched) applyFrameToObjects();
    };
    // The frame being edited follows the player: what is shown over the video always belongs to the
    // frame on screen.
    watch(
      () => playerStore.currentTime,
      (time) => setActiveFrame(frameKey(time))
    );

    const writeFrame = (key, objects) => {
      const frames = { ...frameAnnotations.value };
      if (objects && Object.keys(objects).length) {
        frames[key] = objects;
      } else {
        delete frames[key];
      }
      frameAnnotations.value = frames;
    };

    // [{ key, time (ms, null when unknown), count }], in video order -- what the frame picker lists
    const annotatedFrames = computed(() =>
      Object.entries(frameAnnotations.value)
        .map(([key, objects]) => ({
          key,
          time: key === UNKNOWN_FRAME ? null : Number(key),
          count: Object.values(objects).filter(isPlaced).length,
        }))
        .filter((frame) => frame.count > 0)
        .sort((a, b) => (a.time ?? -1) - (b.time ?? -1))
    );
    // every click of every frame: what the homography is fitted on
    const placedPointCount = computed(() =>
      annotatedFrames.value.reduce((sum, frame) => sum + frame.count, 0)
    );
    // How many different objects are placed somewhere. This, not the number of clicks, is what the
    // minimum of 4 is about: a homography needs 4 points in general position, and the same marker
    // clicked on three frames is still one point on the pitch (it only averages out click noise).
    const placedObjectCount = computed(() => {
      const ids = new Set();
      Object.values(frameAnnotations.value).forEach((objects) =>
        Object.entries(objects).forEach(([id, points]) => {
          if (isPlaced(points)) ids.add(String(id));
        })
      );
      return ids.size;
    });
    const goToFrame = (key) => {
      if (key === UNKNOWN_FRAME) return;
      // setTargetTime is the one that actually seeks the <video> element (VideoPlayer.vue watches it)
      playerStore.setTargetTime(Number(key));
    };
    const deleteFrame = (key) => {
      writeFrame(key, null);
      applyFrameToObjects();
      isAssetEdited.value = true;
    };

    // One minimum for both calibration plugins. The plain DLT fit needs 4 points, the lens solver 6,
    // and which of the two runs is derived from the video's lens profile rather than picked -- so the
    // UI asks for the higher number throughout and the choice can never fall short. The backend keeps
    // its own, truthful minimum per plugin (4 / 6), which is what lets older 4-point assets still run.
    const MIN_PLACED_OBJECTS = 6;
    const allAssetObjectsValid = computed(() => placedObjectCount.value >= MIN_PLACED_OBJECTS);

    const isAddingCustomMarker = ref(false);

    const isAnyReferenceObjectActive = computed(() =>
      calibrationAssetObjects.value.some((object) => object.active)
    );

    const toggleObject = (event, id) => {
      event.stopPropagation();

      calibrationAssetObjects.value = calibrationAssetObjects.value.map((object) => ({
        ...object,
        active: object.id === id ? !object.active : false,
      }));
    };
    const addCustomMarker = () => {
      if (!isAddingCustomMarker.value) {
        isAddingCustomMarker.value = true;

        const customObjectCount = calibrationAssetObjects.value.filter((m) =>
          m.name.startsWith("Custom-object")
        ).length;
        const newObject = {
          name: `Custom-object-${customObjectCount + 1}`,
          id: calibrationAssetObjects.value.length + 1,
          active: false,
          compAreaCoordsRel: [{ x: null, y: null, z: null }],
          videoCoordsRel: [{ x: null, y: null, z: null }],
        };

        calibrationAssetObjects.value.push(newObject);
      }
    };
    const placeCustomMarker = (event) => {
      if (isAddingCustomMarker.value) {
        const lastObject = calibrationAssetObjects.value[calibrationAssetObjects.value.length - 1];
        if (lastObject) {
          lastObject.compAreaCoordsRel = [
            {
              x:
                (event.clientX -
                  (topViewStore.topViewSize.left +
                    ((1 - topViewStore.currentSport.widthRel) / 2) *
                      topViewStore.topViewSize.width)) /
                (topViewStore.topViewSize.width * topViewStore.currentSport.widthRel),
              y:
                1 -
                (event.clientY -
                  (topViewStore.topViewSize.top +
                    ((1 - topViewStore.currentSport.heightRel) / 2) *
                      topViewStore.topViewSize.height)) /
                  (topViewStore.topViewSize.height * topViewStore.currentSport.heightRel),
            },
          ];
        }

        isAddingCustomMarker.value = false;
      }
    };
    const deleteCustomMarker = (id) => {
      calibrationAssetObjects.value = calibrationAssetObjects.value.filter((m) => m.id !== id);
      // the object is gone from the pitch, so its clicks go with it -- on every frame
      const frames = {};
      Object.entries(frameAnnotations.value).forEach(([key, objects]) => {
        const rest = { ...objects };
        delete rest[id];
        if (Object.keys(rest).length) frames[key] = rest;
      });
      frameAnnotations.value = frames;
    };
    const placeCustomMarkerByCoords = (relX, relY) => {
      const lastObject = calibrationAssetObjects.value[calibrationAssetObjects.value.length - 1];
      if (lastObject) {
        lastObject.compAreaCoordsRel = [{ x: relX, y: relY, z: 0 }];
      }
      isAddingCustomMarker.value = false;
    };
    // Takes the object's click off the frame on screen; its clicks on other frames stay.
    const unmapObject = (id) => {
      const frame = frameAnnotations.value[activeFrameKey.value];
      if (!frame || !frame[id]) return;
      const rest = { ...frame };
      delete rest[id];
      writeFrame(activeFrameKey.value, rest);
      applyFrameToObjects();
      isAssetEdited.value = true;
    };

    const isAssetEdited = ref(false);

    const showVideoAsset = ref(false);
    const previousShowVideoAsset = ref(false);
    const hoveredVideoObject = ref(null);
    const filteredVideoObject = computed(() => {
      return calibrationAssetObjects.value.filter((object) =>
        object.videoCoordsRel.some((p) => p.x !== null && p.y !== null)
      );
    });

    // Places the active object on the frame the player is on, which becomes the frame being edited.
    const setVideoObject = (coords) => {
      const activeObject = calibrationAssetObjects.value.find((m) => m.active);
      if (!activeObject) return;

      const points = coords.map((p) => ({
        x: p.x ?? null,
        y: p.y ?? null,
        z: p.z ?? null,
      }));
      const key = frameKey(playerStore.currentTime);
      writeFrame(key, { ...(frameAnnotations.value[key] ?? {}), [activeObject.id]: points });
      activeFrameKey.value = key;
      applyFrameToObjects();
      isAssetEdited.value = true;
      activeObject.active = false;
    };

    const toggleVideoAsset = () => {
      showVideoAsset.value = !showVideoAsset.value;
    };

    const calibrationAssetsList = ref({});
    const calibrationAssetId = ref(null);
    const calibrationAssetSaveSuccess = ref(false);
    const calibrationAssetUpdateSuccess = ref(false);
    const calibrationAssetDeleteSuccess = ref(false);
    const createCalibrationAsset = ({ sport, objectType }) => {
      calibrationAssetType.value = objectType;
      topViewStore.onSportChange(sport);
      calibrationSport.value = topViewStore.currentSport.key;
      calibrationAssetObjects.value = JSON.parse(JSON.stringify(currentTemplate.value));
      frameAnnotations.value = {};
      activeFrameKey.value = frameKey(playerStore.currentTime);

      calibrationAssetId.value = null;
      calibrationMatrixPersisted.value = [];
    };
    const loadCalibrationAssetsList = async () => {
      try {
        const params = {};
        if (playerStore.videoId) {
          params.video_id = playerStore.videoId;
        }
        const res = await axios.get(`${config.API_LOCATION}/calibration_assets/list`, { params });
        if (res.data.status === "ok") {
          calibrationAssetsList.value = res.data.entries;
        }
      } catch (error) {
        console.error("Failed to list calibration assets:", error);
      }
    };
    // Picks which of an asset's calibrations is applied. Every run over an asset keeps its own
    // (backend: the Calibration model), the asset mirrors the active one -- which is what the
    // overlay, KPI computation and position data read. Results computed earlier keep the
    // calibration they were computed with, switching only affects what runs from now on.
    const activateCalibration = async (calibrationId) => {
      try {
        const res = await axios.post(`${config.API_LOCATION}/calibration/activate`, {
          id: calibrationId,
        });
        if (res.data.status !== "ok") {
          console.error("Failed to activate the calibration:", res.data);
          return false;
        }
        const entry = res.data.entry;
        calibrationAssetsList.value = Object.values(calibrationAssetsList.value).map((asset) =>
          asset.id === entry.id ? entry : asset
        );
        // the cached matrix wins over the asset's in calibrationMatrix -- drop it so the newly
        // activated one is picked up and the overlay is redrawn
        if (calibrationAssetId.value === entry.id) {
          calibrationMatrixPersisted.value = [];
        }
        return true;
      } catch (error) {
        console.error("Failed to activate the calibration:", error);
        return false;
      }
    };
    // The backend stores one row per object and annotated frame (plus one click-less row for an
    // object that was never placed), so loading splits them back into the pitch objects -- one per
    // name -- and the per-frame clicks.
    const readObjectData = (rows) => {
      const objects = [];
      const byName = new Map();
      const frames = {};
      (rows ?? []).forEach((row) => {
        let object = byName.get(row.name);
        if (!object) {
          object = {
            id: row.id,
            name: row.name,
            active: false,
            compAreaCoordsRel: row.compAreaCoordsRel,
            videoCoordsRel: emptyCoords(row),
          };
          byName.set(row.name, object);
          objects.push(object);
        }
        if (!isPlaced(row.videoCoordsRel)) return;
        const key = frameKey(row.time);
        frames[key] = { ...(frames[key] ?? {}), [object.id]: clonePoints(row.videoCoordsRel) };
      });
      calibrationAssetObjects.value = objects;
      frameAnnotations.value = frames;
      // show the frame the player is on; its clicks if it has some, an empty one to annotate if not
      activeFrameKey.value = frameKey(playerStore.currentTime);
      applyFrameToObjects();
    };
    // The payload of a save: the pitch objects spread back out over the frames they were clicked on.
    const writeObjectData = () =>
      calibrationAssetObjects.value.flatMap((object) => {
        const base = {
          name: object.name,
          active: false,
          compAreaCoordsRel: object.compAreaCoordsRel,
        };
        const rows = annotatedFrames.value
          .map((frame) => [frame, frameAnnotations.value[frame.key]?.[object.id]])
          .filter(([, points]) => isPlaced(points))
          .map(([frame, points]) => ({ ...base, time: frame.time, videoCoordsRel: points }));
        // an object nobody placed is still part of the asset (the custom markers above all)
        return rows.length ? rows : [{ ...base, time: null, videoCoordsRel: emptyCoords(object) }];
      });

    const loadCalibrationAsset = (id) => {
      const calibrationAsset = calibrationAssetsList.value.find((asset) => asset.id === id);
      if (calibrationAsset) {
        calibrationAssetType.value = calibrationAsset.object_type;
        topViewStore.onSportChange(calibrationAsset.sport);
        calibrationSport.value = topViewStore.currentSport.key;
        readObjectData(calibrationAsset.object_data);

        calibrationAssetId.value = id;
        calibrationMatrixPersisted.value = [];
      }
    };
    const saveCalibrationAsset = async (name, sport, objectType) => {
      if (isLoading.value || !name || !sport) return;
      isLoading.value = true;
      const params = {
        name: name,
        sport: sport,
        object_type: objectType,
        object_data: writeObjectData(),
        video_id: playerStore.videoId,
      };

      try {
        const res = await axios.post(`${config.API_LOCATION}/calibration_assets/create`, params);
        if (res.data.status === "ok") {
          calibrationAssetSaveSuccess.value = true;
          isAssetEdited.value = false;
          loadCalibrationAssetsList();
        }
      } finally {
        isLoading.value = false;
      }
    };
    const updateCalibrationAsset = async (name, sport, objectType) => {
      if (isLoading.value || !name || !sport) return;
      isLoading.value = true;
      const params = {
        id: calibrationAssetId.value,
        name: name,
        sport: sport,
        object_type: objectType,
        object_data: writeObjectData(),
        video_id: playerStore.videoId,
      };
      try {
        const res = await axios.post(`${config.API_LOCATION}/calibration_assets/update`, params);
        if (res.data.status === "ok") {
          calibrationAssetUpdateSuccess.value = true;
          isAssetEdited.value = false;
          loadCalibrationAssetsList();
        }
      } finally {
        isLoading.value = false;
      }
    };
    const deleteCalibrationAsset = async (id) => {
      if (isLoading.value || !id) return;
      isLoading.value = true;
      const params = { id };
      try {
        const res = await axios.post(`${config.API_LOCATION}/calibration_assets/delete`, params);
        if (res.data.status === "ok") {
          calibrationAssetDeleteSuccess.value = true;
          loadCalibrationAssetsList();
        }
      } finally {
        isLoading.value = false;
      }
    };

    const resetCalibrationAsset = () => {
      calibrationMode.value = false;
      calibrationAssetObjects.value = [];
      frameAnnotations.value = {};
      activeFrameKey.value = UNKNOWN_FRAME;
      calibrationAssetId.value = null;
      calibrationMatrixPersisted.value = [];
      isAssetEdited.value = false;
      showVideoAsset.value = false;
    };

    const identityMatrix = [
      [1, 0, 0],
      [0, 1, 0],
      [0, 0, 1],
    ];
    const calibrationMatrixPersisted = ref([]);
    const calibrationMatrix = computed(() => {
      if (
        Array.isArray(calibrationMatrixPersisted.value) &&
        calibrationMatrixPersisted.value.length > 0
      ) {
        return calibrationMatrixPersisted.value;
      }
      const asset = Object.values(calibrationAssetsList.value).find(
        (item) => item.id === calibrationAssetId.value
      );
      const m = asset?.homography_matrix;
      calibrationMatrixPersisted.value =
        JSON.stringify(m) === JSON.stringify(identityMatrix) ? null : m;
      if (!m) return null;
      return JSON.stringify(m) === JSON.stringify(identityMatrix) ? null : m;
    });
    const videoObject = computed(() => calibrationAssetObjects.value.map((m) => m.videoCoordsRel));

    // Everything projected through the calibration (homography + lens) is computed by the backend
    // (calibration_assets/overlay and calibration_assets/project); the store only keeps the results to render.
    // The key changes with the asset and with its homography (e.g. after a new DLT run).
    const calibrationKey = computed(() =>
      calibrationMatrix.value
        ? JSON.stringify([calibrationAssetId.value, calibrationMatrix.value])
        : null
    );

    // Points through the current asset's calibration, relative coordinates both ways; [x, y] or null (can't be
    // mapped) per point. direction: "video_to_pitch" or "pitch_to_video". Sent in chunks that keep each request
    // body (~45 bytes per point, < 1 MB per chunk) well under Django's 2.5 MB upload limit.
    const PROJECT_CHUNK_POINTS = 20000;
    const projectPoints = async (points, direction = "video_to_pitch") => {
      if (!calibrationAssetId.value || !points.length) return points.map(() => null);
      const projected = [];
      for (let start = 0; start < points.length; start += PROJECT_CHUNK_POINTS) {
        const res = await axios.post(`${config.API_LOCATION}/calibration_assets/project`, {
          id: calibrationAssetId.value,
          points: points.slice(start, start + PROJECT_CHUNK_POINTS),
          direction,
        });
        if (res.data.status !== "ok") {
          throw new Error(`calibration_assets/project: ${res.data.type ?? res.data.status}`);
        }
        projected.push(...res.data.points);
      }
      return projected;
    };

    // Projected pitch lines and markers, the main feedback on calibration quality; on whenever calibration mode is entered.
    const showPitchOverlay = ref(true);
    const togglePitchOverlay = () => {
      showPitchOverlay.value = !showPitchOverlay.value;
    };
    const calibrationOverlay = ref({ markings: [], objects: [] });
    const loadCalibrationOverlay = async () => {
      const key = calibrationKey.value;
      if (!key) {
        calibrationOverlay.value = { markings: [], objects: [] };
        return;
      }
      try {
        const res = await axios.get(`${config.API_LOCATION}/calibration_assets/overlay`, {
          params: { id: calibrationAssetId.value },
        });
        if (res.data.status === "ok" && key === calibrationKey.value) {
          calibrationOverlay.value = { markings: res.data.markings, objects: res.data.objects };
        }
      } catch (error) {
        console.error("Failed to load the calibration overlay:", error);
      }
    };
    watch(calibrationKey, loadCalibrationOverlay, { immediate: true });
    // [{name, points: [[x, y], ...]}] in relative video coordinates
    const pitchOverlay = computed(() => calibrationOverlay.value.markings);
    // per clicked object: where the calibration puts it in the video ([{x, y}, ...])
    const videoObjectReprojection = computed(() => {
      // matched by name, not by id: the ids of the objects in the store are the template's until the
      // asset has been saved and loaded back, while the names are the same on both sides
      const clicked = new Set(filteredVideoObject.value.map((o) => o.name));
      return calibrationOverlay.value.objects
        .filter((o) => clicked.has(o.name))
        .map((o) => o.points.filter((p) => p !== null).map(([x, y]) => ({ x, y })))
        .filter((points) => points.length);
    });

    // The clicked points on the pitch (top view) through the current calibration, following unsaved edits.
    const topViewObjectProjection = ref([]);
    let topViewProjectionTimer = null;
    let topViewProjectionRequest = 0;
    const updateTopViewObjectProjection = () => {
      clearTimeout(topViewProjectionTimer);
      topViewProjectionTimer = setTimeout(async () => {
        const request = ++topViewProjectionRequest;
        const lists = filteredVideoObject.value.map((o) =>
          o.videoCoordsRel.filter((p) => p.x !== null && p.y !== null)
        );
        if (!calibrationKey.value || !lists.length) {
          topViewObjectProjection.value = [];
          return;
        }
        try {
          const projected = await projectPoints(lists.flat().map((p) => [p.x, p.y]));
          if (request !== topViewProjectionRequest) return; // a newer request is underway
          let i = 0;
          topViewObjectProjection.value = lists.map((points) =>
            points
              .map(() => projected[i++])
              .filter((p) => p !== null)
              .map(([x, y]) => ({ x, y }))
          );
        } catch (error) {
          console.error("Failed to project the clicked points onto the pitch:", error);
        }
      }, 150);
    };
    watch([calibrationKey, filteredVideoObject], updateTopViewObjectProjection, {
      deep: true,
      immediate: true,
    });

    return {
      calibrationAssetObjects,
      currentTemplate,
      allAssetObjectsValid,
      filteredVideoObject,
      toggleObject,
      isAnyReferenceObjectActive,
      isAddingCustomMarker,
      addCustomMarker,
      placeCustomMarker,
      deleteCustomMarker,
      unmapObject,
      placeCustomMarkerByCoords,
      setVideoObject,
      showVideoAsset,
      previousShowVideoAsset,
      toggleVideoAsset,
      hoveredVideoObject,
      calibrationAssetsList,
      calibrationAssetId,
      createCalibrationAsset,
      loadCalibrationAsset,
      loadCalibrationAssetsList,
      activateCalibration,
      saveCalibrationAsset,
      updateCalibrationAsset,
      deleteCalibrationAsset,
      calibrationMatrix,
      calibrationMatrixPersisted,
      videoObject,
      topViewObjectProjection,
      videoObjectReprojection,
      calibrationKey,
      projectPoints,
      showPitchOverlay,
      togglePitchOverlay,
      calibrationOverlay,
      pitchOverlay,
      objectColorMap,
      calibrationMode,
      calibrationSport,
      resetCalibrationAsset,
      calibrationAssetSaveSuccess,
      calibrationAssetUpdateSuccess,
      calibrationAssetDeleteSuccess,
      annotatedFrames,
      activeFrameKey,
      placedPointCount,
      placedObjectCount,
      minPlacedObjects: MIN_PLACED_OBJECTS,
      goToFrame,
      deleteFrame,
      isAssetEdited,
      calibrationAssetType,
      setCalibrationAssetType,
    };
  },
  {
    persist: {
      pick: [
        "calibrationMode",
        "calibrationSport",
        "calibrationAssetType",
        "calibrationAssetObjects",
        "frameAnnotations",
        "activeFrameKey",
        "calibrationMatrixPersisted",
        "calibrationAssetId",
        "showPitchOverlay",
      ],
      storage: sessionStorage,
    },
  }
);
