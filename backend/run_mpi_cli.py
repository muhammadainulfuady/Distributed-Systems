import sys
import json
import os
import socket
import time
import multiprocessing as mp
import numpy as np

if "--fallback-mp" not in sys.argv:
    from mpi4py import MPI
else:
    MPI = None

def euclidean(train, test):
    return np.sqrt(np.sum((train - test)**2, axis=1))

def manhattan(train, test):
    return np.sum(np.abs(train - test), axis=1)

def predict(x_train, y_train, test, k, dist_type):
    distances = euclidean(x_train, test) if dist_type == "euclidean" else manhattan(x_train, test)
    sort = np.argsort(distances)[:k]
    neighbors = y_train[sort]
    kelas, total = np.unique(neighbors, return_counts=True)
    return str(kelas[np.argmax(total)])


def local_top_k(x_train, y_train, test, k, dist_type):
    """Hitung jarak pada chunk lokal dan ambil kandidat top-k lokal."""
    distances = euclidean(x_train, test) if dist_type == "euclidean" else manhattan(x_train, test)
    k_local = min(k, len(distances))
    if k_local == 0:
        return []
    idx = np.argpartition(distances, k_local - 1)[:k_local]
    idx = idx[np.argsort(distances[idx])]
    return [
        {"distance": float(distances[i]), "label": str(y_train[i])}
        for i in idx
    ]

def prepare_master_payload(fitur_list, size):
    """Muat model, normalisasi fitur uji, dan pecah dataset untuk scatter."""
    fitur_input = np.array(fitur_list, dtype=float)
    MODELOC = os.path.join(os.path.dirname(os.path.abspath(__file__)), "Models")

    cfg = np.load(os.path.join(MODELOC, "config.npy"), allow_pickle=True).item()
    y_train = np.load(os.path.join(MODELOC, "y_train.npy"), allow_pickle=True)
    K = int(cfg.get("best_k", cfg.get("k", 5)))

    X_z = None
    if os.path.exists(os.path.join(MODELOC, "X_train_z.npy")):
        X_z = np.load(os.path.join(MODELOC, "X_train_z.npy"), allow_pickle=True)
    elif os.path.exists(os.path.join(MODELOC, "x_train.npy")):
        X_z = np.load(os.path.join(MODELOC, "x_train.npy"), allow_pickle=True)

    mean_z = np.load(os.path.join(MODELOC, "mean.npy"), allow_pickle=True)
    std_z = np.load(os.path.join(MODELOC, "std.npy"), allow_pickle=True)
    s_z = (fitur_input - mean_z) / std_z

    # Partisi interleaved (strided) agar tiap worker MPI mendapat distribusi semua kelas secara merata,
    # bukan terpotong per blok kelas karena y_train terurut.
    x_chunks = [X_z[i::size] for i in range(size)]
    y_chunks = [y_train[i::size] for i in range(size)]

    broadcast_payload = {
        "test": s_z,
        "k": K,
        "model_name": cfg.get("model_name", cfg.get("model", "m1")),
        "total_rows": int(len(y_train)),
    }
    return broadcast_payload, x_chunks, y_chunks


def build_final_output(all_results, payload, size, total_start, backend_mode="mpi4py"):
    """Agregasi hasil scatter/gather dari seluruh worker menjadi JSON akhir."""
    k_val = int(payload["k"])
    res_dict = {}
    votes = []
    worker_details = []
    all_candidates = []

    for item in all_results:
        res_dict[item["key"]] = item["prediction"]
        votes.append(item["prediction"])
        worker_details.append({
            "rank": item["rank"],
            "host": item["host"],
            "key": item["key"],
            "distance_mode": item["distance_mode"],
            "chunk_rows": item["chunk_rows"],
            "compute_ms": item["compute_ms"],
        })
        all_candidates.extend(item["top_k_local"])

    all_candidates.sort(key=lambda x: x["distance"])
    global_top = all_candidates[:k_val]
    global_labels = [c["label"] for c in global_top]
    g_kelas, g_counts = np.unique(global_labels, return_counts=True)
    global_class = str(g_kelas[np.argmax(g_counts)]) if len(global_labels) else str(votes[0])

    kelas_vote, counts = np.unique(votes, return_counts=True)
    max_vote = int(np.max(counts))
    top_voted = [str(k) for k, c in zip(kelas_vote, counts) if c == max_vote]
    # Jika voting seri (mis. 1-1-1), gunakan hasil agregasi jarak global kNN (bukan urutan alfabet).
    vote_winner = top_voted[0] if len(top_voted) == 1 else global_class
    final_class = global_class

    return {
        "status": "ok",
        "backend_mode": backend_mode,
        "kelas": final_class,
        "m1": res_dict.get("m1", final_class),
        "m2": res_dict.get("m2", final_class),
        "m3": res_dict.get("m3", final_class),
        "voting": vote_winner,
        "global_knn_class": global_class,
        "mpi_nodes_used": size,
        "distributed_topics": {
            "mpi_broadcast": True,
            "mpi_scatter_gather_data_parallelism": True,
        },
        "distribution": {
            "total_rows": payload["total_rows"],
            "k": k_val,
            "workers": worker_details,
        },
        "execution_ms": round((time.perf_counter() - total_start) * 1000, 3),
    }


