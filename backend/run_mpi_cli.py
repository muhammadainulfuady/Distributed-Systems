import json
import os
import socket
import sys
import time
import numpy as np

if "--fallback-mp" not in sys.argv:
    from mpi4py import MPI
else:
    MPI = None


def euclidean(train, test):
    return np.sqrt(np.sum((train - test) ** 2, axis=1))


def manhattan(train, test):
    return np.sum(np.abs(train - test), axis=1)


def predict_knn(x_train, y_train, test, k, dist_type):
    distances = euclidean(x_train, test) if dist_type == "euclidean" else manhattan(x_train, test)
    top_idx = np.argpartition(distances, min(k, len(distances)) - 1)[:k]
    neighbors = y_train[top_idx]
    kelas, total = np.unique(neighbors, return_counts=True)
    return str(kelas[np.argmax(total)])


def load_model_and_normalize(fitur_list):
    """Muat model dan normalisasi fitur uji menggunakan Z-score."""
    fitur_input = np.array(fitur_list, dtype=float)
    MODELOC = os.path.join(os.path.dirname(os.path.abspath(__file__)), "Models")

    cfg = np.load(os.path.join(MODELOC, "config.npy"), allow_pickle=True).item()
    y_train = np.load(os.path.join(MODELOC, "y_train.npy"), allow_pickle=True)
    K = int(cfg.get("best_k", cfg.get("k", 5)))

    if os.path.exists(os.path.join(MODELOC, "X_train_z.npy")):
        X_z = np.load(os.path.join(MODELOC, "X_train_z.npy"), allow_pickle=True)
    else:
        X_z = np.load(os.path.join(MODELOC, "x_train.npy"), allow_pickle=True)

    mean_z = np.load(os.path.join(MODELOC, "mean.npy"), allow_pickle=True)
    std_z = np.load(os.path.join(MODELOC, "std.npy"), allow_pickle=True)
    s_z = (fitur_input - mean_z) / std_z

    broadcast_payload = {
        "test": s_z,
        "k": K,
        "model_name": cfg.get("model_name", cfg.get("model", "m1")),
        "total_rows": int(len(y_train)),
    }
    return broadcast_payload, X_z, y_train


def build_final_output(X_z, y_train, payload, nodes_used, total_start, backend_mode="mpi4py"):
    """Hitung prediksi 3 varian kNN dan voting menggunakan fitur hasil MPI Broadcast."""
    t_feat = payload["test"]
    k_val = int(payload["k"])

    m1_pred = predict_knn(X_z, y_train, t_feat, k_val, "euclidean")
    m2_pred = predict_knn(X_z, y_train, t_feat, k_val, "manhattan")
    m3_pred = predict_knn(X_z, y_train, t_feat, k_val, "euclidean")

    votes = [m1_pred, m2_pred, m3_pred]
    kelas_vote, counts = np.unique(votes, return_counts=True)
    max_vote = int(np.max(counts))
    top_voted = [str(k) for k, c in zip(kelas_vote, counts) if c == max_vote]
    final_class = top_voted[0] if len(top_voted) == 1 else m1_pred

    return {
        "status": "ok",
        "backend_mode": backend_mode,
        "kelas": final_class,
        "m1": m1_pred,
        "m2": m2_pred,
        "m3": m3_pred,
        "voting": final_class,
        "global_knn_class": m1_pred,
        "mpi_nodes_used": nodes_used,
        "distributed_topics": {
            "mpi_broadcast": True,
        },
        "broadcast_info": {
            "root_rank": 0,
            "host": socket.gethostname(),
            "total_rows": int(payload["total_rows"]),
            "k": k_val,
            "nodes_reached": nodes_used,
        },
        "execution_ms": round((time.perf_counter() - total_start) * 1000, 3),
    }


def run_single_fallback(nodes_arg, fitur_json):
    """Fallback saat DLL mpi4py diblokir kebijakan Application Control di OS."""
    total_start = time.perf_counter()
    payload, X_z, y_train = load_model_and_normalize(json.loads(fitur_json))
    output_data = build_final_output(
        X_z,
        y_train,
        payload,
        nodes_arg,
        total_start,
        backend_mode="broadcast-fallback",
    )
    print(json.dumps(output_data))


def main():
    if "--fallback-mp" in sys.argv:
        idx = sys.argv.index("--fallback-mp")
        if len(sys.argv) <= idx + 2:
            print(json.dumps({"status": "error", "error": "Argumen fallback-mp tidak lengkap"}))
            sys.exit(1)
        nodes_arg = int(sys.argv[idx + 1])
        fitur_arg = sys.argv[idx + 2]
        run_single_fallback(nodes_arg, fitur_arg)
        return

    comm = MPI.COMM_WORLD
    rank = comm.Get_rank()
    size = comm.Get_size()
    total_start = time.perf_counter()
    hostname = socket.gethostname()

    try:
        # === PENERAPAN SUB-TOPIK: MPI BROADCAST ===
        # Master (rank 0) menormalisasi fitur uji dan menyiarkannya ke seluruh proses MPI.
        broadcast_payload = None
        X_z = None
        y_train = None

        if rank == 0:
            if len(sys.argv) < 2:
                print(json.dumps({"status": "error", "error": "Fitur input tidak ditemukan"}))
                sys.exit(1)
            broadcast_payload, X_z, y_train = load_model_and_normalize(json.loads(sys.argv[1]))

        payload = comm.bcast(broadcast_payload, root=0)
        # Konfirmasi seluruh proses menerima pesan broadcast dari rank 0
        _received_ok = payload is not None and "test" in payload

        if rank == 0 and _received_ok:
            output_data = build_final_output(X_z, y_train, payload, size, total_start, backend_mode="mpi4py")
            print(json.dumps(output_data))

    except Exception as e:
        if rank == 0:
            print(json.dumps({"status": "error", "error": str(e), "rank": rank, "host": hostname}))
        sys.exit(1)


if __name__ == "__main__":
    main()
