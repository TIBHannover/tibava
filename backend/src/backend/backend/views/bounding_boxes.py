import os
import json
import logging
from functools import wraps
from django.conf import settings
from django.db import transaction
from django.views import View
from django.core.exceptions import ObjectDoesNotExist
from django.http import JsonResponse

from backend.models import PluginRunResult
from backend.permissions import writable
from data import (
    DataManager, 
    BboxesData, 
    BboxData,
    compute_bboxes_meta
)
from backend.utils.api import ApiView


logger = logging.getLogger(__name__)


def _compute_meta_data(bbd_data):
    """ Rebuild meta_data after bbox edits/deletes (entity scheme: ``data.compute_bboxes_meta``). """
    return json.dumps(compute_bboxes_meta(bbd_data))


class BoundingBoxesChange(ApiView):
    def post(self, request):
        data = request.data
        altered_bbx = None
        manager = None
        try:
            bbox_id = data.get("bbox_id")
            bytetrack_result_id = data.get("object_tracker_run_id")

            current_player_id = None; current_team_id = None
            new_player_id = None; new_team_id = None
            update_all_player_id = False; update_all_team_id = False
            
            if "player_id" in data: current_player_id = int(data.get("player_id"))
            if "team_id" in data: current_team_id = int(data.get("team_id"))
            if "new_player_id" in data: new_player_id = int(data.get("new_player_id"))
            if "new_team_id" in data: new_team_id = int(data.get("new_team_id"))
            if "update_all_player_id" in data:
                if data.get("update_all_player_id") in ['true', 'True', True]:
                    update_all_player_id = True
            if "update_all_team_id" in data:
                if data.get("update_all_team_id") in ['true', 'True', True]:
                    update_all_team_id = True   
  
            # possible update ops.
            CH = None
            if not update_all_player_id and bbox_id:
                CH='SINGLE_PLAYER_ID'
                if new_team_id is not None and not update_all_team_id:
                    CH='SINGLE_PLAYERTEAM_ID'
            if update_all_player_id and current_player_id is not None and new_player_id is not None:
                CH='BULK_PLAYER_ID'
                if current_team_id is not None and new_team_id is not None:
                    CH='BULK_PLAYERTEAM_ID'
            if (current_team_id is not None and new_team_id is not None) and (
                update_all_team_id and not new_player_id): 
                CH='BULK_TEAM'

            if not CH: return JsonResponse({"status": "error", "type": "missing_args"})
            else: logging.info(f'running {CH} update op. on bbox data...')
  
            # get the DB record and store the old data_id before changing anything.
            bytetrack_prr_db = writable(PluginRunResult, request.user).get(
                plugin_run_id=bytetrack_result_id
            )
            old_data_id = bytetrack_prr_db.data_id
            logging.info(f"Preparing to update data for {bytetrack_prr_db.id}... old data_id: {old_data_id}")

            manager = DataManager("/predictions/")

            # prepare the new data on the file system; if this fails, the DB is untouched
            with manager.load(old_data_id) as bboxes_data:
                bbd = bboxes_data.to_dict()
                bbd_data = json.loads(bbd["bboxes"])
                with manager.create_data("BboxesData") as altered_bbx:
                    if not update_all_player_id and bbox_id:
                        # --- single edit (1 frame); O(n) at worse
                        # bbox_id is "{frame_id}-{player_id}", derived on the fly rather than
                        # stored in the tracklet itself (frame_id is the dict key, player_id is bbx[0])
                        frame_id = str(bbox_id.split("-", 1)[0])  # only iterate through lists that are related to the frame
                        matched = False
                        for bbx in bbd_data.get(frame_id, []):
                            # mutate list
                            if f"{frame_id}-{bbx[0]}" == bbox_id:
                                bbx[0] = new_player_id
                                bbx[1] = new_team_id
                                matched = True
                                break
                        if not matched:
                            # bbox_id is not in this run's data (wrong run, or already changed): fail loudly
                            raise ValueError(
                                f"bbox_id '{bbox_id}' not found in plugin run {bytetrack_result_id}"
                            )
                    if update_all_player_id and current_player_id is not None and new_player_id is not None:
                        # --- bulk edit (all frames); iterates each entry O(n)
                        for _, bboxes in bbd_data.items():
                            for bbx in bboxes:
                                if bbx[0] == current_player_id:
                                    bbx[0] = new_player_id
                                    bbx[1] = new_team_id
                    # --- bulk team edit (all frames, no player_id changes)
                    if (current_team_id is not None and new_team_id is not None) and (
                        update_all_team_id and not new_player_id): # change team exclusively
                        for _, bboxes in bbd_data.items():
                            for bbx in bboxes:
                                if bbx[1] == current_team_id:
                                    bbx[1] = new_team_id
                    altered_bbx.bboxes = json.dumps(bbd_data)
                    altered_bbx.meta_data = _compute_meta_data(bbd_data)
            logging.info(f"Successfully created new temporary data with id: {altered_bbx.id}")
            # perform the database switch inside a transaction
            with transaction.atomic():
                # re-fetch the object inside the transaction to ensure it's not stale
                # and to lock the row (if using select_for_update)
                prr_to_update = PluginRunResult.objects.get(pk=bytetrack_prr_db.pk)
                prr_to_update.data_id = altered_bbx.id
                prr_to_update.save()
            # if the transaction was successful, clean up the old file
            manager.delete(old_data_id)
            # delete backend cache path of old data
            cache_path = os.path.join(settings.DATA_CACHE_ROOT, f"{bytetrack_prr_db.pk}.json")
            if os.path.exists(cache_path): os.remove(cache_path)
            logging.info(f"Successfully updated DB and deleted old data {old_data_id}.")
            return JsonResponse({"status": "ok", "entry": altered_bbx.to_dict()})
        except ObjectDoesNotExist:
            return JsonResponse({"status": "error", "type": "not_exist"})
        except Exception as e:
            logging.error(f"Failed to update bounding box data: {e}", exc_info=True)
            # if anything failed, delete the newly created (now orphaned) file
            if altered_bbx and altered_bbx.id:
                logging.warning(f"Rolling back: deleting temporary data {altered_bbx.id}")
                manager.delete(altered_bbx.id)
            # raise  # re-raise the exception so Django's error handling can take over
            return JsonResponse(
                {'status': 'error', 
                 'message': ''
                }, 
                status=500
            )

 