def _mp_worker(args):
    rank_idx, t_feat, k_val, local_X, local_y = args
    compute_start = time.perf_counter()
    dist_mode = "manhattan" if (rank_idx % 3) == 1 else "euclidean"
    local_key = f"m{(rank_idx % 3) + 1}"
    local_pred = predict(local_X, local_y, t_feat, k_val, dist_mode)
    local_candidates = local_top_k(local_X, local_y, t_feat, k_val, dist_mode)
    compute_ms = round((time.perf_counter() - compute_start) * 1000, 3)
    return {
        "rank": rank_idx,
        "host": socket.gethostname(),
        "key": local_key,
        "distance_mode": dist_mode,
        "prediction": local_pred,
        "chunk_rows": int(len(local_y)),
        "compute_ms": compute_ms,
        "top_k_local": local_candidates,
    }


def run_mp_fallback(size, fitur_json):
    """Fallback multi-proses built-in saat DLL mpi4py diblokir kebijakan OS."""
    total_start = time.perf_counter()
    payload, x_chunks, y_chunks = prepare_master_payload(json.loads(fitur_json), size)
    t_feat = payload["test"]
    k_val = int(payload["k"])

    tasks = [(i, t_feat, k_val, x_chunks[i], y_chunks[i]) for i in range(size)]
    with mp.Pool(processes=size) as pool:
        all_results = pool.map(_mp_worker, tasks)

    output_data = build_final_output(all_results, payload, size, total_start, backend_mode="multiprocessing-fallback")
    print(json.dumps(output_data))


def main():
    if "--fallback-mp" in sys.argv:
        idx = sys.argv.index("--fallback-mp")
        if len(sys.argv) <= idx + 2:
            print(json.dumps({"status": "error", "error": "Argumen fallback-mp tidak lengkap"}))
            sys.exit(1)
        size_arg = int(sys.argv[idx + 1])
        fitur_arg = sys.argv[idx + 2]
        run_mp_fallback(size_arg, fitur_arg)
        return

    comm = MPI.COMM_WORLD
    rank = comm.Get_rank()
    size = comm.Get_size()
    total_start = time.perf_counter()
    hostname = socket.gethostname()

    try:
        # === PENERAPAN SUB-TOPIK 1: MPI BROADCAST ===
        # Master (rank 0) menyiarkan fitur uji yang sudah dinormalisasi dan metadata.
        broadcast_payload = None
        if rank == 0:
            if len(sys.argv) < 2:
                print(json.dumps({"error": "Fitur input tidak ditemukan"}))
                sys.exit(1)

            broadcast_payload, x_chunks, y_chunks = prepare_master_payload(json.loads(sys.argv[1]), size)
        else:
            x_chunks = y_chunks = None

        payload = comm.bcast(broadcast_payload, root=0)
        t_feat = payload["test"]
        k_val = int(payload["k"])

        # === PENERAPAN SUB-TOPIK 3: MPI SCATTER + GATHER (DATA PARALLELISM) ===
        # Dataset training dipartisi ke semua proses; tiap proses menghitung jarak
        # pada chunk lokal, lalu kandidat top-k lokal digabung kembali di master.
        local_X = comm.scatter(x_chunks, root=0)
        local_y = comm.scatter(y_chunks, root=0)

        compute_start = time.perf_counter()
        dist_mode = "manhattan" if (rank % 3) == 1 else "euclidean"
        local_key = f"m{(rank % 3) + 1}"
        local_pred = predict(local_X, local_y, t_feat, k_val, dist_mode)
        local_candidates = local_top_k(local_X, local_y, t_feat, k_val, dist_mode)
        compute_ms = round((time.perf_counter() - compute_start) * 1000, 3)

        local_result = {
            "rank": rank,
            "host": hostname,
            "key": local_key,
            "distance_mode": dist_mode,
            "prediction": local_pred,
            "chunk_rows": int(len(local_y)),
            "compute_ms": compute_ms,
            "top_k_local": local_candidates,
        }

        all_results = comm.gather(local_result, root=0)

        if rank == 0:
            output_data = build_final_output(all_results, payload, size, total_start, backend_mode="mpi4py")
            print(json.dumps(output_data))

    except Exception as e:
        error_payload = {"status": "error", "error": str(e), "rank": rank, "host": hostname}
        all_errors = comm.gather(error_payload, root=0)
        if rank == 0:
            first_error = next((err for err in all_errors if err and err.get("status") == "error"), error_payload)
            print(json.dumps(first_error))
        sys.exit(1)

if __name__ == '__main__':
    main()