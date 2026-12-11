"""Uploads from the app, and serving media files back to it.

POST /families/{id}/uploads saves the files (storage.save -> local disk or GCS), registers
them as pending media items (source='upload'), and asks the data-processor to process them.
If the processor is unreachable the item stays `pending`; the processor picks it up
in its next startup batch, so no upload is lost.
"""

import json
from pathlib import Path

import google.auth.exceptions
import httpx
import psycopg
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, Response

import queries
from deps import get_conn, parse_uuid, refuse_in_public_demo, require_family
from reminisce_common import db, storage
from reminisce_common.config import get_settings
from reminisce_common.dates import parse_year
from reminisce_common.images import NotAPhoto, clean_photo
from reminisce_common.schemas import FamilyNotes

router = APIRouter(tags=["uploads"])

MAX_PHOTO_BYTES = 15 * 1024 * 1024
MAX_AUDIO_BYTES = 25 * 1024 * 1024
PHOTO_TYPES = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".webp": "image/webp",
}
AUDIO_TYPES = {
    ".mp3": "audio/mpeg",
    ".m4a": "audio/mp4",
    ".wav": "audio/wav",
    ".webm": "audio/webm",
    ".ogg": "audio/ogg",
}
MEDIA_TYPES = PHOTO_TYPES | AUDIO_TYPES


def _read(upload: UploadFile, kind: str, limit: int) -> tuple[bytes, str]:
    """Read an uploaded image or audio file after checking its type and size.

    The extension must be on the allow-list and the declared content type must match the
    kind. Returns (bytes, extension); only the extension is kept, since files are stored
    under their content hash.
    """
    allowed = PHOTO_TYPES if kind == "image" else AUDIO_TYPES
    ext = Path(upload.filename or "").suffix.lower()
    if ext not in allowed or not (upload.content_type or "").startswith(f"{kind}/"):
        raise HTTPException(
            status_code=422, detail=f"{kind} must be one of: {', '.join(sorted(allowed))}"
        )
    data = upload.file.read(limit + 1)
    if not data:
        raise HTTPException(status_code=422, detail=f"empty {kind} file")
    if len(data) > limit:
        raise HTTPException(status_code=413, detail=f"{kind} file is too large")
    return data, ext


def refuse_uploads_in_public_demo() -> None:
    """403 for uploads on the public cloud demo unless PUBLIC_DEMO_UPLOADS=true.

    Signing up is open, so anyone could otherwise store photos of real people in the cloud.
    Members of a private family can still review, plan and run sessions there; turning uploads
    on is a deliberate choice (consent, retention and abuse limits first).
    """
    s = get_settings()
    if s.public_demo and not s.public_demo_uploads:
        raise HTTPException(
            status_code=403,
            detail="Uploading is switched off on the public demo. Run Reminisce locally "
            "(make run) to add memories.",
        )


def _register(conn, family_id, kind, uri, sha, notes_json, parent_id=None) -> tuple[str, str]:
    """Insert a pending media item, or return the existing one.

    Existing = same family, same file and same uploader. The same file from another family
    member becomes a new item, so their notes are kept as their own account.
    """
    run = queries.latest_run(conn)
    row = db.execute(
        conn,
        """INSERT INTO media_items (family_id, kind, uri, sha256, parent_media_id, family_notes,
                                    source, status, pipeline_run_id)
           VALUES (%(family_id)s, %(kind)s, %(uri)s, %(sha)s, %(parent)s, %(notes)s,
                   'upload', 'pending', %(run)s)
           ON CONFLICT (family_id, sha256, uploader_key) DO NOTHING
           RETURNING id, status""",
        family_id=family_id,
        kind=kind,
        uri=uri,
        sha=sha,
        parent=parent_id,
        notes=notes_json,
        run=run["id"] if run else None,
    )
    if row is None:
        row = db.fetch_one(
            conn,
            """SELECT id, status FROM media_items
               WHERE family_id = %(family_id)s AND sha256 = %(sha)s
                 AND uploader_key IS NOT DISTINCT FROM
                     uploader_key(%(notes)s::jsonb->>'uploader_name')""",
            family_id=family_id,
            sha=sha,
            notes=notes_json,
        )
    return str(row["id"]), row["status"]


def require_consent(consent_store: bool) -> None:
    """400 unless the uploader agreed that Reminisce may store and process this upload.

    The same consent the intake CLI asks for. Consent to external model APIs is separate and
    optional; it is stored with the notes and the processor honours it per item.
    """
    if not consent_store:
        raise HTTPException(
            status_code=400, detail="consent to store and process this upload is required"
        )


def _auth_headers(audience: str) -> dict:
    """A Google ID token for the private processor on Cloud Run; nothing when running locally.

    On Cloud Run, fetch_id_token gets a token for the service's own account from the metadata
    server; that account needs roles/run.invoker on data-processor (bootstrap.sh).
    """
    if not audience:
        return {}
    import google.auth.transport.requests
    import google.oauth2.id_token

    request = google.auth.transport.requests.Request()
    return {"Authorization": f"Bearer {google.oauth2.id_token.fetch_id_token(request, audience)}"}


def notify_processor(media_id: str) -> bool:
    """Ask the processor to process an item now. False if it could not be reached.

    Also False if no ID token could be fetched: the item stays pending for the next batch.
    """
    settings = get_settings()
    try:
        headers = _auth_headers(settings.processor_audience)
        response = httpx.post(
            f"{settings.processor_url}/process/{media_id}", headers=headers, timeout=5
        )
        return response.status_code == 202
    except (httpx.HTTPError, google.auth.exceptions.GoogleAuthError):
        return False


