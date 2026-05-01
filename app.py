import json
import os
import uuid
import secrets
import zipfile
from threading import Lock, Thread
from datetime import datetime, timezone

from flask import Flask, jsonify, redirect, render_template, request, send_from_directory, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash
import numpy as np

try:
    import cv2
except ImportError:
    cv2 = None

try:
    import faiss
except ImportError:
    faiss = None

try:
    from insightface.app import FaceAnalysis
except ImportError:
    FaceAnalysis = None

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
UPLOAD_DIR = os.path.join(BASE_DIR, "uploads")
DB_DIR = os.path.join(BASE_DIR, "database")
EVENTS_DIR = os.path.join(BASE_DIR, "events")
EVENTS_FILE = os.path.join(EVENTS_DIR, "events.json")
PHOTOGRAPHERS_FILE = os.path.join(EVENTS_DIR, "photographers.json")
ALLOWED_EXTENSIONS = {".jpg", ".jpeg", ".png"}
ZIP_EXTENSIONS = {".zip"}

app = Flask(__name__, static_folder="static", template_folder="templates")
app.secret_key = os.environ.get("SECRET_KEY", "change_me")
_INSIGHTFACE_APP = None
_INDEX_JOBS = {}
_INDEX_JOBS_LOCK = Lock()


def _is_allowed(filename):
    _, ext = os.path.splitext(filename)
    return ext.lower() in ALLOWED_EXTENSIONS


def _safe_filename(original_name):
    base, ext = os.path.splitext(original_name)
    safe_base = "".join(ch for ch in base if ch.isalnum() or ch in ("-", "_"))
    safe_base = safe_base.strip("._-") or "image"
    return f"{safe_base}{ext.lower()}"


def _safe_zip_members(members):
    safe = []
    for name in members:
        normalized = os.path.normpath(name).lstrip("\\/")
        if normalized.startswith("..") or os.path.isabs(normalized):
            continue
        if os.path.splitext(normalized)[1].lower() in ALLOWED_EXTENSIONS:
            safe.append(normalized)
    return safe


def _insightface_available():
    return FaceAnalysis is not None and faiss is not None and cv2 is not None


def _active_matcher_name():
    if _insightface_available():
        return "insightface_faiss"
    return "unavailable"


def _index_paths_global():
    return os.path.join(DB_DIR, "index.faiss"), os.path.join(DB_DIR, "index_meta.json")


def _index_paths_event(photographer_id, event_id):
    event_root = os.path.join(_photographer_dir(photographer_id), event_id)
    return (
        os.path.join(event_root, "index.faiss"),
        os.path.join(event_root, "index_meta.json"),
    )


def _event_job_key(photographer_id, event_id):
    return f"{photographer_id}:{event_id}"


def _utc_iso():
    return datetime.now(timezone.utc).isoformat()


def _set_index_job_status(photographer_id, event_id, **updates):
    key = _event_job_key(photographer_id, event_id)
    with _INDEX_JOBS_LOCK:
        status = _INDEX_JOBS.get(
            key,
            {
                "state": "idle",
                "indexed_files": 0,
                "processed_files": 0,
                "total_files": 0,
                "error": "",
                "updated_at": _utc_iso(),
            },
        )
        status.update(updates)
        status["updated_at"] = _utc_iso()
        _INDEX_JOBS[key] = status
        return dict(status)


def _get_index_job_status(photographer_id, event_id):
    key = _event_job_key(photographer_id, event_id)
    with _INDEX_JOBS_LOCK:
        status = _INDEX_JOBS.get(key)
        if status is None:
            return {
                "state": "idle",
                "indexed_files": 0,
                "processed_files": 0,
                "total_files": 0,
                "error": "",
                "updated_at": _utc_iso(),
            }
        return dict(status)


def _get_insightface_app():
    global _INSIGHTFACE_APP
    if _INSIGHTFACE_APP is None:
        _INSIGHTFACE_APP = FaceAnalysis(name="buffalo_l", providers=["CPUExecutionProvider"])
        _INSIGHTFACE_APP.prepare(ctx_id=0, det_size=(640, 640))
    return _INSIGHTFACE_APP


def _file_signature(candidate_paths):
    signature = []
    for filename, path in candidate_paths:
        stat = os.stat(path)
        signature.append(
            {
                "filename": filename,
                "mtime_ns": stat.st_mtime_ns,
                "size": stat.st_size,
            }
        )
    signature.sort(key=lambda row: row["filename"].lower())
    return signature


