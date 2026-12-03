# Buku Tamu Terdistribusi (Go + HTML/CSS/JS, tanpa framework)

Metode sistem terdistribusi yang diterapkan:

- **Load balancing** (round robin) untuk request baca
- **Fault tolerance**: health check tiap 2 detik, failover otomatis, retry ke backend lain
- **Replikasi data**: setiap pesan baru disalin ke semua backend yang hidup
- **Recovery**: backend yang hidup lagi otomatis disinkronkan datanya

## Struktur

```
backend/main.go        server aplikasi (jalankan 3x dengan port berbeda)
loadbalancer/main.go   pintu masuk :8080, health check, replikasi
frontend/              index.html, style.css, app.js
```

## Cara menjalankan

Buka 4 terminal di folder project ini:

```bash
go run ./backend -port 8081
go run ./backend -port 8082
go run ./backend -port 8083
go run ./loadbalancer -port 8080
```

Lalu buka http://localhost:8080

Atau build jadi binary:

```bash
go build -o backend1 ./backend   # salin/jalankan dengan port berbeda
go build -o lb ./loadbalancer
./backend1 -port 8081 &
./backend1 -port 8082 &
./backend1 -port 8083 &
./lb -port 8080
```

## Skenario demo

1. Buka halaman, kirim beberapa pesan. Lihat "dilayani oleh" berganti-ganti server.
2. Matikan satu backend (`Ctrl+C`). Dalam 2 detik badge berubah MATI, website tetap jalan.
3. Kirim pesan baru saat satu backend mati.
4. Jalankan lagi backend yang mati. Badge kembali HIDUP dan pesan yang terlewat otomatis tersalin (lihat log `[~]` di terminal load balancer).
5. Matikan semua backend: website menampilkan "semua server mati".

## Catatan

Data disimpan di memori, jadi hilang jika SEMUA backend dimatikan. Cukup untuk demo konsep.