class BoundingBoxesReplace(ApiView):
    """Persists a client-computed full bboxes array (and its meta_data) as the new data of an object_tracker run,
    to bake a team_clustering merge into it. Why: docs/components/backend/api-and-logging.md (Bounding boxes)."""
    def post(self, request):
        data = request.data
        altered_bbx = None
        manager = None
        try:
            bytetrack_result_id = data.get("object_tracker_run_id")
            bboxes_raw = data.get("bboxes")
            if not bytetrack_result_id or bboxes_raw is None:
                return JsonResponse({"status": "error", "type": "missing_args"})

            bbd_data = json.loads(bboxes_raw) if isinstance(bboxes_raw, str) else bboxes_raw
            if not isinstance(bbd_data, dict) or not bbd_data:
                # Guard against a malformed/empty payload silently wiping out the run's data --
                # a legitimate replace always carries at least the frames it started from.
                raise ValueError("bboxes payload is empty or not a frame_time -> [...] dict")

            bytetrack_prr_db = writable(PluginRunResult, request.user).get(
                plugin_run_id=bytetrack_result_id
            )
            old_data_id = bytetrack_prr_db.data_id
            logging.info(
                f"Preparing to replace data for {bytetrack_prr_db.id}... old data_id: {old_data_id}"
            )

            manager = DataManager("/predictions/")
            with manager.create_data("BboxesData") as altered_bbx:
                altered_bbx.bboxes = json.dumps(bbd_data)
                altered_bbx.meta_data = _compute_meta_data(bbd_data)
            logging.info(f"Successfully created new temporary data with id: {altered_bbx.id}")

            with transaction.atomic():
                prr_to_update = PluginRunResult.objects.get(pk=bytetrack_prr_db.pk)
                prr_to_update.data_id = altered_bbx.id
                prr_to_update.save()

            manager.delete(old_data_id)
            cache_path = os.path.join(settings.DATA_CACHE_ROOT, f"{bytetrack_prr_db.pk}.json")
            if os.path.exists(cache_path): os.remove(cache_path)
            logging.info(f"Successfully updated DB and deleted old data {old_data_id}.")
            return JsonResponse({"status": "ok", "entry": altered_bbx.to_dict()})
        except ObjectDoesNotExist:
            return JsonResponse({"status": "error", "type": "not_exist"})
        except Exception as e:
            logging.error(f"Failed to replace bounding box data: {e}", exc_info=True)
            if manager and altered_bbx and altered_bbx.id:
                logging.warning(f"Rolling back: deleting temporary data {altered_bbx.id}")
                manager.delete(altered_bbx.id)
            return JsonResponse(
                {'status': 'error',
                 'message': ''
                },
                status=500
            )


