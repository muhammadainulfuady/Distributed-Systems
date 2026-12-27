(function () {
    var form       = document.getElementById('form-unggah');
    var input      = document.getElementById('gambar');
    var zone       = document.getElementById('dropzone');
    var idle       = document.getElementById('zone-idle');
    var selected   = document.getElementById('zone-selected');
    var preview    = document.getElementById('preview-img');
    var nameEl     = document.getElementById('file-name');
    var metaEl     = document.getElementById('file-meta');
    var removeBtn  = document.getElementById('btn-hapus');
    var errorEl    = document.getElementById('gambar-error');
    var statusEl   = document.getElementById('status');
    var submitBtn  = document.getElementById('btn-kirim');
    var authWarn   = document.getElementById('auth-warning');
    var hasilCard  = document.getElementById('hasil');
    var btnReset   = document.getElementById('btn-reset-hasil');
    var btnClearCache = document.getElementById('btn-clear-cache');

    var maxMb     = parseFloat(form.dataset.maxMb) || 5;
    var maxBytes  = maxMb * 1024 * 1024;
    var allowed   = form.dataset.types.split(',');
    var objectUrl = null;
    var depth     = 0;

    function humanSize(bytes) {
        if (bytes < 1024) { return bytes + ' B'; }
        if (bytes < 1024 * 1024) { return (bytes / 1024).toFixed(1) + ' KB'; }
        return (bytes / (1024 * 1024)).toFixed(2) + ' MB';
    }

    function showError(message) {
        errorEl.textContent = message || '';
        errorEl.hidden = !message;
        zone.classList.toggle('has-error', !!message);
    }

    function clearSelection() {
        input.value = '';
        if (objectUrl) { URL.revokeObjectURL(objectUrl); objectUrl = null; }
        preview.removeAttribute('src');
        selected.hidden = true;
        idle.hidden = false;
        submitBtn.disabled = true;
    }

    function validate(file) {
        if (allowed.indexOf(file.type) === -1) {
            return 'Format tidak didukung. Gunakan JPG, JPEG, PNG, WEBP, atau BMP.';
        }
        if (file.size > maxBytes) {
            return 'Ukuran gambar ' + humanSize(file.size) + ' melebihi batas ' + maxMb + ' MB.';
        }
        return '';
    }

    function putInInput(file, fileList) {
        try {
            var dt = new DataTransfer();
            dt.items.add(file);
            input.files = dt.files;
        } catch (e) {
            if (fileList) { input.files = fileList; }
        }
    }

    function handleFiles(files, fromDrop) {
        if (!files || !files.length) { return; }
        var file = files[0];
        var message = validate(file);

        if (message) {
            clearSelection();
            showError(message);
            statusEl.textContent = message;
            return;
        }

        if (fromDrop) { putInInput(file, files); }

        if (objectUrl) { URL.revokeObjectURL(objectUrl); }
        objectUrl = URL.createObjectURL(file);
        preview.src = objectUrl;
        nameEl.textContent = file.name;
        metaEl.textContent = humanSize(file.size) + ' \u00B7 ' + (file.type.replace('image/', '').toUpperCase());
        idle.hidden = true;
        selected.hidden = false;
        submitBtn.disabled = false;

        showError(files.length > 1 ? 'Hanya satu gambar yang diproses. Gambar pertama dipakai.' : '');
        if (files.length > 1) { zone.classList.remove('has-error'); }
        statusEl.textContent = 'Gambar ' + file.name + ' siap diklasifikasikan.';
    }

    function renderResult(data) {
        var resultImg = document.getElementById('hasil-img');
        if (objectUrl) {
            resultImg.src = objectUrl;
            resultImg.hidden = false;
        } else {
            resultImg.hidden = true;
        }

        document.getElementById('hasil-kelas').textContent = data.kelas || '-';
        var kVal = (data.broadcast_info && data.broadcast_info.k) ? data.broadcast_info.k : '-';
        document.getElementById('hasil-k').textContent = 'Nilai K = ' + kVal +
            ' \u00B7 Mode = ' + (data.backend_mode || 'mpi4py');

        var cacheBadge = document.getElementById('hasil-cache-badge');
        var isHit = data.cache === 'HIT';
        cacheBadge.textContent = 'Cache: ' + (data.cache || 'MISS');
        cacheBadge.className = 'badge ' + (isHit ? 'badge-hit' : 'badge-miss');

        // Tabel 3 Model + Voting
        var tbody = document.getElementById('hasil-model-body');
        tbody.innerHTML = '';
        var rows = [
            { nama: 'M1', ket: 'Z-score + Euclidean', val: data.m1 },
            { nama: 'M2', ket: 'Z-score + Manhattan', val: data.m2 },
            { nama: 'M3', ket: 'Z-score + Euclidean', val: data.m3 }
        ];
        rows.forEach(function (r) {
            var tr = document.createElement('tr');
            tr.innerHTML = '<td>' + r.nama + '</td><td>' + r.ket + '</td><td>' + (r.val || '-') + '</td>';
            tbody.appendChild(tr);
        });
        var trFinal = document.createElement('tr');
        trFinal.className = 'final';
        trFinal.innerHTML = '<td>Voting</td><td>suara terbanyak</td><td>' + (data.voting || data.kelas || '-') + '</td>';
        tbody.appendChild(trFinal);

        // Info MPI Broadcast, Caching, Rate Limiting & Concurrency
        var mpiMeta = document.getElementById('mpi-meta');
        mpiMeta.innerHTML = '';
        var badges = [
            'MPI Broadcast: ' + ((data.distributed_topics && data.distributed_topics.mpi_broadcast) ? 'Aktif' : 'Tidak'),
            'MPI Nodes: ' + (data.mpi_nodes_used || '-'),
            'Waktu Eksekusi: ' + (data.execution_ms || '-') + ' ms'
        ];
        if (data.cache_info) {
            badges.push('Cache Hit/Miss: ' + data.cache_info.hits + '/' + data.cache_info.misses);
        }
        if (data.rate_limit) {
            badges.push('Sisa Kuota: ' + data.rate_limit.remaining + '/' + data.rate_limit.limit + ' (' + data.rate_limit.window_seconds + 's)');
        }
        if (data.concurrency) {
            badges.push('Konkurensi: ' + data.concurrency.active + '/' + data.concurrency.max_concurrent + ' aktif');
        }
        badges.forEach(function (text) {
            var span = document.createElement('span');
            span.className = 'badge';
            span.textContent = text;
            mpiMeta.appendChild(span);
        });

        var workerBody = document.getElementById('mpi-workers-body');
        workerBody.innerHTML = '';
        var bInfo = data.broadcast_info || {};
        var cInfo = data.cache_info || {};
        var rlInfo = data.rate_limit || {};
        var concInfo = data.concurrency || {};
        var summaryRows = [
            {
                name: 'MPI Broadcast',
                val: (bInfo.nodes_reached || data.mpi_nodes_used || '-') + ' proses',
                note: 'Root rank ' + (bInfo.root_rank !== undefined ? bInfo.root_rank : 0) + ' (' + (bInfo.host || '-') + '), ' + (bInfo.total_rows || '-') + ' baris dataset'
            },
            {
                name: 'In-Memory Caching',
                val: data.cache || 'MISS',
                note: 'TTL ' + (cInfo.ttl_seconds || 300) + 's \u00B7 Ukuran ' + (cInfo.size !== undefined ? cInfo.size : '-') + ' item \u00B7 Key ' + (data.cache_key || '-')
            },
            {
                name: 'Rate Limiting',
                val: (rlInfo.remaining !== undefined ? rlInfo.remaining : '-') + ' / ' + (rlInfo.limit !== undefined ? rlInfo.limit : '-'),
                note: 'Sliding window ' + (rlInfo.window_seconds || 60) + ' detik per client (HTTP 429 jika penuh)'
            },
            {
                name: 'Concurrency Control',
                val: 'Maks ' + (concInfo.max_concurrent !== undefined ? concInfo.max_concurrent : '-') + ' paralel',
                note: 'Aktif: ' + (concInfo.active !== undefined ? concInfo.active : 0) + ' \u00B7 Antre: ' + (concInfo.queued !== undefined ? concInfo.queued : 0) + ' \u00B7 Puncak: ' + (concInfo.max_active_seen !== undefined ? concInfo.max_active_seen : 0)
            }
        ];
        summaryRows.forEach(function (s) {
            var tr = document.createElement('tr');
            tr.innerHTML =
                '<td><strong>' + s.name + '</strong></td>' +
                '<td>' + s.val + '</td>' +
                '<td>' + s.note + '</td>';
            workerBody.appendChild(tr);
        });

        hasilCard.hidden = false;
        if (!window.matchMedia('(prefers-reduced-motion: reduce)').matches) {
            hasilCard.scrollIntoView({ behavior: 'smooth', block: 'start' });
        }
    }

    function checkAuthBanner() {
        if (authWarn) {
            authWarn.hidden = !!window.AppConfig.getToken();
        }
    }

    input.addEventListener('change', function () { handleFiles(input.files, false); });

    zone.addEventListener('click', function (e) {
        if (e.target.closest('button, label, input')) { return; }
        input.click();
    });

    zone.addEventListener('dragenter', function (e) {
        e.preventDefault(); depth++; zone.classList.add('is-dragover');
    });
    zone.addEventListener('dragover', function (e) {
        e.preventDefault();
        if (e.dataTransfer) { e.dataTransfer.dropEffect = 'copy'; }
    });
    zone.addEventListener('dragleave', function () {
        depth = Math.max(0, depth - 1);
        if (!depth) { zone.classList.remove('is-dragover'); }
    });
    zone.addEventListener('drop', function (e) {
        e.preventDefault(); depth = 0; zone.classList.remove('is-dragover');
        handleFiles(e.dataTransfer.files, true);
    });

    ['dragover', 'drop'].forEach(function (name) {
        window.addEventListener(name, function (e) { e.preventDefault(); });
    });

    document.addEventListener('paste', function (e) {
        if (e.clipboardData && e.clipboardData.files && e.clipboardData.files.length) {
            handleFiles(e.clipboardData.files, true);
        }
    });

    removeBtn.addEventListener('click', function (e) {
        e.preventDefault(); e.stopPropagation();
        clearSelection(); showError('');
        statusEl.textContent = 'Pilihan gambar dihapus.';
    });

    if (btnReset) {
        btnReset.addEventListener('click', function () {
            hasilCard.hidden = true;
            clearSelection();
            showError('');
        });
    }

    if (btnClearCache) {
        btnClearCache.addEventListener('click', function () {
            window.AppConfig.apiFetch('/cache-clear', { method: 'POST' })
                .then(function (res) { return res.json(); })
                .then(function (data) {
                    if (data.error) { showError(data.error); return; }
                    statusEl.textContent = 'Cache API dibersihkan.';
                    alert('Cache berhasil dibersihkan.');
                })
                .catch(function () {
                    showError('Gagal membersihkan cache.');
                });
        });
    }

    form.addEventListener('submit', function (e) {
        e.preventDefault();
        if (!input.files || !input.files.length) {
            showError('Pilih gambar terlebih dahulu.');
            return;
        }
        if (!window.AppConfig.getToken()) {
            showError('Silakan login terlebih dahulu untuk melakukan klasifikasi.');
            checkAuthBanner();
            return;
        }

        showError('');
        submitBtn.classList.add('is-loading');
        submitBtn.textContent = 'Memproses';
        submitBtn.disabled = true;

        var fd = new FormData();
        fd.append('gambar', input.files[0]);

        window.AppConfig.apiFetch('/analisis-mpi', {
            method: 'POST',
            body: fd
        })
        .then(function (res) {
            return res.json().then(function (data) {
                return { status: res.status, ok: res.ok, data: data };
            });
        })
        .then(function (result) {
            if (result.status === 401) {
                window.AppConfig.clearAuth();
                window.AppConfig.renderAuthNav();
                checkAuthBanner();
                showError('Sesi berakhir. Silakan login kembali.');
                return;
            }
            if (result.status === 429) {
                var retrySec = result.data.retry_after_seconds ? (' Tunggu ' + result.data.retry_after_seconds + ' detik.') : '';
                showError((result.data.error || 'Terlalu banyak permintaan.') + retrySec);
                return;
            }
            if (result.status === 503) {
                showError(result.data.error || 'Server sedang sibuk memproses antrean lain.');
                return;
            }
            if (!result.ok) {
                var errMsg = result.data.error || 'Gagal memproses gambar.';
                if (result.data.details) {
                    errMsg += ' (' + result.data.details + ')';
                }
                showError(errMsg);
                return;
            }
            renderResult(result.data);
        })
        .catch(function () {
            showError('Gagal terhubung ke server API (' + window.AppConfig.API_BASE + ').');
        })
        .finally(function () {
            submitBtn.classList.remove('is-loading');
            submitBtn.textContent = 'Klasifikasikan';
            submitBtn.disabled = !(input.files && input.files.length);
        });
    });

    document.addEventListener('DOMContentLoaded', checkAuthBanner);
})();
