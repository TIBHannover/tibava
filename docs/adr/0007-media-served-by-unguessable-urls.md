# 0007 — Media is served by unguessable URLs, not per-request permission checks

- Status: accepted
- Date: 2026-10-26
- Rules: T2 (`ARCHITECTURE.md` Part B), audit §5.2
- Implementation (checked 2026-10-30 on `develop` @ `48960b6`): **in force.** Media and thumbnail paths use `uuid4`, and no media URL is logged at INFO or above. Nothing left to build; re-check the revisit triggers below before removing basic auth.

## Context

nginx serves `/media` (original videos, HLS playlists and segments) and `/thumbnails` straight from the data folders, without asking the backend. The backend only checks permissions when it hands out a URL (`video/get`, `video/list` and friends, through `backend/permissions.py`).

The URLs contain random 128-bit IDs (`uuid4`): `/media/xx/yy/<file-uuid>/…` and `/thumbnails/xx/yy/<uuid>.jpg`. On the servers, every request also needs the site-wide HTTP basic-auth credential.

Checking the session on each request (nginx `auth_request` or `X-Accel-Redirect` through Django) would mean one backend round trip per HLS segment. It would also need nginx changes on `deploy-prod` and changes to how hls.js loads segments.

## Decision

1. Media and thumbnails stay public to anyone who has the URL and the basic-auth credential. **The URL is the capability.** Whoever can read the video through the API gets its URL, and anyone they share it with can play it.
2. IDs in media and thumbnail paths must stay random UUIDs. Never use sequential IDs, names or hashes of content.
3. Media URLs are only ever produced by the backend for users who pass `readable()`. Do not log them at INFO level or above, and do not put them into exports that leave the platform.

## Consequences

- A leaked URL (browser history, a screenshot of the network tab, a forwarded link) gives access to that one video until the file is deleted. Revoking access to a single video is not possible.
- Deleting a video removes its files, which revokes all of its URLs.
- **Revisit this decision** if any of these happens: the site-wide basic auth is removed; videos with personal data that must be revocable per user are stored; a contract or data-protection review asks for per-request checks. The replacement would be nginx `auth_request` to a small backend endpoint that runs `readable(Video, user)` and caches the answer per session and video.