def _load_image_bgr(image_path):
    image = cv2.imread(image_path)
    if image is None:
        raise ValueError(f"Unable to load image: {image_path}")
    return image


def _extract_face_embeddings(image_path):
    app_model = _get_insightface_app()
    image = _load_image_bgr(image_path)
    faces = app_model.get(image)
    extracted = []
    for face in faces:
        embedding = np.asarray(face.embedding, dtype=np.float32)
        norm = float(np.linalg.norm(embedding))
        if norm <= 0:
            continue
        embedding = embedding / norm
        bbox = getattr(face, "bbox", None)
        bbox_list = [float(value) for value in bbox] if bbox is not None else []
        extracted.append(
            {
                "embedding": embedding,
                "bbox": bbox_list,
                "det_score": float(getattr(face, "det_score", 0.0)),
            }
        )
    return extracted


def _build_faiss_index(candidate_paths, index_path, metadata_path, progress_callback=None):
    embeddings = []
    vectors = []
    total_files = len(candidate_paths)
    for processed_files, (filename, candidate_path) in enumerate(candidate_paths, start=1):
        faces = _extract_face_embeddings(candidate_path)
        for face in faces:
            embeddings.append(face["embedding"])
            vectors.append(
                {
                    "filename": filename,
                    "bbox": face["bbox"],
                    "det_score": face["det_score"],
                }
            )
        if progress_callback:
            progress_callback(processed_files, total_files)
    if not embeddings:
        return False, "No faces found in indexed photos."

    matrix = np.vstack(embeddings).astype(np.float32)
    index = faiss.IndexFlatIP(matrix.shape[1])
    index.add(matrix)

    _ensure_dir(os.path.dirname(index_path))
    faiss.write_index(index, index_path)

    metadata = {
        "version": 1,
        "metric": "cosine_similarity",
        "files": _file_signature(candidate_paths),
        "vectors": vectors,
    }
    with open(metadata_path, "w", encoding="utf-8") as handle:
        json.dump(metadata, handle, indent=2)
    return True, None


def _append_to_faiss_index(candidate_paths, index_path, metadata_path):
    if not candidate_paths:
        return True, None

    metadata = {
        "version": 1,
        "metric": "cosine_similarity",
        "files": [],
        "vectors": [],
    }
    index = None
    if os.path.exists(index_path) and os.path.exists(metadata_path):
        index = faiss.read_index(index_path)
        with open(metadata_path, "r", encoding="utf-8") as handle:
            metadata = json.load(handle)

    embeddings = []
    vectors = []
    for filename, candidate_path in candidate_paths:
        faces = _extract_face_embeddings(candidate_path)
        for face in faces:
            embeddings.append(face["embedding"])
            vectors.append(
                {
                    "filename": filename,
                    "bbox": face["bbox"],
                    "det_score": face["det_score"],
                }
            )

    if not embeddings:
        return False, "No faces found in uploaded photos."

    matrix = np.vstack(embeddings).astype(np.float32)
    if index is None:
        index = faiss.IndexFlatIP(matrix.shape[1])
    if index.d != matrix.shape[1]:
        return False, "Embedding dimension mismatch while updating index."

    index.add(matrix)

    signature_map = {row["filename"]: row for row in metadata.get("files", [])}
    for filename, path in candidate_paths:
        stat = os.stat(path)
        signature_map[filename] = {
            "filename": filename,
            "mtime_ns": stat.st_mtime_ns,
            "size": stat.st_size,
        }

    metadata["files"] = sorted(signature_map.values(), key=lambda row: row["filename"].lower())
    metadata["vectors"] = metadata.get("vectors", []) + vectors

    _ensure_dir(os.path.dirname(index_path))
    faiss.write_index(index, index_path)
    with open(metadata_path, "w", encoding="utf-8") as handle:
        json.dump(metadata, handle, indent=2)
    return True, None


