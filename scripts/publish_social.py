#!/usr/bin/env python3
"""Publish VYROX Shorts to YouTube and Facebook Reels using official APIs.

Secrets are stored in the Windows Credential Manager via keyring, except the
Google OAuth client file/token which live in the ignored local secrets folder.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path
from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[1]
SECRETS = ROOT / "secrets"
YOUTUBE_CLIENT = SECRETS / "youtube-client-secrets.json"
YOUTUBE_TOKEN = SECRETS / "youtube-token.json"
KEYRING_SERVICE = "VYROX-Social-Publisher"
PAGE_TOKEN_USER = "facebook-page-access-token"
GRAPH_VERSION = "v27.0"
YOUTUBE_SCOPES = [
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube.readonly",
]


class PublishError(RuntimeError):
    pass


def load_keyring():
    try:
        import keyring
        return keyring
    except ImportError:
        raise PublishError("Missing keyring package. Run setup-social-publishing.ps1 first.") from None


def _facebook_graph_get(path: str, params: dict[str, str], timeout: int = 45) -> dict[str, Any]:
    try:
        import requests
    except ImportError:
        raise PublishError("requests package is missing. Run setup-social-publishing.ps1.") from None
    response = requests.get(
        f"https://graph.facebook.com/{GRAPH_VERSION}/{path}",
        params=params,
        headers={"Accept": "application/json", "User-Agent": "VYROX-Social-Publisher/1.0"},
        timeout=timeout,
    )
    try:
        payload = response.json()
    except Exception:
        raise PublishError(f"Meta Graph API returned non-JSON HTTP {response.status_code}.") from None
    if not response.ok:
        error = payload.get("error") or {}
        raise PublishError(
            f"Meta Graph API request failed (HTTP {response.status_code}, "
            f"code {error.get('code', 'unknown')}): {str(error.get('message') or 'request rejected')[:300]}"
        )
    return payload



def _verify_meta_app_identity(app_id: str, app_secret: str, user_token: str) -> None:
    """Reject an App ID/secret/token combination that does not identify one Meta app."""
    if not app_id or not app_id.isdigit():
        raise PublishError("Meta App ID must contain digits only.")
    if not app_secret or not user_token:
        raise PublishError("Meta App Secret and USER token are required.")

    payload = _facebook_graph_get(
        "debug_token",
        {
            "input_token": user_token,
            "access_token": f"{app_id}|{app_secret}",
        },
        timeout=30,
    )
    data = payload.get("data") or {}
    if data.get("is_valid") is not True:
        raise PublishError(
            "META_USER_TOKEN_INVALID: Meta rejected the supplied USER token. "
            "No stored credentials were changed."
        )

    actual_app_id = str(data.get("app_id") or "")
    if actual_app_id != app_id:
        raise PublishError(
            "APP_ID_MISMATCH: The USER token belongs to a different Meta app. "
            "Check that Graph API Explorer and the entered App ID use the same app. "
            "No stored credentials were changed."
        )



def _validate_page_token(page_id: str, token: str) -> str:
    if not token or any(ch.isspace() for ch in token):
        raise PublishError("Facebook Page token is empty or malformed.")
    payload = _facebook_graph_get(
        page_id, {"fields": "id,name", "access_token": token}, timeout=30
    )
    if str(payload.get("id") or "") != str(page_id):
        raise PublishError("Facebook returned a different Page ID; credential update was stopped.")
    return str(payload.get("name") or page_id)


def _store_facebook_credentials(
    page_id: str, page_token: str, user_token: str, expires_at: str,
    app_id: str | None = None, app_secret: str | None = None,
) -> None:
    keyring = load_keyring()
    # Keep the last known working values as a rollback point before replacement.
    old_page = keyring.get_password(KEYRING_SERVICE, PAGE_TOKEN_USER)
    old_user = keyring.get_password(KEYRING_SERVICE, "facebook-long-lived-user-token")
    if old_page:
        keyring.set_password(KEYRING_SERVICE, "facebook-page-access-token-backup", old_page)
    if old_user:
        keyring.set_password(KEYRING_SERVICE, "facebook-long-lived-user-token-backup", old_user)
    if app_id:
        keyring.set_password(KEYRING_SERVICE, "facebook-meta-app-id", app_id)
    if app_secret:
        keyring.set_password(KEYRING_SERVICE, "facebook-meta-app-secret", app_secret)
    keyring.set_password(KEYRING_SERVICE, "facebook-long-lived-user-token", user_token)
    keyring.set_password(KEYRING_SERVICE, "facebook-user-token-expires-at", expires_at)
    keyring.set_password(KEYRING_SERVICE, PAGE_TOKEN_USER, page_token)


def _exchange_user_token(app_id: str, app_secret: str, user_token: str) -> tuple[str, str]:
    payload = _facebook_graph_get(
        "oauth/access_token",
        {
            "grant_type": "fb_exchange_token",
            "client_id": app_id,
            "client_secret": app_secret,
            "fb_exchange_token": user_token,
        },
        timeout=45,
    )
    token = str(payload.get("access_token") or "")
    if not token:
        raise PublishError("Meta did not return a renewed long-lived USER token.")
    expires_in = int(payload.get("expires_in") or 0)
    if expires_in <= 0:
        raise PublishError("Meta did not return a usable expiry for the renewed USER token.")
    expires_at = str(int(time.time()) + expires_in)
    return token, expires_at


def _page_token_from_user(page_id: str, user_token: str) -> str:
    payload = _facebook_graph_get(
        "me/accounts",
        {"fields": "id,name,access_token", "access_token": user_token},
        timeout=45,
    )
    matches = [
        item for item in payload.get("data", [])
        if str(item.get("id") or "") == str(page_id)
    ]
    if not matches or not matches[0].get("access_token"):
        raise PublishError(
            f"Meta did not return Page {page_id}. Confirm that the authorized user manages "
            "the Page and granted pages_show_list, pages_read_engagement, and pages_manage_posts."
        )
    return str(matches[0]["access_token"])


def configure_facebook(page_id: str) -> None:
    import getpass
    print("Use a Meta Graph API Explorer USER token with pages_show_list, pages_read_engagement, and pages_manage_posts.")
    app_id = getpass.getpass("Meta App ID (input hidden): ").strip()
    app_secret = getpass.getpass("Meta App Secret (input hidden): ").strip()
    short_token = getpass.getpass("Graph API Explorer USER access token (input hidden): ").strip()
    if not app_id or not app_secret or not short_token:
        raise PublishError("App ID, App Secret, and user token are required; nothing was changed.")

    # Confirm the App ID, App Secret and Explorer USER token belong to the same Meta app.
    _verify_meta_app_identity(app_id, app_secret, short_token)
    print("META_APP_ID_AND_USER_TOKEN_MATCH_CONFIRMED")

    # Exchange and validate everything before touching the existing Windows credentials.
    long_user_token, expires_at = _exchange_user_token(app_id, app_secret, short_token)
    page_token = _page_token_from_user(page_id, long_user_token)
    page_name = _validate_page_token(page_id, page_token)
    _store_facebook_credentials(page_id, page_token, long_user_token, expires_at, app_id, app_secret)
    print("FACEBOOK_CREDENTIALS_UPDATED_AND_PAGE_TOKEN_VALIDATED")
    print("FACEBOOK_PAGE: " + page_name)
    print("FACEBOOK_USER_TOKEN_EXPIRY_UTC: " + datetime.fromtimestamp(int(expires_at), timezone.utc).isoformat())


def refresh_facebook_token(page_id: str, force: bool = False) -> None:
    keyring = load_keyring()
    app_id = keyring.get_password(KEYRING_SERVICE, "facebook-meta-app-id")
    app_secret = keyring.get_password(KEYRING_SERVICE, "facebook-meta-app-secret")
    user_token = keyring.get_password(KEYRING_SERVICE, "facebook-long-lived-user-token")
    expiry_raw = keyring.get_password(KEYRING_SERVICE, "facebook-user-token-expires-at")
    if not app_id or not app_secret or not user_token or not expiry_raw:
        raise PublishError(
            "Facebook auto-renewal is not configured yet. Run configure-facebook once to securely save "
            "the Meta app credentials and long-lived USER token."
        )
    try:
        expires_at = int(expiry_raw)
    except ValueError:
        raise PublishError("Saved Facebook token-expiry metadata is invalid; reauthorization is required.") from None
    if not force and expires_at > int(time.time()) + 7 * 24 * 60 * 60:
        print("FACEBOOK_USER_TOKEN_RENEWAL_NOT_DUE")
        validate_facebook_token(page_id, allow_renewal=False)
        return

    # Verify stored App ID/secret against the saved USER token before renewal.
    _verify_meta_app_identity(app_id, app_secret, user_token)

    # Exchange the stored long-lived USER token, derive a fresh Page token, and validate
    # the Page before replacing anything. If any step fails, the existing credentials remain.
    renewed_user, renewed_expiry = _exchange_user_token(app_id, app_secret, user_token)
    new_page_token = _page_token_from_user(page_id, renewed_user)
    page_name = _validate_page_token(page_id, new_page_token)
    _store_facebook_credentials(page_id, new_page_token, renewed_user, renewed_expiry)
    print("FACEBOOK_TOKEN_REFRESHED_AND_PAGE_VALIDATED")
    print("FACEBOOK_PAGE: " + page_name)
    print("FACEBOOK_USER_TOKEN_EXPIRY_UTC: " + datetime.fromtimestamp(int(renewed_expiry), timezone.utc).isoformat())


def facebook_token(page_id: str = "1574613545729181") -> str:
    keyring = load_keyring()
    token = keyring.get_password(KEYRING_SERVICE, PAGE_TOKEN_USER)
    if not token:
        raise PublishError("Facebook Page token is not configured. Run configure-facebook from the local VYROX console.")
    # Renew the saved long-lived USER token before expiry, then rotate the derived Page token.
    expiry_raw = keyring.get_password(KEYRING_SERVICE, "facebook-user-token-expires-at")
    if expiry_raw and keyring.get_password(KEYRING_SERVICE, "facebook-long-lived-user-token"):
        try:
            due = int(expiry_raw) <= int(time.time()) + 7 * 24 * 60 * 60
        except ValueError:
            raise PublishError("Saved Facebook token-expiry metadata is invalid; reauthorization is required.") from None
        if due:
            refresh_facebook_token(page_id, force=True)
            token = keyring.get_password(KEYRING_SERVICE, PAGE_TOKEN_USER)
            if not token:
                raise PublishError("Facebook token renewal completed without a saved Page token.")
    return str(token).strip()


def validate_facebook_token(page_id: str, allow_renewal: bool = True) -> None:
    token = facebook_token(page_id)
    try:
        page_name = _validate_page_token(page_id, token)
    except PublishError as original:
        if not allow_renewal:
            raise
        keyring = load_keyring()
        if not keyring.get_password(KEYRING_SERVICE, "facebook-long-lived-user-token"):
            raise original
        # One controlled recovery attempt for a stale Page token; never loops.
        print("FACEBOOK_PAGE_TOKEN_RENEWAL_ATTEMPTED")
        refresh_facebook_token(page_id, force=True)
        token = facebook_token(page_id)
        page_name = _validate_page_token(page_id, token)
    print("FACEBOOK_PAGE_TOKEN_VALID: " + page_name)


def authorize_youtube() -> None:
    try:
        from google_auth_oauthlib.flow import InstalledAppFlow
    except ImportError:
        raise PublishError("Google OAuth packages are missing. Run setup-social-publishing.ps1.") from None
    if not YOUTUBE_CLIENT.is_file():
        raise PublishError(
            "Missing secrets\\youtube-client-secrets.json. Create a Google OAuth Desktop app "
            "client, download its JSON, and save it at that exact path."
        )
    SECRETS.mkdir(parents=True, exist_ok=True)
    flow = InstalledAppFlow.from_client_secrets_file(
        str(YOUTUBE_CLIENT), YOUTUBE_SCOPES
    )
    credentials = flow.run_local_server(
        host="127.0.0.1", port=0, open_browser=True,
        access_type="offline", prompt="consent"
    )
    YOUTUBE_TOKEN.write_text(credentials.to_json(), encoding="utf-8")
    try:
        os.chmod(YOUTUBE_TOKEN, 0o600)
    except OSError:
        pass
    print("YOUTUBE_OAUTH_SAVED")


def youtube_service():
    try:
        from google.auth.transport.requests import Request
        from google.oauth2.credentials import Credentials
        from googleapiclient.discovery import build
    except ImportError:
        raise PublishError("Google API packages are missing. Run setup-social-publishing.ps1.") from None
    if not YOUTUBE_TOKEN.is_file():
        raise PublishError("YouTube is not authorized yet. Run: python scripts\\publish_social.py authorize-youtube")
    creds = Credentials.from_authorized_user_file(
        str(YOUTUBE_TOKEN), YOUTUBE_SCOPES
    )
    if creds.expired and creds.refresh_token:
        creds.refresh(Request())
        YOUTUBE_TOKEN.write_text(creds.to_json(), encoding="utf-8")
    if not creds.has_scopes(YOUTUBE_SCOPES):
        raise PublishError("YouTube OAuth token needs youtube.upload and youtube.readonly. Run authorize-youtube again; do not re-upload the existing video.")
    if not creds.valid:
        raise PublishError("YouTube OAuth token is invalid. Run authorize-youtube again.")
    return build("youtube", "v3", credentials=creds, cache_discovery=False)


def load_package(path: Path) -> dict[str, Any]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8-sig"))
    except Exception as exc:
        raise PublishError(f"Cannot read publish package: {exc}") from None
    if not payload.get("youtubeTitle") or not payload.get("description") or not payload.get("title"):
        raise PublishError("Publish package is missing title or description.")
    video_path = Path(payload.get("localVideoPath") or "")
    if not video_path.is_file():
        raise PublishError(f"Local MP4 is missing: {video_path}")
    if video_path.suffix.lower() != ".mp4":
        raise PublishError("Only MP4 video files are accepted.")
    if video_path.stat().st_size <= 0:
        raise PublishError("Local MP4 is empty.")
    return payload


def state_path(package_path: Path) -> Path:
    return package_path.with_name("publication-state.json")


def read_state(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {"schemaVersion": 1, "platforms": {}}
    try:
        state = json.loads(path.read_text(encoding="utf-8-sig"))
    except Exception as exc:
        raise PublishError(
            f"Publication state is unreadable ({exc}). Refusing to upload again until it is repaired."
        ) from None
    if not isinstance(state, dict) or not isinstance(state.get("platforms", {}), dict):
        raise PublishError("Publication state has an invalid structure. Refusing another upload.")
    return state


def write_state(path: Path, state: dict[str, Any]) -> None:
    temp = path.with_suffix(".json.tmp")
    temp.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    temp.replace(path)


def parse_publish_at(value: str) -> datetime:
    raw = value.strip().replace("Z", "+00:00")
    try:
        result = datetime.fromisoformat(raw)
    except ValueError:
        raise PublishError("Publish time must be ISO 8601 with a timezone offset, e.g. 2026-11-29T10:00:00+02:00.") from None
    if result.tzinfo is None:
        raise PublishError("Publish time must include a timezone offset.")
    result = result.astimezone(timezone.utc)
    now = datetime.now(timezone.utc)
    if result <= now.replace(microsecond=0):
        raise PublishError("Publish time is in the past. No platform upload was started.")
    if result < now + timedelta(minutes=10):
        raise PublishError("Choose a publish time at least 10 minutes from now.")
    if result > now + timedelta(days=75):
        raise PublishError("Choose a publish time within the next 75 days.")
    return result


def publish_youtube(package: dict[str, Any], video_path: Path, publish_at: datetime, package_path: Path) -> str:
    from googleapiclient.http import MediaFileUpload
    youtube = youtube_service()
    tags = [str(x)[:100] for x in package.get("tags", []) if str(x).strip()]
    scheduled_iso = publish_at.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
    request_body = {
        "snippet": {
            "title": str(package["youtubeTitle"])[:100],
            "description": str(package["description"])[:5000],
            "tags": tags[:30],
            "categoryId": "28",
        },
        "status": {
            "privacyStatus": "private",
            "publishAt": scheduled_iso,
            "selfDeclaredMadeForKids": False,
        },
    }
    media = MediaFileUpload(str(video_path), mimetype="video/mp4", chunksize=1024 * 1024, resumable=True)
    request = youtube.videos().insert(part="snippet,status", body=request_body, media_body=media)
    response = None
    retries = 0
    while response is None:
        try:
            status, response = request.next_chunk()
            if status:
                print(f"YouTube upload: {int(status.progress() * 100)}%")
            retries = 0
        except Exception as exc:
            retries += 1
            if retries > 5:
                raise PublishError(f"YouTube upload stopped after retries: {exc}") from None
            delay = min(60, 2 ** retries)
            print(f"YouTube temporary upload error; retrying in {delay}s.")
            time.sleep(delay)
    video_id = str(response.get("id") or "")
    if not video_id:
        raise PublishError("YouTube API returned no video ID.")
    # Persist the YouTube video ID immediately after the upload response. If later
    # processing or schedule verification fails, the next run reconciles this ID
    # instead of uploading the same MP4 again.
    state_file = state_path(package_path)
    state = read_state(state_file)
    state.setdefault("platforms", {})
    state["platforms"]["youtube"] = {
        "scheduled": False,
        "success": False,
        "uploaded": True,
        "uploadAttemptStarted": True,
        "uploadId": video_id,
        "url": "https://www.youtube.com/shorts/" + video_id,
        "uploadReturnedAt": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "scheduledAtRequested": publish_at.isoformat(),
    }
    state["status"] = "partial"
    state["updatedAt"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    write_state(state_file, state)
    print("YOUTUBE_UPLOAD_ID_SAVED_BEFORE_PROCESSING: " + video_id)
    deadline = time.time() + 600
    while time.time() < deadline:
        details = youtube.videos().list(part="status,processingDetails", id=video_id).execute()
        items = details.get("items") or []
        if items:
            status = items[0].get("status") or {}
            processing = (items[0].get("processingDetails") or {}).get("processingStatus")
            upload_status = status.get("uploadStatus")
            if upload_status in {"rejected", "failed", "deleted"}:
                raise PublishError(f"YouTube rejected or failed video processing: {upload_status}")
            if (upload_status == "processed" or processing == "succeeded") and status.get("publishAt"):
                if status.get("privacyStatus") != "private":
                    raise PublishError("YouTube upload is not private while awaiting its scheduled release.")
                return "https://www.youtube.com/shorts/" + video_id
        print("Waiting for YouTube processing and scheduled-publication confirmation...")
        time.sleep(20)
    raise PublishError("YouTube accepted the upload but processing/schedule was not confirmed within 10 minutes.")


def publish_facebook(package: dict[str, Any], video_path: Path, page_id: str, publish_at: datetime) -> str:
    try:
        import requests
    except ImportError:
        raise PublishError("requests package is missing. Run setup-social-publishing.ps1.") from None
    token = facebook_token(page_id)
    base = f"https://graph.facebook.com/{GRAPH_VERSION}/{page_id}/video_reels"
    api_headers = {"Accept": "application/json", "User-Agent": "VYROX-Social-Publisher/1.0"}
    start = requests.post(
        base, params={"access_token": token}, data={"upload_phase": "START"},
        headers=api_headers, timeout=60,
    )
    if not start.ok:
        try:
            error_body = start.json()
            error_text = json.dumps(error_body, ensure_ascii=False)[:1400]
        except Exception:
            trace = start.headers.get("x-fb-trace-id") or start.headers.get("x-fb-request-id") or "unavailable"
            error_text = (
                f"non-JSON response; content-type={start.headers.get('content-type', 'unknown')}; "
                f"fb-trace-id={trace}; body={start.text[:500]!r}"
            )
        raise PublishError(f"Facebook START failed HTTP {start.status_code}: {error_text}")
    start_data = start.json()
    video_id = str(start_data.get("video_id") or "")
    upload_url = str(start_data.get("upload_url") or "")
    if not video_id or not upload_url:
        raise PublishError("Facebook START response did not include video_id and upload_url.")
    parsed = urlparse(upload_url)
    if parsed.scheme != "https" or parsed.hostname not in {"rupload.facebook.com", "graph.facebook.com"}:
        raise PublishError("Facebook returned an unexpected upload host; upload was stopped.")
    size = video_path.stat().st_size
    headers = {
        "Authorization": f"OAuth {token}",
        "offset": "0",
        "file_size": str(size),
        "Content-Type": "application/octet-stream",
    }
    with video_path.open("rb") as stream:
        upload = requests.post(upload_url, headers=headers, data=stream, timeout=(60, 900))
    if not upload.ok:
        raise PublishError(f"Facebook binary upload failed HTTP {upload.status_code}: {upload.text[:1000]}")
    upload_data = upload.json() if upload.text.strip() else {}
    if upload_data.get("success") is False:
        raise PublishError("Facebook rejected the binary upload.")
    scheduled_timestamp = int(publish_at.timestamp())
    finish_data = {
        "upload_phase": "FINISH",
        "video_id": video_id,
        "video_state": "SCHEDULED",
        "scheduled_publish_time": str(scheduled_timestamp),
        "title": str(package["title"])[:255],
        "description": str(package["description"])[:5000],
        "is_ai_generated": "true",
    }
    finish = requests.post(
        base, params={"access_token": token}, data=finish_data,
        headers=api_headers, timeout=120,
    )
    if not finish.ok:
        raise PublishError(f"Facebook FINISH failed HTTP {finish.status_code}: {finish.text[:1200]}")
    result = finish.json()
    if result.get("success") is not True or str(result.get("video_id") or video_id) != video_id:
        raise PublishError(f"Facebook did not confirm the scheduled Reel: {result}")
    return f"https://www.facebook.com/reel/{video_id}"


def ensure_youtube_authorized() -> None:
    """Ensure the saved desktop OAuth grant includes the scopes required to upload and verify."""
    if not YOUTUBE_TOKEN.is_file():
        authorize_youtube()
    else:
        try:
            saved = json.loads(YOUTUBE_TOKEN.read_text(encoding="utf-8-sig"))
            granted = set(saved.get("scopes") or saved.get("granted_scopes") or [])
        except Exception:
            granted = set()
        if not set(YOUTUBE_SCOPES).issubset(granted):
            print("YOUTUBE_REAUTH_REQUIRED: requesting upload and read-only scopes.")
            authorize_youtube()
    try:
        saved = json.loads(YOUTUBE_TOKEN.read_text(encoding="utf-8-sig"))
        granted = set(saved.get("scopes") or saved.get("granted_scopes") or [])
    except Exception:
        granted = set()
    if not set(YOUTUBE_SCOPES).issubset(granted):
        raise PublishError("OAuth consent did not grant both youtube.upload and youtube.readonly. No new upload was started.")
    print("YOUTUBE_REQUIRED_SCOPES_CONFIRMED")


def reconcile_youtube_upload(package_path: Path, video_id: str, publish_at_text: str) -> str:
    """Verify an already-uploaded YouTube video without uploading it again."""
    publish_at = parse_publish_at(publish_at_text)
    package = load_package(package_path)
    state_file = state_path(package_path)
    state = read_state(state_file)
    state.setdefault("platforms", {})
    youtube = youtube_service()
    deadline = time.time() + 600
    last_status: dict[str, Any] = {}
    while time.time() < deadline:
        response = youtube.videos().list(
            part="status,processingDetails,snippet", id=video_id
        ).execute()
        items = response.get("items") or []
        if not items:
            raise PublishError(
                f"YouTube video ID {video_id} was not found in the authorized channel. "
                "The uploaded file was not re-sent."
            )
        item = items[0]
        status = item.get("status") or {}
        processing = (item.get("processingDetails") or {}).get("processingStatus")
        last_status = {
            "uploadStatus": status.get("uploadStatus"),
            "processingStatus": processing,
            "privacyStatus": status.get("privacyStatus"),
            "publishAt": status.get("publishAt"),
        }
        actual_publish_at = status.get("publishAt")
        expected_publish_at = publish_at.astimezone(timezone.utc).replace(microsecond=0)
        publish_at_matches = False
        if actual_publish_at:
            try:
                actual = datetime.fromisoformat(str(actual_publish_at).replace("Z", "+00:00"))
                publish_at_matches = actual.astimezone(timezone.utc).replace(microsecond=0) == expected_publish_at
            except ValueError:
                publish_at_matches = False
        if status.get("uploadStatus") in {"rejected", "failed", "deleted"}:
            raise PublishError(
                f"YouTube reports this existing upload as {status.get('uploadStatus')}. "
                "No duplicate upload was attempted."
            )
        if (
            (status.get("uploadStatus") == "processed" or processing == "succeeded")
            and status.get("privacyStatus") == "private"
            and publish_at_matches
        ):
            url = "https://www.youtube.com/shorts/" + video_id
            state["platforms"]["youtube"] = {
                "scheduled": True,
                "success": False,
                "url": url,
                "videoId": video_id,
                "scheduledAt": publish_at.isoformat(),
                "verifiedAt": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            }
            state["status"] = "partial"
            state["scheduledAt"] = publish_at.isoformat()
            state["updatedAt"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
            write_state(state_file, state)
            print("YOUTUBE_EXISTING_UPLOAD_RECONCILED")
            print("YOUTUBE_SCHEDULED: " + url)
            print("YOUTUBE_VIDEO_ID: " + video_id)
            return url
        # Persist the upload identifier and last observed state before waiting.
        state["platforms"]["youtube"] = {
            "scheduled": False,
            "success": False,
            "uploaded": True,
            "uploadId": video_id,
            "url": "https://www.youtube.com/shorts/" + video_id,
            "lastObservedStatus": last_status,
            "scheduledAtRequested": publish_at.isoformat(),
        }
        state["status"] = "partial"
        state["updatedAt"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
        write_state(state_file, state)
        print("YOUTUBE_EXISTING_UPLOAD_PENDING: " + json.dumps(last_status, ensure_ascii=False))
        time.sleep(20)
    raise PublishError(
        "Existing YouTube upload was not yet confirmed scheduled within 10 minutes. "
        "Its video ID was saved; do not upload it again. Last state: " +
        json.dumps(last_status, ensure_ascii=False)
    )


def check_credentials(page_id: str, platforms: str) -> None:
    requested = [x.strip().lower() for x in platforms.split(",") if x.strip()]
    if not requested or any(p not in {"youtube", "facebook"} for p in requested):
        raise PublishError("Credential platforms must be a comma-separated subset of youtube,facebook.")
    problems = []
    if "youtube" in requested:
        if not YOUTUBE_CLIENT.is_file():
            problems.append("Google OAuth client JSON missing")
        if not YOUTUBE_TOKEN.is_file():
            problems.append("YouTube OAuth not authorized")
    if "facebook" in requested:
        try:
            if not facebook_token():
                problems.append("Facebook Page token missing")
        except Exception:
            problems.append("Facebook Page token missing from Windows Credential Manager")
        if not page_id.isdigit():
            problems.append("Facebook Page ID must contain digits only")
    if problems:
        raise PublishError("Credential setup incomplete: " + "; ".join(problems))
    print("SOCIAL_CREDENTIALS_PRESENT: " + ",".join(requested))


def main() -> int:
    parser = argparse.ArgumentParser(description="Schedule a VYROX video directly from the local MP4 to YouTube Shorts and Facebook Reels.")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("authorize-youtube", help="One-time interactive Google OAuth consent.")
    fb = sub.add_parser("configure-facebook", help="Exchange a user token for a long-lived Page token and store it securely.")
    fb.add_argument("--page-id", default="1574613545729181")
    fb_validate = sub.add_parser("validate-facebook", help="Validate the stored Page token without uploading.")
    fb_validate.add_argument("--page-id", default="1574613545729181")
    fb_refresh = sub.add_parser("refresh-facebook", help="Renew the saved long-lived USER token and derive a fresh Page token.")
    fb_refresh.add_argument("--page-id", default="1574613545729181")
    check = sub.add_parser("check", help="Check that selected platform credentials are present.")
    check.add_argument("--page-id", default="1574613545729181")
    check.add_argument("--platforms", default="youtube,facebook")
    reconcile = sub.add_parser("reconcile-youtube", help="Verify an existing upload without uploading again.")
    reconcile.add_argument("--package", required=True)
    reconcile.add_argument("--video-id", required=True)
    reconcile.add_argument("--publish-at", required=True)
    sub.add_parser("ensure-youtube-auth", help="Request missing YouTube OAuth scopes without uploading.")
    pub = sub.add_parser("publish", help="Upload and schedule a prepared local package.")
    pub.add_argument("--package", required=True)
    pub.add_argument("--page-id", default="1574613545729181")
    pub.add_argument("--platforms", default="youtube,facebook")
    pub.add_argument("--publish-at", required=True, help="ISO 8601 date/time with timezone offset.")
    args = parser.parse_args()
    try:
        if args.command == "authorize-youtube":
            authorize_youtube()
        elif args.command == "configure-facebook":
            configure_facebook(args.page_id)
        elif args.command == "validate-facebook":
            validate_facebook_token(args.page_id)
        elif args.command == "refresh-facebook":
            refresh_facebook_token(args.page_id, force=True)
        elif args.command == "check":
            check_credentials(args.page_id, args.platforms)
        elif args.command == "reconcile-youtube":
            reconcile_youtube_upload(Path(args.package).expanduser().resolve(), args.video_id, args.publish_at)
        elif args.command == "ensure-youtube-auth":
            ensure_youtube_authorized()
        else:
            publish_at = parse_publish_at(args.publish_at)
            package_path = Path(args.package).expanduser().resolve()
            package = load_package(package_path)
            video_path = Path(package["localVideoPath"])
            state_file = state_path(package_path)
            state = read_state(state_file)
            state.setdefault("platforms", {})
            requested = [x.strip().lower() for x in args.platforms.split(",") if x.strip()]
            if not requested or any(p not in {"youtube", "facebook"} for p in requested):
                raise PublishError("Platforms must be a comma-separated subset of youtube,facebook.")
            platform_errors: dict[str, str] = {}
            for platform in requested:
                previous = state["platforms"].get(platform, {})
                if previous.get("success") or previous.get("scheduled"):
                    print(platform.upper() + "_ALREADY_HANDLED: " + str(previous.get("url", "")))
                    continue
                print("Scheduling " + platform + " directly from the local MP4...")
                try:
                    if platform == "youtube":
                        if previous.get("uploaded") or previous.get("uploadId"):
                            existing_id = str(previous.get("uploadId") or "")
                            if not existing_id:
                                raise PublishError(
                                    "A previous YouTube upload was recorded without a video ID. "
                                    "Manual reconciliation is required; no duplicate upload was attempted."
                                )
                            print("YOUTUBE_PREVIOUS_UPLOAD_FOUND: reconciling " + existing_id)
                            url = reconcile_youtube_upload(package_path, existing_id, args.publish_at)
                        elif previous.get("uploadAttemptStarted"):
                            raise PublishError(
                                "A previous YouTube upload attempt has no saved video ID. "
                                "Automatic retry is blocked to prevent a duplicate upload; reconcile manually first."
                            )
                        else:
                            state["platforms"]["youtube"] = {
                                "scheduled": False,
                                "success": False,
                                "uploadAttemptStarted": True,
                                "attemptStartedAt": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                                "scheduledAtRequested": publish_at.isoformat(),
                            }
                            write_state(state_file, state)
                            url = publish_youtube(package, video_path, publish_at, package_path)
                    else:
                        url = publish_facebook(package, video_path, args.page_id, publish_at)
                except Exception as exc:
                    message = str(exc).strip() or exc.__class__.__name__
                    platform_errors[platform] = message
                    # Reload the durable state: the uploader may have saved a video ID
                    # after the API accepted the upload but before processing failed.
                    state = read_state(state_file)
                    failure_state = dict(state["platforms"].get(platform, {}))
                    failure_state.update({
                        "scheduled": False,
                        "success": False,
                        "error": message[:2000],
                        "attemptedAt": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                    })
                    state["platforms"][platform] = failure_state
                    write_state(state_file, state)
                    print(platform.upper() + "_SCHEDULING_FAILED: " + message, file=sys.stderr)
                    # Continue to the other platform. A later retry skips any platform
                    # already confirmed scheduled and retries only failed/incomplete ones.
                    continue
                state["platforms"][platform] = {
                    "scheduled": True,
                    "success": False,
                    "url": url,
                    "scheduledAt": publish_at.isoformat(),
                    "submittedAt": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                }
                write_state(state_file, state)
                print(platform.upper() + "_SCHEDULED: " + url)
            requested_complete = all(
                state["platforms"].get(p, {}).get("scheduled") or state["platforms"].get(p, {}).get("success")
                for p in requested
            )
            state["requestedPlatforms"] = requested
            state["status"] = "scheduled" if requested_complete else "partial"
            state["scheduledAt"] = publish_at.isoformat()
            state["updatedAt"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
            write_state(state_file, state)
            if not requested_complete:
                error_summary = "; ".join(
                    platform.upper() + ": " + message for platform, message in platform_errors.items()
                )
                if not error_summary:
                    error_summary = "One or more requested platforms did not confirm scheduling."
                raise PublishError(error_summary)
            print("ALL_REQUESTED_PLATFORMS_SCHEDULED")
        return 0
    except PublishError as exc:
        print("PUBLISH_ERROR: " + str(exc), file=sys.stderr)
        return 2
    except Exception as exc:
        print("PUBLISH_ERROR: " + str(exc), file=sys.stderr)
        return 3


if __name__ == "__main__":
    raise SystemExit(main())
