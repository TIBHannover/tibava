import logging
from django.http import JsonResponse

from backend.models import AnnotationCategory, Video
from backend.permissions import writable
from backend.utils.api import ApiView


logger = logging.getLogger(__name__)


class AnnoatationCategoryCreate(ApiView):
    def post(self, request):
        try:
            data = request.data

            if "name" not in data:
                return JsonResponse({"status": "error", "type": "missing_values"})

            try:
                query_args = {"name": data.get("name"), "owner": request.user}
                if "video_id" in data:
                    query_args["video__id"] = data.get("video_id")
                annotation_category_db = AnnotationCategory.objects.get(**query_args)
            except AnnotationCategory.DoesNotExist:
                create_args = {"name": data.get("name"), "owner": request.user}
                if "color" in data:
                    create_args["color"] = data.get("color")
                if "video_id" in data:
                    try:
                        video_db = writable(Video, request.user).get(id=data.get("video_id"))
                    except Video.DoesNotExist:
                        return JsonResponse({"status": "error", "type": "not_exist"})
                    create_args["video"] = video_db

                annotation_category_db = AnnotationCategory.objects.create(**create_args)
            return JsonResponse({"status": "ok", "entry": annotation_category_db.to_dict()})
        except Exception:
            logger.exception('Failed to create AnnotationCategory')
            return JsonResponse({"status": "error"})


class AnnoatationCategoryList(ApiView):
    def get(self, request):
        try:

            query_args = {}

            query_args["owner"] = request.user

            if "video_id" in request.GET:
                query_args["video__id"] = request.GET.get("video_id")

            query_results = AnnotationCategory.objects.filter(**query_args)

            entries = []
            for annotation_category in query_results:
                entries.append(annotation_category.to_dict())
            return JsonResponse({"status": "ok", "entries": entries})
        except Exception:
            logger.exception('Failed to list AnnotationCategory')
            return JsonResponse({"status": "error"})