def _run_event_index_job(photographer_id, event_id):
    try:
        photo_dir = _event_photo_dir(photographer_id, event_id)
        _ensure_dir(photo_dir)
        files = [
            f for f in os.listdir(photo_dir)
            if os.path.splitext(f)[1].lower() in ALLOWED_EXTENSIONS
        ]
        files.sort(key=lambda name: name.lower())
        candidate_paths = [(name, os.path.join(photo_dir, name)) for name in files]
        _set_index_job_status(
            photographer_id,
            event_id,
            state="running",
            error="",
            processed_files=0,
            total_files=len(candidate_paths),
            indexed_files=0,
        )
        if not candidate_paths:
            _set_index_job_status(
                photographer_id,
                event_id,
                state="idle",
                indexed_files=0,
                processed_files=0,
                total_files=0,
                error="",
            )
            return

        index_path, metadata_path = _index_paths_event(photographer_id, event_id)
        def _progress(processed_files, total_files):
            _set_index_job_status(
                photographer_id,
                event_id,
                state="running",
                processed_files=processed_files,
                total_files=total_files,
            )

        ok, error = _build_faiss_index(candidate_paths, index_path, metadata_path, progress_callback=_progress)
        if not ok:
            _set_index_job_status(
                photographer_id,
                event_id,
                state="failed",
                indexed_files=0,
                processed_files=0,
                total_files=len(candidate_paths),
                error=error or "Index build failed.",
            )
            return

        _set_index_job_status(
            photographer_id,
            event_id,
            state="ready",
            indexed_files=len(candidate_paths),
            processed_files=len(candidate_paths),
            total_files=len(candidate_paths),
            error="",
        )
    except Exception as exc:
        app.logger.exception("Background event index build failed event_id=%s", event_id)
        _set_index_job_status(
            photographer_id,
            event_id,
            state="failed",
            indexed_files=0,
            processed_files=0,
            total_files=0,
            error=str(exc),
        )


def _start_event_index_job(photographer_id, event_id):
    current = _get_index_job_status(photographer_id, event_id)
    if current.get("state") == "running":
        return current

    _set_index_job_status(
        photographer_id,
        event_id,
        state="queued",
        processed_files=0,
        total_files=0,
    )
    worker = Thread(
        target=_run_event_index_job,
        args=(photographer_id, event_id),
        daemon=True,
        name=f"index-{photographer_id}-{event_id}",
    )
    worker.start()
    return _get_index_job_status(photographer_id, event_id)


def _load_or_build_faiss_index(candidate_paths, index_path, metadata_path):
    signature = _file_signature(candidate_paths)
    should_rebuild = True
    metadata = None
    if os.path.exists(index_path) and os.path.exists(metadata_path):
        with open(metadata_path, "r", encoding="utf-8") as handle:
            metadata = json.load(handle)
        if metadata.get("files") == signature:
            should_rebuild = False

    if should_rebuild:
        ok, error = _build_faiss_index(candidate_paths, index_path, metadata_path)
        if not ok:
            return None, None, error
        with open(metadata_path, "r", encoding="utf-8") as handle:
            metadata = json.load(handle)

    index = faiss.read_index(index_path)
    vectors = metadata.get("vectors", [])
    if index.ntotal != len(vectors):
        ok, error = _build_faiss_index(candidate_paths, index_path, metadata_path)
        if not ok:
            return None, None, error
        with open(metadata_path, "r", encoding="utf-8") as handle:
            metadata = json.load(handle)
        index = faiss.read_index(index_path)
    return index, metadata, None


def _load_ready_faiss_index(candidate_paths, index_path, metadata_path):
    if not os.path.exists(index_path) or not os.path.exists(metadata_path):
        return None, None, "Index not ready. Upload photos and wait for indexing to finish."

    with open(metadata_path, "r", encoding="utf-8") as handle:
        metadata = json.load(handle)
    if metadata.get("files") != _file_signature(candidate_paths):
        return None, None, "Index is outdated. Please wait for background indexing."

    index = faiss.read_index(index_path)
    vectors = metadata.get("vectors", [])
    if index.ntotal != len(vectors):
        return None, None, "Index is being refreshed. Please try again shortly."
    return index, metadata, None


def _best_face(faces):
    if not faces:
        return None
    return max(
        faces,
        key=lambda item: ((item["bbox"][2] - item["bbox"][0]) * (item["bbox"][3] - item["bbox"][1])) if len(item["bbox"]) == 4 else item["det_score"],
    )


def _parse_threshold(value, default=0.65):
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return default
    return max(0.0, min(1.0, parsed))


