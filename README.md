# Klasifikasi Dry Bean Terdistribusi

Aplikasi web klasifikasi citra biji kering (*Dry Bean*) menjadi 7 varietas (`Seker`, `Barbunya`, `Bombay`, `Cali`, `Dermason`, `Horoz`, `Sira`) menggunakan arsitektur terpisah **tanpa web framework**, **2 bahasa pemrograman** (**Python** dan **JavaScript** + HTML/CSS), **REST API**, serta fitur **Register & Login**.

## Penerapan Sistem Terdistribusi
1. **MPI Broadcast (`comm.bcast`)** — Proses master (`rank 0`) menormalisasi vektor 16 fitur uji dan menyiarkannya ke seluruh proses MPI di `backend/run_mpi_cli.py`. *(Tersedia fallback otomatis jika DLL `mpi4py` diblokir oleh kebijakan Application Control Windows).*
2. **In-Memory Caching (TTL + Thread Lock)** — `backend/api.py` menyimpan hasil komputasi selama 300 detik berdasarkan hash `SHA-256` dari versi model dan 16 fitur. Request dengan fitur yang sama langsung mengembalikan `Cache: HIT` tanpa menjalankan ulang komputasi.
3. **Rate Limiting & Concurrency Control (*Load Protection*)** — Untuk menangani banyak client yang mengakses sistem secara bersamaan:
   - **Rate Limiting (*Sliding Window*):** membatasi frekuensi request klasifikasi per user/IP (default **10 request / 60 detik**). Jika melebihi batas, API mengembalikan **`HTTP 429 Too Many Requests`** beserta header `Retry-After`, `X-RateLimit-Limit`, dan `X-RateLimit-Remaining`.
   - **Concurrency Control (`threading.Semaphore`):** membatasi jumlah komputasi klasifikasi paralel yang aktif secara serentak (default **maks. 2 proses aktif**). Request tambahan akan mengantre sementara (timeout 10 detik) atau menerima **`HTTP 503 Service Unavailable`** jika server terlalu sibuk.

## Struktur Proyek
```text
Distributed-Systems/
├── backend/
│   ├── api.py            # REST API built-in Python (http.server, sqlite3, hashlib, caching, rate limit, semaphore)
│   ├── run_mpi_cli.py    # Worker MPI Broadcast (mpi4py: comm.bcast) + fallback
│   ├── Models/           # File model & parameter normalisasi (.npy)
│   └── users.db          # Database SQLite user & sesi (dibuat otomatis saat dijalankan)
└── frontend/
    ├── index.html        # Halaman utama klasifikasi gambar
    ├── dataset.html      # Halaman informasi dataset Dry Bean & status API
    ├── login.html        # Halaman login
    ├── register.html     # Halaman registrasi akun
    ├── css/              # Vanilla CSS (app.css, klasifikasi.css, dataset.css)
    └── js/               # Vanilla JS (config.js, auth.js, klasifikasi.js, dataset.js)
```

## Prasyarat
- **Python 3.10+**
- **MPI Runtime** (`mpiexec`), misalnya **Microsoft MPI (MS-MPI)** di Windows atau **OpenMPI** di Linux/macOS.
- Library Python yang dibutuhkan backend:
  ```bash
  pip install numpy opencv-python mpi4py
  ```

## Cara Menjalankan Secara Lokal

Buka **2 terminal** dari folder `Distributed-Systems`:

### Terminal 1 — Jalankan Backend API (Port 5000)
```powershell
cd backend
python api.py
```
Server API built-in akan berjalan di port `5000`. Untuk mengecek apakah API aktif, buka `http://localhost:5000/info` di browser.

### Konfigurasi Opsional (Environment Variable)
| Variabel | Default | Keterangan |
| :--- | :---: | :--- |
| `RATE_LIMIT_MAX_REQUESTS` | `10` | Maksimum request klasifikasi per client dalam satu window |
| `RATE_LIMIT_WINDOW_SECONDS` | `60` | Durasi window rate limiting (detik) |
| `MAX_CONCURRENT_COMPUTE` | `2` | Maksimum proses klasifikasi yang berjalan paralel bersamaan |
| `CONCURRENCY_TIMEOUT_SECONDS` | `10` | Batas waktu tunggu antrean sebelum mengembalikan `HTTP 503` |
| `MPI_PROCESS_COUNT` | `3` | Jumlah proses MPI saat `mpiexec` dijalankan |
| `REQUIRE_AUTH` | `1` | Wajib login/Bearer token (`0` untuk menonaktifkan saat testing) |

