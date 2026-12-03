// Load balancer + fault tolerance + replikasi.
//
//   - Round robin untuk request baca (GET)
//   - Health check berkala; backend mati otomatis dilewati (failover)
//   - Request gagal otomatis dicoba ke backend lain (retry)
//   - Penulisan (POST) disalin ke SEMUA backend yang hidup (replikasi)
//   - Backend yang hidup kembali otomatis disinkronkan datanya
//
// Jalankan: go run ./loadbalancer -port 8080
package main

import (
	"bytes"
	"encoding/json"
	"flag"
	"io"
	"log"
	"net/http"
	"strings"
	"sync"
	"time"
)

type Message struct {
	ID   int64  `json:"id"`
	Name string `json:"name"`
	Text string `json:"text"`
	Time string `json:"time"`
}

type Backend struct {
	Addr  string
	Alive bool
}

type Pool struct {
	mu   sync.Mutex
	list []*Backend
	next int
}

var client = &http.Client{Timeout: 2 * time.Second}

// aliveOrdered mengembalikan backend hidup, diputar urutannya (round robin).
func (p *Pool) aliveOrdered() []*Backend {
	p.mu.Lock()
	defer p.mu.Unlock()
	n := len(p.list)
	var out []*Backend
	for i := 0; i < n; i++ {
		b := p.list[(p.next+i)%n]
		if b.Alive {
			out = append(out, b)
		}
	}
	p.next = (p.next + 1) % n
	return out
}

// setAlive mengubah status; mengembalikan true jika status berubah.
func (p *Pool) setAlive(b *Backend, alive bool) bool {
	p.mu.Lock()
	defer p.mu.Unlock()
	changed := b.Alive != alive
	b.Alive = alive
	return changed
}

func (p *Pool) snapshot() []map[string]any {
	p.mu.Lock()
	defer p.mu.Unlock()
	out := []map[string]any{}
	for _, b := range p.list {
		out = append(out, map[string]any{"addr": b.Addr, "alive": b.Alive})
	}
	return out
}

func ping(addr string) bool {
	resp, err := client.Get("http://" + addr + "/health")
	if err != nil {
		return false
	}
	defer resp.Body.Close()
	return resp.StatusCode == http.StatusOK
}

// healthLoop mengecek semua backend setiap 2 detik.
func (p *Pool) healthLoop() {
	for {
		for _, b := range p.list {
			ok := ping(b.Addr)
			if p.setAlive(b, ok) {
				if ok {
					log.Printf("[+] %s HIDUP", b.Addr)
					go p.syncTo(b)
				} else {
					log.Printf("[-] %s MATI, dialihkan ke server lain", b.Addr)
				}
			}
		}
		time.Sleep(2 * time.Second)
	}
}

func fetchMessages(addr string) ([]Message, error) {
	resp, err := client.Get("http://" + addr + "/api/messages")
	if err != nil {
		return nil, err
	}
	defer resp.Body.Close()
	var msgs []Message
	err = json.NewDecoder(resp.Body).Decode(&msgs)
	return msgs, err
}

func replicate(addr string, m Message) error {
	body, _ := json.Marshal(m)
	resp, err := client.Post("http://"+addr+"/internal/replicate", "application/json", bytes.NewReader(body))
	if err != nil {
		return err
	}
	resp.Body.Close()
	return nil
}

// syncTo menyalin data dari backend sehat lain ke backend yang baru hidup.
func (p *Pool) syncTo(target *Backend) {
	for _, src := range p.aliveOrdered() {
		if src == target {
			continue
		}
		msgs, err := fetchMessages(src.Addr)
		if err != nil {
			continue
		}
		for _, m := range msgs {
			replicate(target.Addr, m)
		}
		log.Printf("[~] %s disinkronkan dari %s (%d pesan)", target.Addr, src.Addr, len(msgs))
		return
	}
}

func main() {
	port := flag.String("port", "8080", "port load balancer")
	backends := flag.String("backends", "127.0.0.1:8081,127.0.0.1:8082,127.0.0.1:8083", "daftar backend, pisah koma")
	flag.Parse()

	pool := &Pool{}
	for _, a := range strings.Split(*backends, ",") {
		pool.list = append(pool.list, &Backend{Addr: strings.TrimSpace(a)})
	}
	go pool.healthLoop()

	mux := http.NewServeMux()

	// Status backend untuk ditampilkan di frontend.
	mux.HandleFunc("/api/status", func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Content-Type", "application/json")
		json.NewEncoder(w).Encode(pool.snapshot())
	})

	mux.HandleFunc("/api/messages", func(w http.ResponseWriter, r *http.Request) {
		switch r.Method {
		case http.MethodGet:
			handleRead(pool, w)
		case http.MethodPost:
			handleWrite(pool, w, r)
		default:
			http.Error(w, "method tidak diizinkan", http.StatusMethodNotAllowed)
		}
	})

	// Frontend statis.
	mux.Handle("/", http.FileServer(http.Dir("frontend")))

	log.Printf("load balancer berjalan di http://localhost:%s", *port)
	log.Fatal(http.ListenAndServe(":"+*port, mux))
}

// handleRead: round robin + retry ke backend lain bila gagal.
func handleRead(p *Pool, w http.ResponseWriter) {
	for _, b := range p.aliveOrdered() {
		resp, err := client.Get("http://" + b.Addr + "/api/messages")
		if err != nil {
			if p.setAlive(b, false) {
				log.Printf("[-] %s gagal saat request, ditandai MATI", b.Addr)
			}
			continue // coba backend berikutnya
		}
		defer resp.Body.Close()
		w.Header().Set("Content-Type", "application/json")
		w.Header().Set("X-Served-By", b.Addr)
		w.WriteHeader(resp.StatusCode)
		io.Copy(w, resp.Body)
		return
	}
	http.Error(w, `{"error":"semua server mati"}`, http.StatusServiceUnavailable)
}

// handleWrite: salin pesan ke semua backend hidup (replikasi).
func handleWrite(p *Pool, w http.ResponseWriter, r *http.Request) {
	var in struct {
		Name string `json:"name"`
		Text string `json:"text"`
	}
	if err := json.NewDecoder(io.LimitReader(r.Body, 1<<16)).Decode(&in); err != nil {
		http.Error(w, "body tidak valid", http.StatusBadRequest)
		return
	}
	in.Name, in.Text = strings.TrimSpace(in.Name), strings.TrimSpace(in.Text)
	if in.Name == "" || in.Text == "" || len(in.Name) > 50 || len(in.Text) > 500 {
		http.Error(w, "nama dan pesan wajib diisi (maks 50 / 500 karakter)", http.StatusBadRequest)
		return
	}

	now := time.Now()
	msg := Message{ID: now.UnixNano(), Name: in.Name, Text: in.Text, Time: now.Format("02 Jan 2006 15:04:05")}

	ok := 0
	for _, b := range p.aliveOrdered() {
		if err := replicate(b.Addr, msg); err != nil {
			if p.setAlive(b, false) {
				log.Printf("[-] %s gagal saat replikasi, ditandai MATI", b.Addr)
			}
			continue
		}
		ok++
	}
	if ok == 0 {
		http.Error(w, `{"error":"semua server mati"}`, http.StatusServiceUnavailable)
		return
	}
	w.Header().Set("Content-Type", "application/json")
	w.WriteHeader(http.StatusCreated)
	json.NewEncoder(w).Encode(map[string]any{"message": msg, "replicated_to": ok})
}