def _find_best_match(upload_path, candidate_paths, index_path=None, metadata_path=None, confidence_threshold=0.65):
    if not _insightface_available():
        return None, None, [], "InsightFace/FAISS dependencies are not available."
    if not index_path or not metadata_path:
        return None, None, [], "Index paths are not configured."

    index, metadata, index_error = _load_ready_faiss_index(candidate_paths, index_path, metadata_path)
    if index_error:
        return None, None, [], index_error
    app.logger.info(
        "Matching selfie against %d event photos with threshold=%.2f",
        len(candidate_paths),
        confidence_threshold,
    )
    selfie_faces = _extract_face_embeddings(upload_path)
    query_face = _best_face(selfie_faces)
    if not query_face:
        return None, None, [], "No face found in the uploaded image."

    query_vector = query_face["embedding"].reshape(1, -1).astype(np.float32)
    search_k = min(200, index.ntotal)
    scores, ids = index.search(query_vector, search_k)

    by_filename = {}
    vectors = metadata.get("vectors", [])
    for score, idx in zip(scores[0], ids[0]):
        if idx < 0:
            continue
        score_value = float(score)
        vector_meta = vectors[idx]
        filename = vector_meta["filename"]
        confidence = max(0.0, min(1.0, (score_value + 1.0) / 2.0))
        current = by_filename.get(filename)
        if current is None or confidence > current["confidence"]:
            by_filename[filename] = {
                "filename": filename,
                "confidence": round(confidence, 4),
                "similarity": round(score_value, 4),
            }

    all_matches = sorted(by_filename.values(), key=lambda row: row["confidence"], reverse=True)
    if not all_matches:
        return None, None, [], "No close face matches found."

    matches = [row for row in all_matches if row["confidence"] >= confidence_threshold]

    if not matches:
        app.logger.info(
            "No matches above threshold %.2f. Top candidates: %s",
            confidence_threshold,
            [
                {"filename": row["filename"], "confidence": row["confidence"]}
                for row in all_matches[:10]
            ],
        )
        return None, None, [], "No close face matches found."
    app.logger.info(
        "Matched photos (%d): %s",
        len(matches),
        [{"filename": row["filename"], "confidence": row["confidence"]} for row in matches[:20]],
    )
    best = matches[0]
    return best["filename"], best["confidence"], matches, None


def _ensure_dir(path):
    os.makedirs(path, exist_ok=True)


def _load_events():
    _ensure_dir(EVENTS_DIR)
    if not os.path.exists(EVENTS_FILE):
        return []
    with open(EVENTS_FILE, "r", encoding="utf-8") as handle:
        return json.load(handle)


def _save_events(events):
    _ensure_dir(EVENTS_DIR)
    with open(EVENTS_FILE, "w", encoding="utf-8") as handle:
        json.dump(events, handle, indent=2)


def _photographer_dir(photographer_id):
    return os.path.join(EVENTS_DIR, photographer_id)


def _events_file(photographer_id):
    return os.path.join(_photographer_dir(photographer_id), "events.json")


def _load_events_for(photographer_id):
    _ensure_dir(_photographer_dir(photographer_id))
    path = _events_file(photographer_id)
    if not os.path.exists(path):
        return []
    with open(path, "r", encoding="utf-8") as handle:
        return json.load(handle)


def _save_events_for(photographer_id, events):
    _ensure_dir(_photographer_dir(photographer_id))
    with open(_events_file(photographer_id), "w", encoding="utf-8") as handle:
        json.dump(events, handle, indent=2)


def _load_photographers():
    _ensure_dir(EVENTS_DIR)
    if not os.path.exists(PHOTOGRAPHERS_FILE):
        return []
    with open(PHOTOGRAPHERS_FILE, "r", encoding="utf-8") as handle:
        return json.load(handle)


def _save_photographers(photographers):
    _ensure_dir(EVENTS_DIR)
    with open(PHOTOGRAPHERS_FILE, "w", encoding="utf-8") as handle:
        json.dump(photographers, handle, indent=2)


def _find_photographer_by_username(username):
    photographers = _load_photographers()
    for photographer in photographers:
        if photographer["username"].lower() == username.lower():
            return photographer
    return None


def _find_photographer_by_id(photographer_id):
    photographers = _load_photographers()
    for photographer in photographers:
        if photographer["id"] == photographer_id:
            return photographer
    return None


def _find_event(event_id, photographer_id=None):
    if photographer_id:
        events = _load_events_for(photographer_id)
        for event in events:
            if event["id"] == event_id:
                return event
        return None

    photographers = _load_photographers()
    for photographer in photographers:
        events = _load_events_for(photographer["id"])
        for event in events:
            if event["id"] == event_id:
                return event, photographer["id"]
    return None, None


def _generate_code():
    return f"{secrets.randbelow(1000000):06d}"


def _event_photo_dir(photographer_id, event_id):
    return os.path.join(_photographer_dir(photographer_id), event_id, "photos")


def _event_upload_dir(photographer_id, event_id):
    return os.path.join(_photographer_dir(photographer_id), event_id, "uploads")


def _photographer_logged_in():
    return session.get("photographer_logged_in", False) and session.get("photographer_id")


