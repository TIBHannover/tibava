import logging
import json
from django.contrib import auth
from django.contrib.auth import update_session_auth_hash
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.db import transaction
from django.http import JsonResponse
from django.views import View
from django.views.decorators.http import require_http_methods
from django.views.decorators.csrf import ensure_csrf_cookie

from backend.permissions import can_write_all as is_admin

from backend.models import (
    SportVidUser,
    Video,
    TrackingData,
    PluginRun,
    PluginRunResult,
    Timeline,
    Annotation,
    AnnotationCategory,
    Shortcut,
    AnnotationShortcut,
    CalibrationAssets,
)
from backend.utils.api import ApiView, api_function


logger = logging.getLogger(__name__)


"""
def get_csrf_token(request):
    token = get_token(request)
    return JsonResponse({"token": token})
"""

@ensure_csrf_cookie
def get_csrf_token(request):
    return JsonResponse({"status": "ok"})


class UserGet(ApiView):
    legacy_errors = False  # answered "not logged in" with 401 already

    def post(self, request):
        logger.debug(
            "user.is_authenticated=%s session_key=%s sessionid=%s",
            request.user.is_authenticated,
            request.session.session_key,
            request.COOKIES.get("sessionid"),
        )
        
        try:
            user = request.user
            return JsonResponse(
                {
                    "status": "ok",
                    "data": {
                        "id": user.id,
                        "username": user.get_username(),
                        "email": user.email,
                        "role": user.role,
                        "max_storage_size": user.max_storage_size,
                        "used_storage_size": user.used_storage_size,
                        "max_video_size": user.max_video_size,
                        "max_file_size": user.max_file_size,
                        "date_joined": user.date_joined,
                        "dashboard_layout": user.dashboard_layout,
                        "video_view_mode": user.video_view_mode,
                        "experience_mode": user.experience_mode
                    },
                }
            )
        except Exception:
            logger.exception('Failed to get user info')
            return JsonResponse({"status": "error"})


@require_http_methods(["POST"])
@api_function(public=True)
def login(request):
    data = request.data

    if "name" not in data["params"]:
        logger.warning('Name not supplied for login')
        return JsonResponse({"status": "error", "type": "missing_values", "message": "Name missing"})

    if "password" not in data["params"]:
        logger.warning('Password not supplied for login')
        return JsonResponse({"status": "error", "type": "missing_values", "message": "Password missing"})

    username = data["params"]["name"]
    password = data["params"]["password"]

    if username == "" or password == "":
        return JsonResponse({"status": "error", "type": "missing_values", "message": "Value empty"})

    user = auth.authenticate(username=username, password=password)
    if user is not None:
        auth.login(request, user)
        return JsonResponse(
            {
                "status": "ok",
                "data": {
                    "id": user.id,
                    "username": user.get_username(),
                    "email": user.email,
                    "role": user.role,
                    "max_storage_size": user.max_storage_size,
                    "used_storage_size": user.used_storage_size,
                    "max_video_size": user.max_video_size,
                    "max_file_size": user.max_file_size,
                    "date_joined": user.date_joined,
                    "dashboard_layout": user.dashboard_layout,
                    "video_view_mode": user.video_view_mode,
                    "experience_mode": user.experience_mode
                },
            }
        )

    # authenticate() rejects inactive accounts. Tell the user their account still awaits
    # approval, but only with the right password, so this reveals nothing to others.
    pending = SportVidUser.objects.filter(username=username, is_active=False).first()
    if pending is not None and pending.check_password(password):
        return JsonResponse({"status": "error", "type": "not_approved",
                             "message": "Account awaiting approval by an administrator"})

    return JsonResponse({"status": "error", "type": "invalid_credentials", "message": "Invalid login credentials"})


