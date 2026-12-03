// Backend: server aplikasi buku tamu (guestbook).
// Data disimpan di memori. Replikasi dilakukan oleh load balancer
// lewat endpoint /internal/replicate.
//
// Jalankan: go run ./backend -port 8081
package main

import (
	"encoding/json"
	"flag"
	"log"
	"net/http"
	"sort"
	"sync"
)

type Message struct {
	ID   int64  `json:"id"`
	Name string `json:"name"`
	Text string `json:"text"`
	Time string `json:"time"`
}

type Store struct {
	mu   sync.RWMutex
	msgs map[int64]Message
}

func (s *Store) Add(m Message) {
	s.mu.Lock()
	defer s.mu.Unlock()
	s.msgs[m.ID] = m // idempotent: ID yang sama tidak akan dobel
}

func (s *Store) List() []Message {
	s.mu.RLock()
	defer s.mu.RUnlock()
	out := make([]Message, 0, len(s.msgs))
	for _, m := range s.msgs {
		out = append(out, m)
	}
	sort.Slice(out, func(i, j int) bool { return out[i].ID < out[j].ID })
	return out
}

func main() {
	port := flag.String("port", "8081", "port backend")
	flag.Parse()
	name := ":" + *port

	store := &Store{msgs: make(map[int64]Message)}
	mux := http.NewServeMux()

	// Dipakai load balancer untuk mengecek apakah server masih hidup.
	mux.HandleFunc("/health", func(w http.ResponseWriter, r *http.Request) {
		w.Write([]byte("ok"))
	})

	// Membaca semua pesan.
	mux.HandleFunc("/api/messages", func(w http.ResponseWriter, r *http.Request) {
		if r.Method != http.MethodGet {
			http.Error(w, "method tidak diizinkan", http.StatusMethodNotAllowed)
			return
		}
		w.Header().Set("Content-Type", "application/json")
		w.Header().Set("X-Server", name)
		json.NewEncoder(w).Encode(store.List())
	})

	// Menerima salinan pesan dari load balancer (replikasi / sinkronisasi).
	mux.HandleFunc("/internal/replicate", func(w http.ResponseWriter, r *http.Request) {
		if r.Method != http.MethodPost {
			http.Error(w, "method tidak diizinkan", http.StatusMethodNotAllowed)
			return
		}
		var m Message
		if err := json.NewDecoder(r.Body).Decode(&m); err != nil || m.ID == 0 {
			http.Error(w, "body tidak valid", http.StatusBadRequest)
			return
		}
		store.Add(m)
		log.Printf("[%s] pesan #%d disimpan", name, m.ID)
		w.WriteHeader(http.StatusNoContent)
	})

	log.Printf("backend %s berjalan", name)
	log.Fatal(http.ListenAndServe(name, mux))
}