def _require_photographer():
    if not _photographer_logged_in():
        return jsonify(error="Photographer login required."), 403
    return None


def _current_photographer_id():
    return session.get("photographer_id")


@app.route("/")
def index():
    return render_template("landing.html")


@app.route("/photographer")
def photographer_page():
    return render_template(
        "photographer.html",
        logged_in=_photographer_logged_in(),
        events=_load_events_for(_current_photographer_id()) if _photographer_logged_in() else [],
        error=request.args.get("error", ""),
        success=request.args.get("success", ""),
    )


@app.route("/customer")
def customer_page():
    return render_template("customer.html", event_id="")


@app.route("/photographer/login", methods=["POST"])
def photographer_login():
    username = request.form.get("username", "").strip()
    password = request.form.get("password", "")
    photographer = _find_photographer_by_username(username)
    if not photographer or not check_password_hash(photographer["password_hash"], password):
        return redirect(url_for("photographer_page", error="Invalid credentials"))
    session["photographer_logged_in"] = True
    session["photographer_id"] = photographer["id"]
    return redirect(url_for("photographer_page"))


@app.route("/photographer/signup", methods=["POST"])
def photographer_signup():
    client_name = request.form.get("client_name", "").strip()
    username = request.form.get("username", "").strip()
    password = request.form.get("password", "")
    if not client_name or not username or not password:
        return redirect(url_for("photographer_page", error="All fields are required"))
    if _find_photographer_by_username(username):
        return redirect(url_for("photographer_page", error="Username already exists"))

    photographers = _load_photographers()
    photographer_id = uuid.uuid4().hex[:10]
    photographers.append(
        {
            "id": photographer_id,
            "client_name": client_name,
            "username": username,
            "password_hash": generate_password_hash(password),
        }
    )
    _save_photographers(photographers)
    _ensure_dir(_photographer_dir(photographer_id))

    session["photographer_logged_in"] = True
    session["photographer_id"] = photographer_id
    return redirect(url_for("photographer_page", success="Account created"))


@app.route("/photographer/logout", methods=["POST"])
def photographer_logout():
    session.pop("photographer_logged_in", None)
    session.pop("photographer_id", None)
    return redirect(url_for("photographer_page"))


@app.route("/history")
def history_page():
    if not _photographer_logged_in():
        return redirect(url_for("photographer_page"))
    events = _load_events_for(_current_photographer_id())
    return render_template("history.html", events=events)


@app.route("/event/<event_id>")
def event_page(event_id):
    return render_template("customer.html", event_id=event_id)


@app.route("/database/<path:filename>")
def database_file(filename):
    return send_from_directory(DB_DIR, filename)


@app.route("/uploads/<path:filename>")
def uploaded_file(filename):
    return send_from_directory(UPLOAD_DIR, filename)


@app.route("/events/<event_id>/photos/<path:filename>")
def event_photo_file(event_id, filename):
    code = request.args.get("code", "")
    event, photographer_id = _find_event(event_id)
    if not event:
        return jsonify(error="Event not found."), 404
    if event["code"] != code:
        return jsonify(error="Invalid access code."), 403
    return send_from_directory(_event_photo_dir(photographer_id, event_id), filename)


@app.route("/events/<event_id>/uploads/<path:filename>")
def event_upload_file(event_id, filename):
    event, photographer_id = _find_event(event_id)
    if not event:
        return jsonify(error="Event not found."), 404
    return send_from_directory(_event_upload_dir(photographer_id, event_id), filename)


@app.route("/database/list", methods=["GET"])
def list_database_images():
    _ensure_dir(DB_DIR)
    files = [
        f for f in os.listdir(DB_DIR)
        if os.path.splitext(f)[1].lower() in ALLOWED_EXTENSIONS
    ]
    files.sort(key=lambda name: name.lower())
    return jsonify(
        images=[
            {"filename": name, "url": f"/database/{name}"}
            for name in files
        ]
    )


@app.route("/events", methods=["POST"])
def create_event():
    auth_error = _require_photographer()
    if auth_error:
        return auth_error
    payload = request.get_json(silent=True) or {}
    name = request.form.get("name") or payload.get("name")
    if not name:
        return jsonify(error="Event name is required."), 400

    photographer_id = _current_photographer_id()
    events = _load_events_for(photographer_id)
    event_id = uuid.uuid4().hex[:8]
    code = _generate_code()
    events.append(
        {"id": event_id, "name": name, "code": code}
    )
    _save_events_for(photographer_id, events)

    _ensure_dir(_event_photo_dir(photographer_id, event_id))
    _ensure_dir(_event_upload_dir(photographer_id, event_id))

    return jsonify(
        event_id=event_id,
        code=code,
        link=f"{request.host_url.rstrip('/')}/event/{event_id}",
        link_path=f"/event/{event_id}",
    )