@router.post(
    "/families/{family_id}/uploads",
    status_code=202,
    dependencies=[Depends(refuse_in_public_demo)],
)
def upload(
    family_id: str = Depends(require_family),
    photo: UploadFile = File(..., description="The photo (required)"),
    notes: str = Form(..., min_length=1, max_length=5000),
    uploader_name: str = Form(..., min_length=1, max_length=100),
    uploader_relationship: str = Form("", max_length=100),
    caption: str = Form("", max_length=200),
    approx_date: str = Form("", max_length=10),
    place: str = Form("", max_length=200),
    people: str = Form("", description="Comma-separated names", max_length=500),
    emotional_weight: int | None = Form(None, ge=1, le=5),
    audio: UploadFile | None = File(None, description="Optional voice note"),
    consent_store: bool = Form(False, description="Agree to store and process (required)"),
    consent_external_models: bool = Form(False, description="Allow external model APIs"),
    conn: psycopg.Connection = Depends(get_conn, scope="function"),
):
    """Save a photo (+ optional voice note) with the uploader's notes and start processing.

    A plain `def`, so FastAPI runs it in a worker thread: decoding the photo, writing to storage
    and calling the processor never block other requests.
    """
    refuse_uploads_in_public_demo()
    require_consent(consent_store)
    try:
        parse_year(approx_date.strip() or None)  # the same rule the collector applies
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    family_notes = FamilyNotes(
        uploader_name=uploader_name.strip(),
        uploader_relationship=uploader_relationship.strip() or None,
        notes=notes.strip(),
        caption=caption.strip() or None,
        approx_date=approx_date.strip() or None,
        place=place.strip() or None,
        people_mentioned=[p.strip() for p in people.split(",") if p.strip()],
        emotional_weight=emotional_weight,
        consent_store=consent_store,
        consent_external_models=consent_external_models,
    )
    notes_json = json.dumps(family_notes.model_dump(mode="json"))
    raw_photo, _ = _read(photo, "image", MAX_PHOTO_BYTES)
    try:
        # Decode (JPEG, PNG or WebP only) and keep just the pixels: EXIF such as GPS is dropped
        # before anything is stored or hashed, so the same photo always dedups to one file.
        photo_bytes = clean_photo(raw_photo)
    except NotAPhoto as exc:
        raise HTTPException(
            status_code=422, detail="photo must be a JPEG, PNG or WebP image"
        ) from exc
    voice = _read(audio, "audio", MAX_AUDIO_BYTES) if audio and audio.filename else None

    uri = storage.save(photo_bytes, family_id=family_id, filename="photo.jpg")  # cleaned to JPEG
    photo_id, status = _register(
        conn, family_id, "photo", uri, storage.sha256_bytes(photo_bytes), notes_json
    )
    audio_id = audio_status = None
    if voice is not None:
        audio_bytes, audio_ext = voice
        audio_uri = storage.save(audio_bytes, family_id=family_id, filename=f"voice{audio_ext}")
        audio_id, audio_status = _register(
            conn,
            family_id,
            "audio",
            audio_uri,
            storage.sha256_bytes(audio_bytes),
            notes_json,
            parent_id=photo_id,
        )
    conn.commit()  # the processor must see the rows before we notify it

    if status == "pending":
        queued = notify_processor(photo_id)
    else:  # a new voice note for a photo already processed is processed on its own
        queued = audio_status == "pending" and notify_processor(audio_id)
    return {
        "media_item_id": photo_id,
        "audio_item_id": audio_id,
        "status": "processing" if queued else status,
        "duplicate": status != "pending",
    }


@router.get("/families/{family_id}/media/{media_id}")
def get_media(
    media_id: str,
    family_id: str = Depends(require_family),
    conn: psycopg.Connection = Depends(get_conn, scope="function"),
):
    """Serve a photo or voice note — only to a request for the family that owns it."""
    item = queries.media_item(conn, family_id, parse_uuid(media_id, "media"))
    if item is None:
        raise HTTPException(status_code=404, detail="media not found")
    suffix = "." + item["uri"].rsplit(".", 1)[-1].lower()
    media_type = MEDIA_TYPES.get(suffix, "application/octet-stream")
    try:
        storage.check_uri(item["uri"])
    except storage.OutsideDataFolders as exc:
        raise HTTPException(status_code=404, detail="media not found") from exc
    headers = {"Cache-Control": "private, max-age=3600"}
    if item["uri"].startswith("file://"):
        with storage.local_path(item["uri"]) as path:
            if not path.is_file():
                raise HTTPException(status_code=404, detail="file missing")
            return FileResponse(path, media_type=media_type, headers=headers)
    return Response(storage.read_bytes(item["uri"]), media_type=media_type, headers=headers)


@router.get("/families/{family_id}/media/{media_id}/status")
def media_status(
    media_id: str,
    family_id: str = Depends(require_family),
    conn: psycopg.Connection = Depends(get_conn, scope="function"),
):
    """Processing status of an upload; includes the event id once it is done."""
    item = queries.media_item(conn, family_id, parse_uuid(media_id, "media"))
    if item is None:
        raise HTTPException(status_code=404, detail="media not found")
    return {
        "media_item_id": str(item["id"]),
        "status": item["status"],
        # The processor's error text can contain paths; it stays in the DB and the logs.
        "error": "processing failed; the details are in the processor logs"
        if item["status"] == "failed"
        else None,
        "event_id": str(item["event_id"]) if item["event_id"] else None,
    }
