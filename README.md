# Klasifikasi Dry Bean Terdistribusi

Aplikasi web klasifikasi citra biji kering (*Dry Bean*) menjadi 7 varietas (`Seker`, `Barbunya`, `Bombay`, `Cali`, `Dermason`, `Horoz`, `Sira`) menggunakan arsitektur terpisah **tanpa web framework**, **2 bahasa pemrograman** (**Python** dan **JavaScript** + HTML/CSS), **REST API**, serta fitur **Register & Login**.

## Penerapan Sistem Terdistribusi
1. **MPI Broadcast (`comm.bcast`)** — Proses master (`rank 0`) menyiarkan fitur uji yang telah dinormalisasi dan parameter model ke seluruh proses worker MPI di `backend/run_mpi_cli.py`.
2. **MPI Scatter & Gather (Data Parallelism)** — Dataset training dipartisi (`comm.scatter`) ke setiap worker untuk menghitung jarak kNN secara paralel pada chunk lokal, lalu digabung kembali (`comm.gather`) di master.
3. **In-Memory Caching (TTL + Thread Lock)** — `backend/api.py` menyimpan hasil komputasi MPI sementara di cache (TTL 300 detik) agar permintaan dengan fitur yang sama langsung mengembalikan `Cache: HIT` tanpa menjalankan ulang komputasi MPI.

## Struktur Proyek
```text
Distributed-Systems/
├── backend/
│   ├── api.py            # REST API built-in Python (http.server + sqlite3 + hashlib)
│   ├── run_mpi_cli.py    # Worker MPI (mpi4py: Broadcast, Scatter, Gather)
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

### Terminal 2 — Jalankan Frontend Web Statis (Port 8000)
```powershell
cd frontend
python -m http.server 8000 --bind 0.0.0.0
```
Setelah kedua server berjalan, buka browser di laptop ke:
- **Aplikasi Web (Frontend):** `http://localhost:8000`
- **Status Info API:** `http://localhost:5000/info`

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
4. Sistem akan menampilkan kelas hasil voting 3 model kNN, status **Cache (`HIT`/`MISS`)**, serta detail eksekusi tiap worker MPI (`Rank 0..N-1`).

## Daftar Endpoint API (`backend/api.py`)
| Method | Endpoint | Auth | Keterangan |
| :--- | :--- | :---: | :--- |
| `GET` | `/info` | Publik | Informasi model aktif, konfigurasi MPI, dan statistik cache |
| `GET` | `/cache-info` | Publik | Statistik hit/miss dan ukuran cache |
| `POST` | `/register` | Publik | Mendaftarkan pengguna baru |
| `POST` | `/login` | Publik | Login dan mendapatkan Bearer token |
| `POST` | `/logout` | Token | Menghapus sesi aktif |
| `GET` | `/me` | Token | Informasi pengguna yang sedang login |
| `POST` | `/ekstrak` | Token | Ekstraksi 16 fitur morfologi dari gambar (`multipart/form-data`) |
| `POST` | `/prediksi-mpi` | Token | Prediksi kNN terdistribusi dari array 16 fitur JSON |
| `POST` | `/analisis-mpi` | Token | Ekstraksi fitur gambar + prediksi MPI + caching sekaligus |
| `POST` | `/cache-clear` | Token | Membersihkan seluruh cache in-memory |
