import os
import math
import cv2
import json
import subprocess
import hashlib
import threading
import time
import numpy as np
from flask import Flask, request, jsonify

app = Flask(__name__)

# PATH MODEL
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
MODELOC = os.path.join(BASE_DIR, "Models")

# CACHING
# tidak perlu menjalankan komputasi terdistribusi berulang.
CACHE = {}
CACHE_LOCK = threading.Lock()
CACHE_TTL = 300  # detik
CACHE_STATS = {"hit": 0, "miss": 0}
MPI_PROCESS_COUNT = int(os.getenv("MPI_PROCESS_COUNT", "3"))
MPI_TIMEOUT = int(os.getenv("MPI_TIMEOUT", "120"))


# Load model.
cfg = np.load(os.path.join(MODELOC, "config.npy"), allow_pickle=True).item()
K = int(cfg.get("best_k", cfg.get("k", 5)))
model_name = cfg.get("model_name", cfg.get("model", "m1"))
MODEL_VERSION = f"{model_name}-k{K}"

print(f"Model aktif: {model_name}, K={K}, MPI proses: {MPI_PROCESS_COUNT}")

# Caching & validasi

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
        expired_keys = [k for k, (_, ts) in CACHE.items() if CACHE_TTL and time.time() - ts > CACHE_TTL]
        for k in expired_keys:
            del CACHE[k]
        return {
            "size": len(CACHE),
            "ttl_seconds": CACHE_TTL,
            "hits": CACHE_STATS["hit"],
            "misses": CACHE_STATS["miss"],
        }


def run_mpi_prediction(fitur):
    """Menjalankan worker MPI sebagai proses terdistribusi dan mengambil JSON hasilnya."""
    cmd = [
        "mpiexec",
        "-n",
        str(MPI_PROCESS_COUNT),
        "python",
        "run_mpi_cli.py",
        json.dumps(fitur),
    ]
    result = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        check=True,
        cwd=BASE_DIR,
        timeout=MPI_TIMEOUT,
    )
    stdout = result.stdout.strip()
    if not stdout:
        raise ValueError("Output MPI kosong")
    return json.loads(stdout)

def ekstrak_16_fitur(img):
    gray    = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    blur    = cv2.GaussianBlur(gray, (5, 5), 0)
    _, biner = cv2.threshold(blur, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)

    contours, _ = cv2.findContours(biner, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not contours:
        raise ValueError("Tidak ditemukan kontur biji dalam gambar")

    cnt = max(contours, key=cv2.contourArea)

    area      = cv2.contourArea(cnt)
    perimeter = cv2.arcLength(cnt, True)
    hull      = cv2.convexHull(cnt)
    conv_area = cv2.contourArea(hull)

    if len(cnt) < 5:
        raise ValueError("Kontur terlalu kecil untuk fitting ellips")

    ellipse   = cv2.fitEllipse(cnt)
    major     = max(ellipse[1]) 
    minor     = min(ellipse[1]) 

    x, y, w, h = cv2.boundingRect(cnt)
    bbox_area   = w * h
    pi = math.pi

    Area            = area
    Perimeter       = perimeter
    MajorAxisLength = major
    MinorAxisLength = minor
    AspectRation    = major / minor if minor > 0 else 0
    Eccentricity    = math.sqrt(1 - (minor / major) ** 2) if major > 0 else 0
    ConvexArea      = conv_area
    EquivDiameter   = math.sqrt(4 * area / pi) if area > 0 else 0
    Extent          = area / bbox_area if bbox_area > 0 else 0
    Solidity        = area / conv_area if conv_area > 0 else 0
    roundness       = (4 * pi * area) / (perimeter ** 2) if perimeter > 0 else 0
    Compactness     = EquivDiameter / major if major > 0 else 0
    ShapeFactor1    = major / area if area > 0 else 0
    ShapeFactor2    = minor / area if area > 0 else 0
    ShapeFactor3    = area / (major ** 2) if area > 0 else 0
    ShapeFactor4    = area / (major * minor) if (major * minor) > 0 else 0

    if AspectRation < 1.0 or AspectRation > 2.6:
        raise ValueError("Rasio Dimensi Tidak Wajar (Bukan Biji)")

    if Solidity < 0.90:
        raise ValueError("Object Memiliki rongga atau sudut yang tidak wajar (Bukan Biji)")

    return [
        Area, Perimeter, MajorAxisLength, MinorAxisLength,
        AspectRation, Eccentricity, ConvexArea, EquivDiameter,
        Extent, Solidity, roundness, Compactness,
        ShapeFactor1, ShapeFactor2, ShapeFactor3, ShapeFactor4
    ]

# REST API Endpoint

@app.route("/info", methods=["GET"])
def get_info():
    return jsonify({
        "status": "online",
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
            "mpi_scatter_gather_data_parallelism": True,
            "caching": True,
        },
        "mpi_process_count": MPI_PROCESS_COUNT,
        "cache": cache_info(),
    }), 200


