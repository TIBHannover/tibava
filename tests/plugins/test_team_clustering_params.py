"""team_clustering parameters (backend/serializers/team_clustering.py): the API defaults, the UI's parameter set,
and the ReID model, which only the server chooses."""
import importlib.util
from pathlib import Path

from backend.serializers.object_tracker import REID_MODEL
from backend.serializers.team_clustering import TeamClusteringSeriaizer

# the shape the frontend sends (usePluginParams.js, its default values)
UI_PARAMS = {
    "clustering_algo": "KMEANS", "K": 2, "min_samples_per_track": 2, "max_samples_per_track": 15,
    "min_cluster_size": 3, "min_pixels": 12, "use_illumination_norm": False, "use_central_band": False,
    "use_torso_crop": False, "use_green_mask": False, "use_gray_mask": False, "two_channel": True,
    "use_pca": False, "pca_components": 16, "metric": "euclidean", "cluster_selection_epsilon": 0.5,
    "n_init": 10, "random_state": 42, "hist_h_bins": 16, "hist_s_bins": 4, "hist_v_bins": 4,
    "min_crop_w": 12, "min_crop_h": 24, "crop_size_x": 128, "crop_size_y": 256,
    "crop_x1_offset": 0, "crop_y1_offset": 0, "crop_x2_offset": 0, "crop_y2_offset": 0,
}


def validate(params):
    s = TeamClusteringSeriaizer(data=params)
    assert s.is_valid(), s.errors
    return s.validated_data


def errors(params):
    s = TeamClusteringSeriaizer(data=params)
    assert not s.is_valid()
    return s.errors


def test_api_defaults():
    """K=2 on the OSNet-AIN embeddings alone, taken from the tracker run when it stored them."""
    data = validate({})
    assert data["clustering_algo"] == "KMEANS" and data["K"] == 2 and data["num_teams"] == 2
    assert data["embedding_source"] == "tracker"
    assert data["embedding_only"] and not data["use_pca"]
    assert data["use_green_mask"] and data["use_gray_mask"] and data["use_illumination_norm"]
    assert (data["min_box_w"], data["min_box_h"]) == (16, 32)
    assert (data["min_crop_w"], data["min_crop_h"]) == (8, 16)
    assert data["min_samples_per_track"] == 2 and data["max_samples_per_track"] == 15 and data["n_init"] == 10
    assert data["keep_referees"] and data["skip_bystanders"]


def test_defaults_match_the_inference_plugin():
    """The serializer and team/clustering.py's DEFAULTS must stay equal (the plugin is loaded by path: its
    package imports Ray)."""
    path = Path(__file__).parents[2] / "inference_ray/src/inference_ray/plugins/team/clustering.py"
    spec = importlib.util.spec_from_file_location("team_clustering_defaults", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    data = validate({})
    data["clustering_method"] = data.pop("clustering_algo")
    for key, value in module.DEFAULTS.items():
        assert data[key] == value, key


def test_ui_parameters_are_kept():
    """Every value the frontend sends reaches the task unchanged."""
    data = validate(UI_PARAMS)
    for key, value in UI_PARAMS.items():
        assert data[key] == value, key


def test_keys_the_ui_does_not_send_come_from_the_defaults():
    data = validate(UI_PARAMS)
    assert data["num_teams"] == 2 and (data["min_box_w"], data["min_box_h"]) == (16, 32)
    assert data["embedding_only"]


def test_a_requested_reid_model_is_replaced_by_the_preset():
    """A request can't make the plugin load a file of its choice."""
    data = validate({"embedding_only": True, "reid_model": {"model_name": "x", "model_path": "/etc/passwd"}})
    assert data["reid_model"] == REID_MODEL


def test_k_means_needs_at_least_as_many_clusters_as_teams():
    """num_teams of the clusters become teams; with fewer clusters some teams would stay empty."""
    assert "num_teams" in errors({"K": 2, "num_teams": 3})


def test_hdbscan_ignores_k():
    """HDBSCAN finds its own number of clusters, so K can't contradict num_teams."""
    validate({"clustering_algo": "HDBSCAN", "K": 2, "num_teams": 3})


def test_deit_reid_preset_picks_its_model_and_crop_size():
    """The DeiT model was trained on 224x224 crops and runs with mixed precision."""
    data = validate({"reid_preset": "deit_l_sportsreid"})
    assert data["reid_model"] == {"model_name": "deit_l_16_ls", "model_path": "/models/reid/model_soup.deit_l.pth"}
    assert data["reid_amp"] and (data["crop_size_x"], data["crop_size_y"]) == (224, 224)


def test_osnet_reid_preset_keeps_the_requested_crop_size():
    data = validate({"reid_preset": "osnet_sportsmot", "crop_size_x": 64, "crop_size_y": 128})
    assert data["reid_model"]["model_path"] == "/models/reid/sports_model.pth.tar-60"
    assert not data["reid_amp"] and (data["crop_size_x"], data["crop_size_y"]) == (64, 128)


def test_reid_amp_from_the_request_wins_over_the_preset():
    assert not validate({"reid_preset": "deit_l_sportsreid", "reid_amp": False})["reid_amp"]


def test_unknown_reid_preset_is_rejected():
    assert "reid_preset" in errors({"reid_preset": "unknown"})


def test_embedding_source_is_tracker_or_crops():
    assert validate({"embedding_source": "crops"})["embedding_source"] == "crops"
    assert "embedding_source" in errors({"embedding_source": "reid"})