@require_http_methods(["POST"])
@api_function(public=True)
def register(request):
    data = request.data

    if "name" not in data["params"]:
        logger.warning('Name not supplied for registration')
        return JsonResponse({"status": "error", "type": "missing_values", "message": "Name missing"})

    if "password" not in data["params"]:
        logger.warning('Password not supplied for registration')
        return JsonResponse({"status": "error", "type": "missing_values", "message": "Password missing"})

    if "email" not in data["params"]:
        logger.warning('EMail not supplied for registration')
        return JsonResponse({"status": "error", "type": "missing_values", "message": "E-Mail missing"})

    username = data["params"]["name"]
    password = data["params"]["password"]
    email = data["params"]["email"]

    if username == "" or password == "" or email == "":
        logger.warning("An input is missing for registration.")
        return JsonResponse({"status": "error", "type": "missing_values", "message": "Input empty"})

    if auth.get_user_model().objects.filter(username=username).count() > 0:
        logger.warning("User already exists. Abort.")
        return JsonResponse({"status": "error", "type": "user_exists", "message": "User already exists"})

    experience_mode = data["params"].get("experience_mode", "complex")
    if experience_mode not in ("simple", "complex"):
        experience_mode = "complex"

    try:
        validate_password(password, user=SportVidUser(username=username, email=email))
    except ValidationError as e:
        return JsonResponse({"status": "error", "type": "weak_password", "message": " ".join(e.messages)})

    # New accounts wait for an admin to activate them (admin panel, "active" switch).
    user = auth.get_user_model().objects.create_user(username, email, password)
    user.is_active = False
    user.experience_mode = experience_mode
    user.save()
    logger.info("New user registered, awaiting approval")
    return JsonResponse({"status": "ok", "pending_approval": True})


@require_http_methods(["POST"])
@api_function(legacy_errors=False)  # answered "not logged in" with 401 already
def user_update(request):
    data = request.data

    params = data.get("params", {})
    update_type = params.get("update_type", "user")

    try:
        with transaction.atomic():
            if update_type == "user":
                user = request.user
                email = params.get("email", None)
                pwd_current = params.get("password_current", "")
                pwd_new = params.get("password_new", "")

                updated = False
                pwd_changed = False
                if email is not None and email != user.email:
                    user.email = email
                    updated = True

                if pwd_current or pwd_new:
                    if not pwd_current or not pwd_new:
                        return JsonResponse({"status": "error", "type": "missing_values", "message": "Both current and new passwords are required"})
                    if not user.check_password(pwd_current):
                        return JsonResponse({"status": "error", "type": "invalid_password", "message": "Invalid current password"})
                    try:
                        validate_password(pwd_new, user=user)
                    except ValidationError as e:
                        return JsonResponse({"status": "error", "type": "weak_password", "message": " ".join(e.messages)})
                    user.set_password(pwd_new)
                    pwd_changed = True
                    updated = True

                if updated:
                    user.save()
                    if pwd_changed:
                        try:
                            update_session_auth_hash(request, user)
                        except Exception:
                            logger.exception("Failed to update session auth hash after password change")

                return JsonResponse({"status": "ok"})

            elif update_type == "dashboard_layout":
                user = request.user
                dashboard_layout = params.get("dashboard_layout")
                if not isinstance(dashboard_layout, dict):
                    return JsonResponse({"status": "error", "type": "wrong_value", "message": "Invalid dashboard layout"})

                user.dashboard_layout = dashboard_layout
                user.save()

                return JsonResponse({"status": "ok"})

            elif update_type == "video_view_mode":
                user = request.user
                video_view_mode = params.get("video_view_mode")
                if video_view_mode not in ("grid", "list"):
                    return JsonResponse({"status": "error", "type": "wrong_value", "message": "Invalid video view mode"})

                user.video_view_mode = video_view_mode
                user.save()

                return JsonResponse({"status": "ok"})

            elif update_type == "experience_mode":
                user = request.user
                experience_mode = params.get("experience_mode")
                if experience_mode not in ("simple", "complex"):
                    return JsonResponse({"status": "error", "type": "wrong_value", "message": "Invalid experience mode"})

                user.experience_mode = experience_mode
                user.save()

                return JsonResponse({"status": "ok"})

            elif update_type == "admin":
                if not is_admin(request.user):
                    return JsonResponse({"status": "error", "type": "not_authorized", "error": "not_authorized"}, status=403)
                user_id = params.get("id")
                if not user_id:
                    return JsonResponse({"status": "error", "type": "missing_values", "message": "User ID missing for admin update"})

                try:
                    user = SportVidUser.objects.get(id=user_id)
                except SportVidUser.DoesNotExist:
                    return JsonResponse({"status": "error", "type": "not_exist", "message": "User not found"})

                fields_to_update = ["email", "role", "max_storage_size", "max_video_size", "max_file_size", "is_active"]
                updated = False

                if "is_active" in params:
                    if not isinstance(params["is_active"], bool):
                        return JsonResponse({"status": "error", "type": "wrong_value", "message": "is_active must be true or false"})
                    if user.id == request.user.id and not params["is_active"]:
                        return JsonResponse({"status": "error", "type": "wrong_value", "message": "Admins cannot deactivate themselves"})

                for field in fields_to_update:
                    if field in params:
                        setattr(user, field, params[field])
                        updated = True

                if updated:
                    user.save()

                # the full user, so the admin table keeps every column (date_joined, is_active, ...)
                return JsonResponse({"status": "ok", "data": user.to_dict()})

            else:
                return JsonResponse({"status": "error", "type": "wrong_value", "message": "Invalid update type"})
        

    except Exception:
        logger.exception("Failed to update user")
        return JsonResponse({"status": "error"})


