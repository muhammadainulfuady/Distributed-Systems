import hashlib
import hmac
import json
import math
import os
import secrets
import sqlite3
import subprocess
import sys
import threading
import time
from email.parser import BytesParser
from email.policy import default
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

import cv2
import numpy as np

# PATH MODEL & DATABASE
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
MODELOC = os.path.join(BASE_DIR, "Models")
DB_PATH = os.path.join(BASE_DIR, "users.db")

# KONFIGURASI CACHE, MPI, RATE LIMIT, CONCURRENCY, & AUTH
CACHE = {}
CACHE_LOCK = threading.Lock()
CACHE_TTL = 300  # detik
CACHE_STATS = {"hit": 0, "miss": 0}

RATE_LIMIT_MAX_REQUESTS = int(os.getenv("RATE_LIMIT_MAX_REQUESTS", "10"))
RATE_LIMIT_WINDOW_SECONDS = int(os.getenv("RATE_LIMIT_WINDOW_SECONDS", "60"))
RATE_LIMIT_STORE = {}  # client_key -> list[timestamp]
RATE_LIMIT_LOCK = threading.Lock()
RATE_LIMIT_STATS = {"allowed": 0, "blocked": 0}

MAX_CONCURRENT_COMPUTE = int(os.getenv("MAX_CONCURRENT_COMPUTE", "2"))
CONCURRENCY_TIMEOUT_SECONDS = int(os.getenv("CONCURRENCY_TIMEOUT_SECONDS", "10"))
COMPUTE_SEMAPHORE = threading.Semaphore(MAX_CONCURRENT_COMPUTE)
CONCURRENCY_LOCK = threading.Lock()
CONCURRENCY_STATS = {"active": 0, "queued": 0, "max_active_seen": 0, "rejected": 0}

MPI_PROCESS_COUNT = int(os.getenv("MPI_PROCESS_COUNT", "3"))
MPI_TIMEOUT = int(os.getenv("MPI_TIMEOUT", "120"))
TOKEN_TTL = int(os.getenv("TOKEN_TTL", "86400"))  # 24 jam
REQUIRE_AUTH = os.getenv("REQUIRE_AUTH", "1") == "1"
MAX_BODY_BYTES = int(os.getenv("MAX_BODY_BYTES", str(10 * 1024 * 1024)))  # 10 MB

# Load model.
cfg = np.load(os.path.join(MODELOC, "config.npy"), allow_pickle=True).item()
K = int(cfg.get("best_k", cfg.get("k", 5)))
model_name = cfg.get("model_name", cfg.get("model", "m1"))
MODEL_VERSION = f"{model_name}-k{K}"

print(f"Model aktif: {model_name}, K={K}, MPI proses: {MPI_PROCESS_COUNT}")


# === DATABASE & AUTHENTICATION (BUILT-IN SQLITE3 + HASHLIB) ===