@app.route("/cache-info", methods=["GET"])
def get_cache_info():
    return jsonify({"status": "ok", "cache": cache_info()}), 200


@app.route("/cache-clear", methods=["POST"])
def clear_cache():
    with CACHE_LOCK:
        CACHE.clear()
        CACHE_STATS["hit"] = 0
        CACHE_STATS["miss"] = 0
    return jsonify({"status": "ok", "message": "Cache dibersihkan", "cache": cache_info()}), 200

@app.route('/ekstrak', methods=['POST'])
def ekstrak_fitur():
    if 'gambar' not in request.files:
        return jsonify({'error': 'File gambar tidak ditemukan'}), 400

    file  = request.files['gambar']
    nparr = np.frombuffer(file.read(), np.uint8)
    img   = cv2.imdecode(nparr, cv2.IMREAD_COLOR)

    if img is None:
        return jsonify({'error': 'Gambar tidak dapat dibaca'}), 400

    try:
        fitur = ekstrak_16_fitur(img)
        return jsonify({'fitur': fitur, 'status': 'ok'})
    except Exception as e:
        return jsonify({'error': str(e)}), 500

#(MPI broadcash + scatter/gather) + caching
@app.route("/prediksi-mpi", methods=["POST"])
def prediksi_mpi():
    data = request.get_json(silent=True)
    if not data or "fitur" not in data:
        return jsonify({"error": "Data fitur tidak ditemukan"}), 400

    try:
        fitur = normalize_fitur(data["fitur"])
    except ValueError as e:
        return jsonify({"error": str(e)}), 400

    key = cache_key(fitur)
    cached = cache_get(key)
    if cached:
        response = dict(cached)
        response["cache"] = "HIT"
        response["cache_key"] = key[:12]
        response["cache_info"] = cache_info()
        return jsonify(response), 200

    try:
        started = time.perf_counter()
        response_json = run_mpi_prediction(fitur)
        api_ms = round((time.perf_counter() - started) * 1000, 2)

        if response_json.get("status") != "ok":
            return jsonify(response_json), 500

        response_json["cache"] = "MISS"
        response_json["cache_key"] = key[:12]
        response_json["api_execution_ms"] = api_ms
        response_json["cache_info"] = cache_info()
        cache_set(key, dict(response_json))
        return jsonify(response_json), 200

    except subprocess.TimeoutExpired:
        return jsonify({"error": "Komputasi MPI timeout", "timeout_seconds": MPI_TIMEOUT}), 504
    except subprocess.CalledProcessError as e:
        return jsonify({"error": "Gagal mengeksekusi komputasi MPI", "details": e.stderr}), 500
    except json.JSONDecodeError:
        return jsonify({"error": "Format output MPI bukan JSON valid"}), 500
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route("/analisis-mpi", methods=["POST"])
def analisis_lengkap_mpi():
    if "gambar" not in request.files:
        return jsonify({"error": "File gambar tidak ditemukan"}), 400

    file = request.files["gambar"]
    nparr = np.frombuffer(file.read(), np.uint8)
    img = cv2.imdecode(nparr, cv2.IMREAD_COLOR)

    if img is None:
        return jsonify({"error": "Gambar tidak dapat dibaca"}), 400

    try:
        fitur = normalize_fitur(ekstrak_16_fitur(img))
        key = cache_key(fitur)
        cached = cache_get(key)
        if cached:
            pred_dict = dict(cached)
            pred_dict["cache"] = "HIT"
            pred_dict["cache_key"] = key[:12]
            pred_dict["cache_info"] = cache_info()
            pred_dict["fitur"] = fitur
            return jsonify(pred_dict), 200

        started = time.perf_counter()
        pred_dict = run_mpi_prediction(fitur)
        api_ms = round((time.perf_counter() - started) * 1000, 2)

        if pred_dict.get("status") != "ok":
            return jsonify(pred_dict), 500

        pred_dict["cache"] = "MISS"
        pred_dict["cache_key"] = key[:12]
        pred_dict["api_execution_ms"] = api_ms
        pred_dict["cache_info"] = cache_info()
        cache_set(key, dict(pred_dict))

        pred_dict["fitur"] = fitur
        return jsonify(pred_dict), 200

    except subprocess.TimeoutExpired:
        return jsonify({"error": "Komputasi MPI timeout", "timeout_seconds": MPI_TIMEOUT}), 504
    except subprocess.CalledProcessError as e:
        return jsonify({"error": "Gagal mengeksekusi komputasi MPI", "details": e.stderr}), 500
    except json.JSONDecodeError:
        return jsonify({"error": "Format output MPI bukan JSON valid"}), 500
    except Exception as e:
        return jsonify({"error": str(e)}), 500

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5000, debug=False)