@app.route("/events/<event_id>/photos", methods=["GET"])
def list_event_photos(event_id):
    event, photographer_id = _find_event(event_id)
    if not event:
        return jsonify(error="Event not found."), 404
    code = request.args.get("code", "")
    if event["code"] != code:
        return jsonify(error="Invalid access code."), 403

    photo_dir = _event_photo_dir(photographer_id, event_id)
    _ensure_dir(photo_dir)
    page = max(1, int(request.args.get("page", 1) or 1))
    limit = min(200, max(1, int(request.args.get("limit", 60) or 60)))
    files = [
        f for f in os.listdir(photo_dir)
        if os.path.splitext(f)[1].lower() in ALLOWED_EXTENSIONS
    ]
    files.sort(key=lambda name: name.lower())
    total = len(files)
    total_pages = max(1, (total + limit - 1) // limit)
    if page > total_pages:
        page = total_pages
    start = (page - 1) * limit
    end = start + limit
    paged_files = files[start:end]
    return jsonify(
        images=[
            {
                "filename": name,
                "url": f"/events/{event_id}/photos/{name}?code={code}",
            }
            for name in paged_files
        ],
        page=page,
        limit=limit,
        total=total,
        total_pages=total_pages,
        has_next=page < total_pages,
        has_prev=page > 1,
    )


@app.route("/events/<event_id>/photos/upload", methods=["POST"])
def upload_event_photos(event_id):
    print("upload_event_photos")
    if not _insightface_available():
        return jsonify(error="InsightFace/FAISS dependencies are not available."), 500

    photographer_id = _current_photographer_id()
    event = _find_event(event_id, photographer_id=photographer_id)
    if not event:
        return jsonify(error="Event not found."), 404
    auth_error = _require_photographer()
    if auth_error:
        return auth_error
    files = request.files.getlist("files")
    if not files:
        return jsonify(error="No files selected."), 400

    photo_dir = _event_photo_dir(photographer_id, event_id)
    _ensure_dir(photo_dir)

    saved_files = []
    total_images = 0
    processed_images = 0
    skipped_images = 0
    failed_images = 0
    progress_log_step = 25

    for file in files:
        if file.filename == "":
            skipped_images += 1
            continue
        ext = os.path.splitext(file.filename)[1].lower()
        if ext in ZIP_EXTENSIONS:
            try:
                with zipfile.ZipFile(file.stream) as archive:
                    total_images += len(_safe_zip_members(archive.namelist()))
            except zipfile.BadZipFile:
                return jsonify(error="Invalid ZIP file."), 400
            finally:
                try:
                    file.stream.seek(0)
                except (AttributeError, OSError):
                    pass
        elif _is_allowed(file.filename):
            total_images += 1
        else:
            skipped_images += 1

    app.logger.info(
        "Event upload started event_id=%s total_images=%d",
        event_id,
        total_images,
    )

    for file in files:
        if file.filename == "":
            continue
        ext = os.path.splitext(file.filename)[1].lower()
        if ext in ZIP_EXTENSIONS:
            try:
                with zipfile.ZipFile(file.stream) as archive:
                    members = _safe_zip_members(archive.namelist())
                    for member in members:
                        safe_name = _safe_filename(os.path.basename(member))
                        if os.path.exists(os.path.join(photo_dir, safe_name)):
                            base, ext = os.path.splitext(safe_name)
                            safe_name = f"{base}-{uuid.uuid4().hex[:6]}{ext}"
                        with archive.open(member) as src:
                            target_path = os.path.join(photo_dir, safe_name)
                            with open(target_path, "wb") as dest:
                                dest.write(src.read())
                        saved_files.append(safe_name)
                        processed_images += 1
                        if processed_images % progress_log_step == 0 or processed_images == total_images:
                            app.logger.info(
                                "Event upload progress event_id=%s processed=%d/%d saved=%d skipped=%d failed=%d",
                                event_id,
                                processed_images,
                                total_images,
                                len(saved_files),
                                skipped_images,
                                failed_images,
                            )
            except zipfile.BadZipFile:
                return jsonify(error="Invalid ZIP file."), 400
            continue

        if not _is_allowed(file.filename):
            skipped_images += 1
            continue

        safe_name = _safe_filename(file.filename)
        if os.path.exists(os.path.join(photo_dir, safe_name)):
            base, ext = os.path.splitext(safe_name)
            safe_name = f"{base}-{uuid.uuid4().hex[:6]}{ext}"

        save_path = os.path.join(photo_dir, safe_name)
        try:
            file.save(save_path)
            saved_files.append(safe_name)
        except OSError:
            failed_images += 1
            processed_images += 1
            app.logger.exception("Failed to save uploaded image event_id=%s filename=%s", event_id, file.filename)
            continue

        processed_images += 1
        if processed_images % progress_log_step == 0 or processed_images == total_images:
            app.logger.info(
                "Event upload progress event_id=%s processed=%d/%d saved=%d skipped=%d failed=%d",
                event_id,
                processed_images,
                total_images,
                len(saved_files),
                skipped_images,
                failed_images,
            )

    if not saved_files:
        app.logger.info(
            "Event upload finished with no saved files event_id=%s processed=%d/%d skipped=%d failed=%d",
            event_id,
            processed_images,
            total_images,
            skipped_images,
            failed_images,
        )
        return jsonify(error="No valid images found in upload."), 400

    index_status = _start_event_index_job(photographer_id, event_id)

    app.logger.info(
        "Event upload complete event_id=%s processed=%d/%d saved=%d skipped=%d failed=%d",
        event_id,
        processed_images,
        total_images,
        len(saved_files),
        skipped_images,
        failed_images,
    )

    return jsonify(
        saved_files=saved_files,
        indexing=index_status,
        image_urls=[
            f"/events/{event_id}/photos/{name}?code={event['code']}"
            for name in saved_files
        ],
    )


@app.route("/events/<event_id>/index-status", methods=["GET"])
def event_index_status(event_id):
    event, photographer_id = _find_event(event_id)
    if not event:
        return jsonify(error="Event not found."), 404
    code = request.args.get("code", "")
    if event["code"] != code:
        return jsonify(error="Invalid access code."), 403

    return jsonify(_get_index_job_status(photographer_id, event_id))


@app.route("/events/<event_id>/update", methods=["POST"])
def update_event(event_id):
    auth_error = _require_photographer()
    if auth_error:
        return auth_error
    name = request.form.get("name", "").strip()
    if not name:
        return jsonify(error="Event name is required."), 400
    photographer_id = _current_photographer_id()
    events = _load_events_for(photographer_id)
    updated = False
    for event in events:
        if event["id"] == event_id:
            event["name"] = name
            updated = True
            break
    if not updated:
        return jsonify(error="Event not found."), 404
    _save_events_for(photographer_id, events)
    return redirect(url_for("photographer_page"))


@app.route("/upload", methods=["POST"])
def upload():
    if not _insightface_available():
        return jsonify(error="InsightFace/FAISS dependencies are not available."), 500

    if "file" not in request.files:
        return jsonify(error="No file part in the request."), 400

    file = request.files["file"]
    if file.filename == "":
        return jsonify(error="No file selected."), 400
    if not _is_allowed(file.filename):
        return jsonify(error="Only JPG and PNG files are allowed."), 400

    _ensure_dir(UPLOAD_DIR)
    _ensure_dir(DB_DIR)

    ext = os.path.splitext(file.filename)[1].lower()
    upload_name = f"{uuid.uuid4().hex}{ext}"
    upload_path = os.path.join(UPLOAD_DIR, upload_name)
    file.save(upload_path)

    db_files = [
        f for f in os.listdir(DB_DIR)
        if os.path.splitext(f)[1].lower() in ALLOWED_EXTENSIONS
    ]
    if not db_files:
        return jsonify(error="No images found in the database folder."), 400

    candidate_paths = [(filename, os.path.join(DB_DIR, filename)) for filename in db_files]
    index_path, metadata_path = _index_paths_global()
    confidence_threshold = _parse_threshold(request.form.get("threshold"), default=0.65)
    best_match, confidence, matches, match_error = _find_best_match(
        upload_path,
        candidate_paths,
        index_path=index_path,
        metadata_path=metadata_path,
        confidence_threshold=confidence_threshold,
    )
    if match_error:
        return jsonify(error=match_error), 400

    return jsonify(
        best_match=best_match,
        confidence=round(confidence, 4),
        match_image_url=f"/database/{best_match}",
        uploaded_image_url=f"/uploads/{upload_name}",
        matcher=_active_matcher_name(),
        threshold=confidence_threshold,
        matches=[
            {
                "filename": row["filename"],
                "confidence": row["confidence"],
                "match_image_url": f"/database/{row['filename']}",
            }
            for row in matches
        ],
    )


@app.route("/database/upload", methods=["POST"])
def upload_to_database():
    if not _insightface_available():
        return jsonify(error="InsightFace/FAISS dependencies are not available."), 500

    if "file" not in request.files:
        return jsonify(error="No file part in the request."), 400

    file = request.files["file"]
    if file.filename == "":
        return jsonify(error="No file selected."), 400
    if not _is_allowed(file.filename):
        return jsonify(error="Only JPG and PNG files are allowed."), 400

    _ensure_dir(DB_DIR)

    safe_name = _safe_filename(file.filename)
    if os.path.exists(os.path.join(DB_DIR, safe_name)):
        base, ext = os.path.splitext(safe_name)
        safe_name = f"{base}-{uuid.uuid4().hex[:6]}{ext}"

    save_path = os.path.join(DB_DIR, safe_name)
    file.save(save_path)

    all_files = [
        f for f in os.listdir(DB_DIR)
        if os.path.splitext(f)[1].lower() in ALLOWED_EXTENSIONS
    ]
    candidate_paths = [(filename, os.path.join(DB_DIR, filename)) for filename in all_files]
    if candidate_paths:
        index_path, metadata_path = _index_paths_global()
        _, _, index_error = _load_or_build_faiss_index(candidate_paths, index_path, metadata_path)
        if index_error:
            return jsonify(error=f"Index build failed: {index_error}"), 400

    return jsonify(
        filename=safe_name,
        image_url=f"/database/{safe_name}",
    )


@app.route("/events/<event_id>/login", methods=["POST"])
def login_event(event_id):
    event, _ = _find_event(event_id)
    if not event:
        return jsonify(error="Event not found."), 404
    payload = request.get_json(silent=True) or {}
    code = request.form.get("code") or payload.get("code") or ""
    if event["code"] != code:
        return jsonify(error="Invalid access code."), 403
    return jsonify(success=True)


@app.route("/events/<event_id>/match", methods=["POST"])
def match_event(event_id):
    if not _insightface_available():
        return jsonify(error="InsightFace/FAISS dependencies are not available."), 500

    event, photographer_id = _find_event(event_id)
    if not event:
        return jsonify(error="Event not found."), 404

    if "file" not in request.files:
        return jsonify(error="No file part in the request."), 400

    code = request.form.get("code", "")
    if event["code"] != code:
        return jsonify(error="Invalid access code."), 403

    file = request.files["file"]
    if file.filename == "":
        return jsonify(error="No file selected."), 400
    if not _is_allowed(file.filename):
        return jsonify(error="Only JPG and PNG files are allowed."), 400

    upload_dir = _event_upload_dir(photographer_id, event_id)
    _ensure_dir(upload_dir)

    ext = os.path.splitext(file.filename)[1].lower()
    upload_name = f"{uuid.uuid4().hex}{ext}"
    upload_path = os.path.join(upload_dir, upload_name)
    file.save(upload_path)

    photo_dir = _event_photo_dir(photographer_id, event_id)
    _ensure_dir(photo_dir)
    db_files = [
        f for f in os.listdir(photo_dir)
        if os.path.splitext(f)[1].lower() in ALLOWED_EXTENSIONS
    ]
    if not db_files:
        return jsonify(error="No images found in this event."), 400

    candidate_paths = [(filename, os.path.join(photo_dir, filename)) for filename in db_files]
    index_path, metadata_path = _index_paths_event(photographer_id, event_id)
    confidence_threshold = _parse_threshold(request.form.get("threshold"), default=0.65)
    best_match, confidence, matches, match_error = _find_best_match(
        upload_path,
        candidate_paths,
        index_path=index_path,
        metadata_path=metadata_path,
        confidence_threshold=confidence_threshold,
    )
    if match_error:
        if "database images" in match_error:
            match_error = "No faces found in event images."
        return jsonify(error=match_error), 400

    return jsonify(
        best_match=best_match,
        confidence=round(confidence, 4),
        match_image_url=f"/events/{event_id}/photos/{best_match}?code={code}",
        uploaded_image_url=f"/events/{event_id}/uploads/{upload_name}",
        matcher=_active_matcher_name(),
        threshold=confidence_threshold,
        matches=[
            {
                "filename": row["filename"],
                "confidence": row["confidence"],
                "match_image_url": f"/events/{event_id}/photos/{row['filename']}?code={code}",
            }
            for row in matches
        ],
    )


if __name__ == "__main__":
    app.run(debug=True)