### Terminal 2 — Jalankan Frontend Web Statis (Port 8000)
```powershell
cd frontend
python -m http.server 8000 --bind 0.0.0.0
```
Setelah kedua server berjalan, buka browser di laptop ke:
- **Aplikasi Web (Frontend):** `http://localhost:8000`
- **Status Info API:** `http://localhost:5000/info`
- **Status Rate Limit & Concurrency:** `http://localhost:5000/rate-limit-info`

## Cara Mengakses dari Handphone / Perangkat Lain (LAN/Wi-Fi Sama)
1. Pastikan laptop dan handphone terhubung ke **Wi-Fi yang sama** (jika Wi-Fi kampus/publik memblokir komunikasi antar-perangkat, gunakan hotspot dari HP).
2. Buka port `5000` dan `8000` di **Windows Defender Firewall** (jalankan PowerShell sebagai Administrator):
   ```powershell
   New-NetFirewallRule -DisplayName "DryBean API 5000" -Direction Inbound -Protocol TCP -LocalPort 5000 -Action Allow
   New-NetFirewallRule -DisplayName "DryBean Web 8000" -Direction Inbound -Protocol TCP -LocalPort 8000 -Action Allow
   ```
3. Cek alamat IPv4 laptop menggunakan perintah `ipconfig` (misalnya `192.168.1.15`).
4. Buka browser di handphone dan akses:
   - `http://<IP-LAPTOP>:8000` *(frontend otomatis memanggil API ke `http://<IP-LAPTOP>:5000`)*.

## Alur Penggunaan Aplikasi
1. Buka `http://localhost:8000/register.html` untuk membuat akun baru (username minimal 3 karakter, password minimal 6 karakter).
2. Masuk melalui `http://localhost:8000/login.html`.
3. Pada halaman **Klasifikasi** (`index.html`), seret & lepas atau pilih gambar biji kering, lalu klik **Klasifikasikan**.
4. Sistem akan menampilkan kelas hasil voting 3 varian kNN serta panel **Detail Sistem Terdistribusi** (status **MPI Broadcast**, **Cache `HIT`/`MISS`**, **Sisa Kuota Rate Limit**, dan **Status Concurrency**).

## Daftar Endpoint API (`backend/api.py`)
| Method | Endpoint | Auth | Rate Limit | Keterangan |
| :--- | :--- | :---: | :---: | :--- |
| `GET` | `/info` | Publik | Tidak | Informasi model aktif, konfigurasi MPI, cache, rate limit, dan concurrency |
| `GET` | `/cache-info` | Publik | Tidak | Statistik hit/miss dan ukuran cache |
| `GET` | `/rate-limit-info` | Publik | Tidak | Statistik rate limiting dan antrean concurrency |
| `POST` | `/register` | Publik | Tidak | Mendaftarkan pengguna baru |
| `POST` | `/login` | Publik | Tidak | Login dan mendapatkan Bearer token |
| `POST` | `/logout` | Token | Tidak | Menghapus sesi aktif |
| `GET` | `/me` | Token | Tidak | Informasi pengguna yang sedang login |
| `POST` | `/ekstrak` | Token | Ya | Ekstraksi 16 fitur morfologi dari gambar (`multipart/form-data`) |
| `POST` | `/prediksi-mpi` | Token | Ya | Prediksi kNN (MPI Broadcast + Cache + Semaphore) dari array 16 fitur JSON |
| `POST` | `/analisis-mpi` | Token | Ya | Pipeline lengkap: ekstraksi fitur + prediksi MPI Broadcast + caching |
| `POST` | `/cache-clear` | Token | Tidak | Membersihkan seluruh cache in-memory |