@require_http_methods(["POST"])
@api_function(legacy_errors=False)  # answered "not logged in" with 401 already
def user_delete(request):
    data = request.data

    params = data.get("params", {})
    update_type = params.get("update_type", "user")

    if update_type == "admin":
        if not is_admin(request.user):
            return JsonResponse({"status": "error", "type": "not_authorized", "error": "not_authorized"}, status=403)
        user_id = params.get("id", None)

        if user_id == request.user.id:
            logger.warning("Admins cannot delete themselves via admin panel")
            return JsonResponse({"status": "error", "type": "wrong_value", "message": "Admins cannot delete themselves"})

        try:
            user = SportVidUser.objects.get(id=user_id)
        except SportVidUser.DoesNotExist:
            return JsonResponse({"status": "error", "type": "not_exist", "message": "User not found"})
    
    else: 
        password = params.get("password", "")
        if password == "":
            logger.warning("Password not supplied for user_delete")
            return JsonResponse({"status": "error", "type": "missing_values", "message": "Password missing"})

        user = request.user
        if not user.check_password(password):
            logger.warning("Invalid password supplied for user_delete")
            return JsonResponse({"status": "error", "type": "invalid_password", "message": "Invalid password"})

    try:
        with transaction.atomic():
            uid = user.id
            username = user.username

            # 1) explicitly delete plugin run results for user's videos
            try:
                prrs = PluginRunResult.objects.filter(plugin_run__video__owner=user)
                for prr in prrs:
                    try:
                        prr.delete()
                    except Exception:
                        logger.exception(f"Failed deleting PluginRunResult {prr.id}")
            except Exception:
                logger.exception("Failed to enumerate PluginRunResults for user_delete")

            # 2) delete plugin runs
            try:
                PluginRun.objects.filter(video__owner=user).delete()
            except Exception:
                logger.exception("Failed to delete PluginRuns for user_delete")

            # 3) delete timelines (and related timeline segments/annotations)
            try:
                Timeline.objects.filter(video__owner=user).delete()
            except Exception:
                logger.exception("Failed to delete Timelines for user_delete")

            # 4) delete annotations, categories, shortcuts and calibration assets
            try:
                Annotation.objects.filter(owner=user).delete()
                AnnotationCategory.objects.filter(owner=user).delete()
                Shortcut.objects.filter(owner=user).delete()
                AnnotationShortcut.objects.filter(annotation__owner=user).delete()
                AnnotationShortcut.objects.filter(shortcut__owner=user).delete()
                CalibrationAssets.objects.filter(owner=user).delete()
            except Exception:
                logger.exception("Failed to delete annotation-related objects for user_delete")

            # 5) delete tracking data (post_delete will remove files)
            try:
                TrackingData.objects.filter(owner=user).delete()
            except Exception:
                logger.exception("Failed to delete TrackingData for user_delete")

            # 6) delete videos (this will cascade and trigger post_delete for files)
            try:
                Video.objects.filter(owner=user).delete()
            except Exception:
                logger.exception("Failed to delete Videos for user_delete")

            # 7) finally delete user and log out
            user.delete()
            if update_type == "user":
                auth.logout(request)

        logger.info(f"User {username} (id={uid}) deleted")
        return JsonResponse({"status": "ok"})
    except Exception:
        logger.exception("Failed to delete user")
        return JsonResponse({"status": "error"})


@require_http_methods(["POST"])
@api_function(public=True)  # logging out without a session is fine
def logout(request):
    auth.logout(request)
    return JsonResponse({"status": "ok"})


@require_http_methods(["GET"])
@api_function()
def user_list(request):
    if not is_admin(request.user):
        return JsonResponse({"status": "error", "type": "not_authorized", "error": "not_authorized"})
    users = SportVidUser.objects.all()
    data = [u.to_dict() for u in users]
    return JsonResponse({"status": "ok", "data": data})