def init_db():
    """Inisialisasi tabel users dan sessions di SQLite."""
    with sqlite3.connect(DB_PATH, timeout=10) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT UNIQUE NOT NULL,
                password_hash TEXT NOT NULL,
                salt TEXT NOT NULL,
                created_at REAL NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS sessions (
                token TEXT PRIMARY KEY,
                user_id INTEGER NOT NULL,
                expires_at REAL NOT NULL,
                FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE
            )
            """
        )
        conn.commit()


def hash_password(password, salt=None):
    """Hash password menggunakan PBKDF2-HMAC-SHA256."""
    if salt is None:
        salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt.encode("utf-8"), 100_000
    ).hex()
    return digest, salt


def register_user(username, password):
    username = (username or "").strip()
    if len(username) < 3:
        raise ValueError("Username minimal 3 karakter")
    if not password or len(password) < 6:
        raise ValueError("Password minimal 6 karakter")

    pw_hash, salt = hash_password(password)
    try:
        with sqlite3.connect(DB_PATH, timeout=10) as conn:
            cursor = conn.execute(
                "INSERT INTO users (username, password_hash, salt, created_at) VALUES (?, ?, ?, ?)",
                (username, pw_hash, salt, time.time()),
            )
            conn.commit()
            return {"id": cursor.lastrowid, "username": username}
    except sqlite3.IntegrityError:
        raise ValueError("Username sudah terdaftar")


def authenticate_user(username, password):
    username = (username or "").strip()
    if not username or not password:
        raise ValueError("Username dan password wajib diisi")

    with sqlite3.connect(DB_PATH, timeout=10) as conn:
        row = conn.execute(
            "SELECT id, username, password_hash, salt FROM users WHERE username = ?",
            (username,),
        ).fetchone()
        if not row:
            return None

        user_id, db_username, db_hash, salt = row
        candidate_hash, _ = hash_password(password, salt)
        if not hmac.compare_digest(candidate_hash, db_hash):
            return None

        token = secrets.token_urlsafe(32)
        expires_at = time.time() + TOKEN_TTL
        conn.execute(
            "INSERT INTO sessions (token, user_id, expires_at) VALUES (?, ?, ?)",
            (token, user_id, expires_at),
        )
        conn.commit()
        return {
            "token": token,
            "expires_at": expires_at,
            "user": {"id": user_id, "username": db_username},
        }


def get_user_by_token(token):
    if not token:
        return None
    now = time.time()
    with sqlite3.connect(DB_PATH, timeout=10) as conn:
        conn.execute("DELETE FROM sessions WHERE expires_at <= ?", (now,))
        row = conn.execute(
            """
            SELECT u.id, u.username, s.expires_at
            FROM sessions s
            JOIN users u ON u.id = s.user_id
            WHERE s.token = ? AND s.expires_at > ?
            """,
            (token, now),
        ).fetchone()
        conn.commit()
        if not row:
            return None
        return {"id": row[0], "username": row[1], "expires_at": row[2]}


def revoke_token(token):
    if not token:
        return
    with sqlite3.connect(DB_PATH, timeout=10) as conn:
        conn.execute("DELETE FROM sessions WHERE token = ?", (token,))
        conn.commit()


# === CACHING & VALIDASI ===

def normalize_fitur(fitur):
    if not isinstance(fitur, list) or len(fitur) != 16:
        raise ValueError("Fitur harus berupa list berisi 16 angka")

    normalized = []
    for value in fitur:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError("Setiap nilai fitur harus numerik")
        number = float(value)
        if not math.isfinite(number):
            raise ValueError("Nilai fitur harus finite")
        normalized.append(number)
    return normalized


def cache_key(fitur):
    raw = json.dumps(
        {"model": MODEL_VERSION, "fitur": fitur},
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(raw.encode()).hexdigest()


def cache_get(key):
    with CACHE_LOCK:
        item = CACHE.get(key)
        if not item:
            CACHE_STATS["miss"] += 1
            return None
        value, ts = item
        if CACHE_TTL and time.time() - ts > CACHE_TTL:
            del CACHE[key]
            CACHE_STATS["miss"] += 1
            return None
        CACHE_STATS["hit"] += 1
        return value


def cache_set(key, value):
    with CACHE_LOCK:
        CACHE[key] = (value, time.time())


def cache_info():
    with CACHE_LOCK:
        expired_keys = [
            k for k, (_, ts) in CACHE.items() if CACHE_TTL and time.time() - ts > CACHE_TTL
        ]
        for k in expired_keys:
            del CACHE[k]
        return {
            "size": len(CACHE),
            "ttl_seconds": CACHE_TTL,
            "hits": CACHE_STATS["hit"],
            "misses": CACHE_STATS["miss"],
        }


# === RATE LIMITING (SLIDING WINDOW) & CONCURRENCY CONTROL (SEMAPHORE) ===

def check_rate_limit(client_key):
    """Periksa batas request per client menggunakan algoritma Sliding Window."""
    now = time.time()
    cutoff = now - RATE_LIMIT_WINDOW_SECONDS

    with RATE_LIMIT_LOCK:
        # Bersihkan timestamp lama di luar window
        timestamps = [ts for ts in RATE_LIMIT_STORE.get(client_key, []) if ts > cutoff]
        if len(timestamps) >= RATE_LIMIT_MAX_REQUESTS:
            RATE_LIMIT_STORE[client_key] = timestamps
            RATE_LIMIT_STATS["blocked"] += 1
            retry_after = max(1, int(math.ceil(RATE_LIMIT_WINDOW_SECONDS - (now - timestamps[0]))))
            return False, retry_after, 0

        timestamps.append(now)
        RATE_LIMIT_STORE[client_key] = timestamps
        RATE_LIMIT_STATS["allowed"] += 1
        remaining = max(0, RATE_LIMIT_MAX_REQUESTS - len(timestamps))
        return True, 0, remaining


def rate_limit_info():
    now = time.time()
    cutoff = now - RATE_LIMIT_WINDOW_SECONDS
    with RATE_LIMIT_LOCK:
        active_clients = 0
        for key in list(RATE_LIMIT_STORE.keys()):
            valid = [ts for ts in RATE_LIMIT_STORE[key] if ts > cutoff]
            if valid:
                RATE_LIMIT_STORE[key] = valid
                active_clients += 1
            else:
                del RATE_LIMIT_STORE[key]
        return {
            "max_requests": RATE_LIMIT_MAX_REQUESTS,
            "window_seconds": RATE_LIMIT_WINDOW_SECONDS,
            "active_clients": active_clients,
            "allowed_total": RATE_LIMIT_STATS["allowed"],
            "blocked_total": RATE_LIMIT_STATS["blocked"],
        }


def concurrency_info():
    with CONCURRENCY_LOCK:
        return {
            "max_concurrent": MAX_CONCURRENT_COMPUTE,
            "queue_timeout_seconds": CONCURRENCY_TIMEOUT_SECONDS,
            "active": CONCURRENCY_STATS["active"],
            "queued": CONCURRENCY_STATS["queued"],
            "max_active_seen": CONCURRENCY_STATS["max_active_seen"],
            "rejected_total": CONCURRENCY_STATS["rejected"],
        }


# === EKSTRAKSI FITUR & EKSEKUSI MPI ===

def run_mpi_prediction(fitur):
    """Menjalankan worker MPI sebagai proses terdistribusi dan mengambil JSON hasilnya."""
    fitur_arg = json.dumps(fitur)
    cmd = [
        "mpiexec",
        "-n",
        str(MPI_PROCESS_COUNT),
        sys.executable,
        "run_mpi_cli.py",
        fitur_arg,
    ]
    try:
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            check=True,
            cwd=BASE_DIR,
            timeout=MPI_TIMEOUT,
        )
    except subprocess.CalledProcessError as e:
        err_text = (e.stderr or "") + (e.stdout or "")
        if "mpi4py" in err_text or "DLL load failed" in err_text:
            fallback_cmd = [
                sys.executable,
                "run_mpi_cli.py",
                "--fallback-mp",
                str(MPI_PROCESS_COUNT),
                fitur_arg,
            ]
            result = subprocess.run(
                fallback_cmd,
                capture_output=True,
                text=True,
                check=True,
                cwd=BASE_DIR,
                timeout=MPI_TIMEOUT,
            )
        else:
            raise

    stdout = result.stdout.strip()
    if not stdout:
        raise ValueError("Output MPI kosong")
    return json.loads(stdout)


def predict_with_cache(fitur):
    """Cek cache terlebih dahulu; jika MISS, batasi konkurensi lalu jalankan MPI Broadcast."""
    key = cache_key(fitur)
    cached = cache_get(key)
    if cached:
        response = dict(cached)
        response["cache"] = "HIT"
        response["cache_key"] = key[:12]
        response["cache_info"] = cache_info()
        response["concurrency"] = concurrency_info()
        topics = dict(response.get("distributed_topics") or {})
        topics["caching"] = True
        topics["rate_limiting_and_concurrency_control"] = True
        response["distributed_topics"] = topics
        return 200, response

    with CONCURRENCY_LOCK:
        CONCURRENCY_STATS["queued"] += 1

    acquired = COMPUTE_SEMAPHORE.acquire(timeout=CONCURRENCY_TIMEOUT_SECONDS)
    if not acquired:
        with CONCURRENCY_LOCK:
            CONCURRENCY_STATS["queued"] = max(0, CONCURRENCY_STATS["queued"] - 1)
            CONCURRENCY_STATS["rejected"] += 1
        return 503, {
            "error": "Server sedang sibuk memproses antrean klasifikasi lain. Coba lagi beberapa saat.",
            "concurrency": concurrency_info(),
        }

    try:
        with CONCURRENCY_LOCK:
            CONCURRENCY_STATS["queued"] = max(0, CONCURRENCY_STATS["queued"] - 1)
            CONCURRENCY_STATS["active"] += 1
            if CONCURRENCY_STATS["active"] > CONCURRENCY_STATS["max_active_seen"]:
                CONCURRENCY_STATS["max_active_seen"] = CONCURRENCY_STATS["active"]

        started = time.perf_counter()
        response_json = run_mpi_prediction(fitur)
        api_ms = round((time.perf_counter() - started) * 1000, 2)
    finally:
        with CONCURRENCY_LOCK:
            CONCURRENCY_STATS["active"] = max(0, CONCURRENCY_STATS["active"] - 1)
        COMPUTE_SEMAPHORE.release()

    if response_json.get("status") != "ok":
        return 500, response_json

    topics = dict(response_json.get("distributed_topics") or {})
    topics["caching"] = True
    topics["rate_limiting_and_concurrency_control"] = True
    response_json["distributed_topics"] = topics
    response_json["cache"] = "MISS"
    response_json["cache_key"] = key[:12]
    response_json["api_execution_ms"] = api_ms
    response_json["cache_info"] = cache_info()
    response_json["concurrency"] = concurrency_info()
    cache_set(key, dict(response_json))
    return 200, response_json


def ekstrak_16_fitur(img):
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    blur = cv2.GaussianBlur(gray, (5, 5), 0)
    _, biner = cv2.threshold(blur, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)

    contours, _ = cv2.findContours(biner, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not contours:
        raise ValueError("Tidak ditemukan kontur biji dalam gambar")

    cnt = max(contours, key=cv2.contourArea)

    area = cv2.contourArea(cnt)
    perimeter = cv2.arcLength(cnt, True)
    hull = cv2.convexHull(cnt)
    conv_area = cv2.contourArea(hull)

    if len(cnt) < 5:
        raise ValueError("Kontur terlalu kecil untuk fitting ellips")

    ellipse = cv2.fitEllipse(cnt)
    major = max(ellipse[1])
    minor = min(ellipse[1])

    _, _, w, h = cv2.boundingRect(cnt)
    bbox_area = w * h
    pi = math.pi

    Area = area
    Perimeter = perimeter
    MajorAxisLength = major
    MinorAxisLength = minor
    AspectRation = major / minor if minor > 0 else 0
    Eccentricity = math.sqrt(1 - (minor / major) ** 2) if major > 0 else 0
    ConvexArea = conv_area
    EquivDiameter = math.sqrt(4 * area / pi) if area > 0 else 0
    Extent = area / bbox_area if bbox_area > 0 else 0
    Solidity = area / conv_area if conv_area > 0 else 0
    roundness = (4 * pi * area) / (perimeter ** 2) if perimeter > 0 else 0
    Compactness = EquivDiameter / major if major > 0 else 0
    ShapeFactor1 = major / area if area > 0 else 0
    ShapeFactor2 = minor / area if area > 0 else 0
    ShapeFactor3 = area / (((major / 2.0) ** 2) * pi) if major > 0 else 0
    ShapeFactor4 = area / ((major / 2.0) * (minor / 2.0) * pi) if (major * minor) > 0 else 0

    if AspectRation < 1.0 or AspectRation > 2.6:
        raise ValueError("Rasio Dimensi Tidak Wajar (Bukan Biji)")

    if Solidity < 0.90:
        raise ValueError("Object Memiliki rongga atau sudut yang tidak wajar (Bukan Biji)")

    return [
        Area, Perimeter, MajorAxisLength, MinorAxisLength,
        AspectRation, Eccentricity, ConvexArea, EquivDiameter,
        Extent, Solidity, roundness, Compactness,
        ShapeFactor1, ShapeFactor2, ShapeFactor3, ShapeFactor4,
    ]


# === PARSING HTTP REQUEST BUILT-IN ===

def parse_multipart_file(content_type, body_bytes, field_name="gambar"):
    """Ekstrak bytes file dari multipart/form-data tanpa modul cgi."""
    if not content_type or "multipart/form-data" not in content_type.lower():
        return None
    raw_msg = (
        f"Content-Type: {content_type}\r\nMIME-Version: 1.0\r\n\r\n".encode("utf-8")
        + body_bytes
    )
    msg = BytesParser(policy=default).parsebytes(raw_msg)
    if not msg.is_multipart():
        return None
    for part in msg.iter_parts():
        if part.get_param("name", header="content-disposition") == field_name:
            return part.get_payload(decode=True)
    return None


class APIHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def _send_cors_headers(self):
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization")
        self.send_header(
            "Access-Control-Expose-Headers",
            "X-RateLimit-Limit, X-RateLimit-Remaining, X-RateLimit-Window, Retry-After",
        )

    def send_json(self, status_code, payload, extra_headers=None):
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status_code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        if extra_headers:
            for k, v in extra_headers.items():
                self.send_header(k, str(v))
        self._send_cors_headers()
        self.end_headers()
        self.wfile.write(body)

    def _enforce_rate_limit(self, user):
        client_key = f"user:{user['id']}" if user and user.get("id") else f"ip:{self.client_address[0]}"
        allowed, retry_after, remaining = check_rate_limit(client_key)
        headers = {
            "X-RateLimit-Limit": RATE_LIMIT_MAX_REQUESTS,
            "X-RateLimit-Remaining": remaining,
            "X-RateLimit-Window": RATE_LIMIT_WINDOW_SECONDS,
        }
        if not allowed:
            headers["Retry-After"] = retry_after
            self.send_json(
                429,
                {
                    "error": f"Terlalu banyak permintaan. Coba lagi dalam {retry_after} detik.",
                    "retry_after_seconds": retry_after,
                    "rate_limit": {
                        "limit": RATE_LIMIT_MAX_REQUESTS,
                        "remaining": 0,
                        "window_seconds": RATE_LIMIT_WINDOW_SECONDS,
                    },
                },
                extra_headers=headers,
            )
            return None
        return headers

    def _read_body(self):
        raw_len = self.headers.get("Content-Length")
        if not raw_len:
            return b""
        length = int(raw_len)
        if length < 0 or length > MAX_BODY_BYTES:
            raise ValueError("Ukuran payload melebihi batas")
        return self.rfile.read(length)

    def _read_json_body(self):
        raw = self._read_body()
        if not raw:
            return None
        try:
            return json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            return None

    def _decode_uploaded_image(self):
        body = self._read_body()
        file_bytes = parse_multipart_file(self.headers.get("Content-Type"), body, "gambar")
        if not file_bytes:
            return None, (400, {"error": "File gambar tidak ditemukan"})
        nparr = np.frombuffer(file_bytes, np.uint8)
        img = cv2.imdecode(nparr, cv2.IMREAD_COLOR)
        if img is None:
            return None, (400, {"error": "Gambar tidak dapat dibaca"})
        return img, None

    def _extract_bearer_token(self):
        auth_header = self.headers.get("Authorization", "")
        if auth_header.startswith("Bearer "):
            return auth_header[7:].strip()
        return None

    def _require_auth(self):
        if not REQUIRE_AUTH:
            return {"id": 0, "username": "guest"}
        token = self._extract_bearer_token()
        user = get_user_by_token(token)
        if not user:
            self.send_json(401, {"error": "Unauthorized. Silakan login terlebih dahulu."})
            return None
        return user

    def _handle_mpi_error(self, err):
        if isinstance(err, subprocess.TimeoutExpired):
            self.send_json(504, {"error": "Komputasi MPI timeout", "timeout_seconds": MPI_TIMEOUT})
        elif isinstance(err, subprocess.CalledProcessError):
            details = (err.stderr or "").strip() or (err.stdout or "").strip()
            self.send_json(500, {"error": "Gagal mengeksekusi komputasi MPI", "details": details})
        elif isinstance(err, json.JSONDecodeError):
            self.send_json(500, {"error": "Format output MPI bukan JSON valid"})
        elif isinstance(err, ValueError):
            self.send_json(400, {"error": str(err)})
        else:
            self.send_json(500, {"error": str(err)})

    def do_OPTIONS(self):
        self.send_response(204)
        self.send_header("Content-Length", "0")
        self._send_cors_headers()
        self.end_headers()

    def do_GET(self):
        path = urlparse(self.path).path

        if path == "/info":
            self.send_json(
                200,
                {
                    "status": "online",
                    "server": "python-http.server-builtin",
                    "model_active": model_name,
                    "model_version": MODEL_VERSION,
                    "k_value": int(K),
                    "total_features": 16,
                    "features_list": [
                        "Area", "Perimeter", "MajorAxisLength", "MinorAxisLength",
                        "AspectRation", "Eccentricity", "ConvexArea", "EquivDiameter",
                        "Extent", "Solidity", "roundness", "Compactness",
                        "ShapeFactor1", "ShapeFactor2", "ShapeFactor3", "ShapeFactor4",
                    ],
                    "distributed_topics": {
                        "mpi_broadcast": True,
                        "caching": True,
                        "rate_limiting_and_concurrency_control": True,
                    },
                    "auth_required": REQUIRE_AUTH,
                    "mpi_process_count": MPI_PROCESS_COUNT,
                    "cache": cache_info(),
                    "rate_limit": rate_limit_info(),
                    "concurrency": concurrency_info(),
                },
            )
            return

        if path == "/cache-info":
            self.send_json(200, {"status": "ok", "cache": cache_info()})
            return

        if path == "/rate-limit-info":
            self.send_json(
                200,
                {
                    "status": "ok",
                    "rate_limit": rate_limit_info(),
                    "concurrency": concurrency_info(),
                },
            )
            return

        if path == "/me":
            user = self._require_auth()
            if not user:
                return
            self.send_json(200, {"status": "ok", "user": user})
            return

        self.send_json(404, {"error": "Endpoint tidak ditemukan"})

    def do_POST(self):
        path = urlparse(self.path).path

        if path == "/register":
            data = self._read_json_body()
            if not data:
                self.send_json(400, {"error": "Body JSON tidak valid"})
                return
            try:
                user = register_user(data.get("username"), data.get("password"))
                self.send_json(201, {"status": "ok", "message": "Registrasi berhasil", "user": user})
            except ValueError as e:
                self.send_json(400, {"error": str(e)})
            return

        if path == "/login":
            data = self._read_json_body()
            if not data:
                self.send_json(400, {"error": "Body JSON tidak valid"})
                return
            try:
                session = authenticate_user(data.get("username"), data.get("password"))
                if not session:
                    self.send_json(401, {"error": "Username atau password salah"})
                    return
                self.send_json(200, {"status": "ok", **session})
            except ValueError as e:
                self.send_json(400, {"error": str(e)})
            return

        if path == "/logout":
            token = self._extract_bearer_token()
            revoke_token(token)
            self.send_json(200, {"status": "ok", "message": "Logout berhasil"})
            return

        if path == "/cache-clear":
            if not self._require_auth():
                return
            with CACHE_LOCK:
                CACHE.clear()
                CACHE_STATS["hit"] = 0
                CACHE_STATS["miss"] = 0
            self.send_json(
                200,
                {"status": "ok", "message": "Cache dibersihkan", "cache": cache_info()},
            )
            return

        if path == "/ekstrak":
            user = self._require_auth()
            if not user:
                return
            rl_headers = self._enforce_rate_limit(user)
            if rl_headers is None:
                return
            try:
                img, err_resp = self._decode_uploaded_image()
                if err_resp:
                    self.send_json(*err_resp, extra_headers=rl_headers)
                    return
                fitur = ekstrak_16_fitur(img)
                self.send_json(200, {"fitur": fitur, "status": "ok"}, extra_headers=rl_headers)
            except ValueError as e:
                self.send_json(400, {"error": str(e)}, extra_headers=rl_headers)
            except Exception as e:
                self.send_json(500, {"error": str(e)}, extra_headers=rl_headers)
            return

        if path == "/prediksi-mpi":
            user = self._require_auth()
            if not user:
                return
            rl_headers = self._enforce_rate_limit(user)
            if rl_headers is None:
                return
            data = self._read_json_body()
            if not data or "fitur" not in data:
                self.send_json(400, {"error": "Data fitur tidak ditemukan"}, extra_headers=rl_headers)
                return
            try:
                fitur = normalize_fitur(data["fitur"])
                status_code, payload = predict_with_cache(fitur)
                payload["rate_limit"] = {
                    "limit": RATE_LIMIT_MAX_REQUESTS,
                    "remaining": rl_headers["X-RateLimit-Remaining"],
                    "window_seconds": RATE_LIMIT_WINDOW_SECONDS,
                }
                self.send_json(status_code, payload, extra_headers=rl_headers)
            except Exception as e:
                self._handle_mpi_error(e)
            return

        if path == "/analisis-mpi":
            user = self._require_auth()
            if not user:
                return
            rl_headers = self._enforce_rate_limit(user)
            if rl_headers is None:
                return
            try:
                img, err_resp = self._decode_uploaded_image()
                if err_resp:
                    self.send_json(*err_resp, extra_headers=rl_headers)
                    return
                fitur = normalize_fitur(ekstrak_16_fitur(img))
                status_code, payload = predict_with_cache(fitur)
                if status_code == 200:
                    payload["fitur"] = fitur
                payload["rate_limit"] = {
                    "limit": RATE_LIMIT_MAX_REQUESTS,
                    "remaining": rl_headers["X-RateLimit-Remaining"],
                    "window_seconds": RATE_LIMIT_WINDOW_SECONDS,
                }
                self.send_json(status_code, payload, extra_headers=rl_headers)
            except Exception as e:
                self._handle_mpi_error(e)
            return

        self.send_json(404, {"error": "Endpoint tidak ditemukan"})

    def log_message(self, format, *args):
        print(f"[{self.log_date_time_string()}] {self.address_string()} - {format % args}")


if __name__ == "__main__":
    init_db()
    server = ThreadingHTTPServer(("0.0.0.0", 5000), APIHandler)
    print("API Server (built-in http.server) berjalan di http://0.0.0.0:5000")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nServer dihentikan.")
        server.server_close()
