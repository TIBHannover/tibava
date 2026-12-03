import os
import json
import logging
from django.http import JsonResponse
from django.conf import settings

from backend.models import PluginRunResult, Video, PluginRun
from backend.permissions import readable
from data import DataManager
from backend.utils.api import ApiView, query_flag


logger = logging.getLogger(__name__)


class PluginRunResultList(ApiView):
    def get(self, request):

        data_manager = DataManager("/predictions/")
        try:
            query_dict = {}
            video_id = request.GET.get("video_id")
            if video_id:
                try: video_db = readable(Video, request.user).get(id=video_id)
                except Video.DoesNotExist: return JsonResponse({"status": "error", "type": "not_exist"})

                query_dict["plugin_run__video"] = video_db

            plugin_run_id = request.GET.get("plugin_run_id")
            if plugin_run_id:
                try:
                    plugin_run_db = readable(PluginRun, request.user).get(id=plugin_run_id)
                except PluginRun.DoesNotExist: return JsonResponse({"status": "error", "type": "not_exist"})
                query_dict["plugin_run"] = plugin_run_db

            analyzes = readable(PluginRunResult, request.user).filter(**query_dict).select_related("plugin_run")

            add_results = query_flag(request, "add_results", default=True)
            # exclude_types[] (type names, e.g. "KPI") makes this a light listing: the listed types
            # are left out and the others come without data. The analysis view loads data per
            # run on demand (stores/plugin_run_result.js forPluginRunWithData).
            exclude_types = request.GET.getlist("exclude_types[]")
            if add_results:
                entries = []
                for x in analyzes:
                    if exclude_types:
                        if PluginRunResult.TYPE.get(x.type) not in exclude_types:
                            entries.append({**x.to_dict()})
                        continue
                    cache_path = os.path.join(settings.DATA_CACHE_ROOT, f"{x.id}.json")
                    cached = False
                    try:
                        if os.path.exists(cache_path):
                            with open(cache_path, "r") as f:
                                entries.append(json.load(f))
                                cached = True
                    except Exception as e: logger.exception(f"Cache couldn't read {e}")
                    if cached: continue

                    data = data_manager.load(x.data_id)
                    if data is None:
                        entries.append({**x.to_dict()})
                        continue

                    with data:
                        result_dict = {**x.to_dict(), "data": data.to_dict()}
                        try:
                            with open(cache_path, "w") as f:
                                json.dump(result_dict, f)
                        except Exception as e: logger.exception(f"Cache couldn't write {e}")
                        entries.append(result_dict)
            else:
                entries = [x.to_dict() for x in analyzes]
            return JsonResponse({"status": "ok", "entries": entries})
        except Exception:
            logger.exception("Failed to list plugin run results")
            return JsonResponse({"status": "error"})
