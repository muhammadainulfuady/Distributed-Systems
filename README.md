# MPI-SimWeb — Sistem Web Komputasi Paralel MPI

Aplikasi web sederhana untuk mempresentasikan konsep **Message Passing Interface (MPI)** menggunakan arsitektur terpisah dengan **2 bahasa pemrograman berbeda**, **REST API**, **tanpa framework**, dan **tanpa database**.

## Arsitektur & Teknologi
- **Frontend (`frontend/`)**: HTML5, CSS3, dan Vanilla JavaScript (mengikuti sistem desain *The Digital Curator*).
- **Backend (`backend/`)**: Native PHP 8.x REST API (`GET /api/health`, `GET /api/mpi/operations`, `POST /api/mpi/run`).
- **Topik MPI**: Simulasi model Master–Worker (`Rank 0..N-1`) untuk `MPI_Scatter`, `MPI_Reduce`, `MPI_Gather`, `MPI_Send` / `MPI_Recv`, dan `MPI_Bcast`.

## Cara Menjalankan Secara Lokal (Windows / Linux / macOS)

Buka **2 terminal** dari folder `Distributed-Systems`:

### Terminal 1 — Jalankan Backend PHP API (Port 8000)
```bash
php -S localhost:8000 -t backend backend/index.php
```

### Terminal 2 — Jalankan Frontend Web (Port 3000)
```bash
php -S localhost:3000 -t frontend
```
*(Atau gunakan ekstensi VS Code **Live Server** pada `frontend/index.html`.)*

Setelah kedua server berjalan, buka browser ke:
- **Aplikasi Web (Frontend):** `http://localhost:3000`
- **Dokumentasi API / Swagger (OpenAPI 3.0):** `http://localhost:8000/docs`
- **Spesifikasi OpenAPI JSON:** `http://localhost:8000/openapi.json`