class BoundingBoxesDelete(ApiView):
    def post(self, request):
        data = request.data
        altered_bbx = None
        manager = None
        try:
            bbox_id = data.get("bbox_id")
            bytetrack_result_id = data.get("object_tracker_run_id")
            player_id_to_delete = None; team_id_to_delete = None
            if "player_id" in data: player_id_to_delete = int(data.get("player_id"))
            if "team_id" in data: team_id_to_delete = int(data.get("team_id"))
            delete_all_player_id = False
            if "delete_all_player_id" in data:
                if data.get("delete_all_player_id") in ['true', 'True', True]:
                    delete_all_player_id = True
            delete_all_team_id = False
            if "delete_all_team_id" in data:
                if data.get("delete_all_team_id") in ['true', 'True', True]:
                    delete_all_team_id = True
  
            # possible update ops.
            CH = None
            if not delete_all_player_id and bbox_id:
                CH='SINGLE_FRAME_DEL'
            if delete_all_player_id and player_id_to_delete is not None:
                CH='ALL_PLAYER_DEL'
            if delete_all_team_id and team_id_to_delete is not None and not player_id_to_delete:
                CH='COMPLETE_TEAM_DEL'
            if not CH: return JsonResponse({"status": "error", "type": "missing_args"})
            else: logging.info(f'running {CH} delete op. on bbox data...')
  
            bytetrack_prr_db = writable(PluginRunResult, request.user).get(
                plugin_run_id=bytetrack_result_id
            )
            old_data_id = bytetrack_prr_db.data_id
            logging.info(f"Preparing to delete data for {bytetrack_prr_db.id}... old data_id: {old_data_id}")

            manager = DataManager("/predictions/")

            # NOTE: look for a more efficient solution;; right now recreates data entry by entry...
            with manager.load(old_data_id) as bboxes_data:
                bbd = bboxes_data.to_dict()
                bbd_data = json.loads(bbd["bboxes"])
                with manager.create_data("BboxesData") as altered_bbx:
                    if not delete_all_player_id and bbox_id:
                        # --- single delete (1 frame); O(n) at worse
                        # bbox_id is "{frame_id}-{player_id}", derived on the fly (see BoundingBoxesChange)
                        frame_id = str(bbox_id.split("-", 1)[0])  # only iterate through lists that are related to the frame
                        matched = False
                        for bbx_idx, bbx in enumerate(bbd_data.get(frame_id, [])):
                            # mutate list
                            if f"{frame_id}-{bbx[0]}" == bbox_id:
                                del bbd_data[frame_id][bbx_idx]
                                matched = True
                                break
                        if not matched:
                            raise ValueError(
                                f"bbox_id '{bbox_id}' not found in plugin run {bytetrack_result_id}"
                            )
                    if delete_all_player_id and player_id_to_delete is not None:
                        # --- bulk delete (all frames); iterates each entry O(n)
                        for frame_id, bboxes in bbd_data.items():
                            for bbx_id, bbx in enumerate(bboxes):
                                if bbx[0] == player_id_to_delete:
                                    del bbd_data[frame_id][bbx_id]
                    # --- bulk team edit (all frames, no player_id changes)
                    if delete_all_team_id and team_id_to_delete is not None and not player_id_to_delete: # delete team exclusively
                        for frame_id, bboxes in bbd_data.items():
                            for bbx_id, bbx in enumerate(bboxes):
                                if bbx[1] == team_id_to_delete:
                                    del bbd_data[frame_id][bbx_id]
                    altered_bbx.bboxes = json.dumps(bbd_data)
                    altered_bbx.meta_data = _compute_meta_data(bbd_data)
            logging.info(f"Successfully created new temporary data with id: {altered_bbx.id}")

            with transaction.atomic():
                prr_to_update = PluginRunResult.objects.get(pk=bytetrack_prr_db.pk)
                prr_to_update.data_id = altered_bbx.id
                prr_to_update.save()

            manager.delete(old_data_id)
            # delete backend cache path of old data
            cache_path = os.path.join(settings.DATA_CACHE_ROOT, f"{bytetrack_prr_db.pk}.json")
            if os.path.exists(cache_path): os.remove(cache_path)
            logging.info(f"Successfully updated DB and deleted old data {old_data_id}.")
            return JsonResponse({"status": "ok", "entry": altered_bbx.to_dict()})
        except ObjectDoesNotExist:
            return JsonResponse({"status": "error", "type": "not_exist"})
        except Exception as e:
            logging.error(f"Failed to delete bounding box data: {e}", exc_info=True)
            if altered_bbx and altered_bbx.id:
                logging.warning(f"Rolling back: deleting temporary data {altered_bbx.id}")
                manager.delete(altered_bbx.id)

            # raise
            return JsonResponse(
                {'status': 'error', 
                 'message': ''
                }, 
                status=500
            )