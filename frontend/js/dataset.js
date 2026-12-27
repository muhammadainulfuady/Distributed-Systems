(function () {
    var btns = document.querySelectorAll('.tab-btn');
    var panels = document.querySelectorAll('.tab-panel');
    btns.forEach(function (btn) {
        btn.addEventListener('click', function () {
            var target = btn.dataset.tab;
            btns.forEach(function (b) { b.classList.remove('active'); });
            panels.forEach(function (p) { p.classList.remove('active'); });
            btn.classList.add('active');
            document.getElementById('tab-' + target).classList.add('active');
        });
    });

    var distribusiKelas = [
        { kelas: 'DERMASON', jumlah: 3546, warna: '#6B5E52' },
        { kelas: 'SIRA', jumlah: 2636, warna: '#6B5E52' },
        { kelas: 'SEKER', jumlah: 2027, warna: '#6B5E52' },
        { kelas: 'HOROZ', jumlah: 1928, warna: '#6B5E52' },
        { kelas: 'CALI', jumlah: 1630, warna: '#6B5E52' },
        { kelas: 'BARBUNYA', jumlah: 1322, warna: '#6B5E52' },
        { kelas: 'BOMBAY', jumlah: 522, warna: '#6B5E52' }
    ];
    var totalData = distribusiKelas.reduce(function (acc, i) { return acc + i.jumlah; }, 0);

    var barList = document.getElementById('distribusi-bars');
    if (barList) {
        distribusiKelas.forEach(function (item) {
            var pct = ((item.jumlah / totalData) * 100).toFixed(1);
            var div = document.createElement('div');
            div.className = 'bar-item';
            div.innerHTML =
                '<span class="bar-label">' + item.kelas + '</span>' +
                '<div class="bar-track"><div class="bar-fill" style="width:' + pct + '%;background:' + item.warna + ';"></div></div>' +
                '<span class="bar-count">' + item.jumlah.toLocaleString('id-ID') + ' <span style="font-weight:400">(' + pct + '%)</span></span>';
            barList.appendChild(div);
        });
    }

    var fiturList = [
        { nama: 'Area', Type: 'Integer', min: 20420, max: 254616, mean: 53048.28, std: 29324.10, grup: 'Ukuran', deskripsi: 'Luas area biji dalam piksel.' },
        { nama: 'Perimeter', Type: 'Continuous', min: 524.74, max: 1985.37, mean: 855.28, std: 214.29, grup: 'Ukuran', deskripsi: 'Keliling tepi biji.' },
        { nama: 'MajorAxisLength', Type: 'Continuous', min: 183.60, max: 738.86, mean: 320.14, std: 85.69, grup: 'Ukuran', deskripsi: 'Panjang sumbu utama elips yang menyelimuti biji.' },
        { nama: 'MinorAxisLength', Type: 'Continuous', min: 122.51, max: 460.20, mean: 202.27, std: 44.97, grup: 'Ukuran', deskripsi: 'Panjang sumbu kecil elips yang menyelimuti biji.' },
        { nama: 'ConvexArea', Type: 'Integer', min: 20684, max: 263261, mean: 53768.20, std: 29774.92, grup: 'Ukuran', deskripsi: 'Luas area cembung (convex hull) biji.' },
        { nama: 'EquivDiameter', Type: 'Continuous', min: 161.24, max: 569.37, mean: 253.06, std: 59.18, grup: 'Ukuran', deskripsi: 'Diameter lingkaran yang areanya setara dengan area biji.' },
        { nama: 'AspectRation', Type: 'Continuous', min: 1.02, max: 2.43, mean: 1.58, std: 0.25, grup: 'Bentuk', deskripsi: 'Rasio sumbu utama terhadap sumbu kecil.' },
        { nama: 'Eccentricity', Type: 'Continuous', min: 0.22, max: 0.91, mean: 0.75, std: 0.09, grup: 'Bentuk', deskripsi: 'Eksentrisitas elips penyesuai (0 = lingkaran, 1 = lonjong).' },
        { nama: 'Extent', Type: 'Continuous', min: 0.56, max: 0.87, mean: 0.75, std: 0.05, grup: 'Bentuk', deskripsi: 'Rasio area biji terhadap area bounding box-nya.' },
        { nama: 'Solidity', Type: 'Continuous', min: 0.92, max: 0.99, mean: 0.99, std: 0.003, grup: 'Bentuk', deskripsi: 'Rasio area biji terhadap convex area.' },
        { nama: 'roundness', Type: 'Continuous', min: 0.49, max: 0.99, mean: 0.87, std: 0.06, grup: 'Bentuk', deskripsi: 'Kebulatan biji: 4*pi*Area / Perimeter^2.' },
        { nama: 'Compactness', Type: 'Continuous', min: 0.64, max: 0.99, mean: 0.80, std: 0.06, grup: 'Bentuk', deskripsi: 'Ukuran kekompakan bentuk biji.' },
        { nama: 'ShapeFactor1', Type: 'Continuous', min: 0.0025, max: 0.0100, mean: 0.0063, std: 0.0012, grup: 'ShapeFactor', deskripsi: 'MajorAxisLength / Area — faktor kelangsingan.' },
        { nama: 'ShapeFactor2', Type: 'Continuous', min: 0.0007, max: 0.0033, mean: 0.0040, std: 0.0005, grup: 'ShapeFactor', deskripsi: 'MinorAxisLength / Area — faktor lebar relatif.' },
        { nama: 'ShapeFactor3', Type: 'Continuous', min: 0.41, max: 0.97, mean: 0.64, std: 0.10, grup: 'ShapeFactor', deskripsi: 'Faktor kebulatan berbasis sumbu utama.' },
        { nama: 'ShapeFactor4', Type: 'Continuous', min: 0.95, max: 1.00, mean: 0.998, std: 0.003, grup: 'ShapeFactor', deskripsi: 'Faktor eliptisitas biji.' }
    ];

    var featBody = document.getElementById('fitur-table-body');
    if (featBody) {
        fiturList.forEach(function (f, i) {
            var tr = document.createElement('tr');
            tr.innerHTML =
                '<td style="color:var(--muted);font-size:.8rem">' + (i + 1) + '</td>' +
                '<td><strong>' + f.nama + '</strong></td>' +
                '<td><span class="grup-badge grup-' + f.grup + '">' + f.grup + '</span></td>' +
                '<td style="font-family:monospace;font-size:.8rem">' + f.Type + '</td>' +
                '<td>' + f.min.toFixed(2) + '</td>' +
                '<td>' + f.max.toFixed(2) + '</td>' +
                '<td>' + f.mean.toFixed(2) + '</td>' +
                '<td>' + f.std.toFixed(4) + '</td>' +
                '<td style="color:var(--muted);font-size:.8rem;min-width:220px">' + f.deskripsi + '</td>';
            featBody.appendChild(tr);
        });
    }

    var anovaList = [
        { fitur: 'Area', stat: 29017.510 },
        { fitur: 'ConvexArea', stat: 28961.791 },
        { fitur: 'EquivDiameter', stat: 25444.548 },
        { fitur: 'Perimeter', stat: 24283.664 },
        { fitur: 'MinorAxisLength', stat: 22442.386 },
        { fitur: 'MajorAxisLength', stat: 21622.238 },
        { fitur: 'ShapeFactor2', stat: 12329.884 },
        { fitur: 'ShapeFactor1', stat: 12081.321 },
        { fitur: 'AspectRation', stat: 10376.979 },
        { fitur: 'Compactness', stat: 10166.118 }
    ];
    var anovaWrap = document.getElementById('anova-bars');
    if (anovaWrap) {
        var maxStat = anovaList[0].stat;
        anovaList.forEach(function (a) {
            var pct = ((a.stat / maxStat) * 100).toFixed(1);
            var row = document.createElement('div');
            row.className = 'anova-row';
            row.innerHTML =
                '<span class="anova-name">' + a.fitur + '</span>' +
                '<div class="bar-track"><div class="bar-fill" style="width:' + pct + '%;background:var(--btn);"></div></div>' +
                '<span class="anova-val">' + a.stat.toFixed(1) + '</span>';
            anovaWrap.appendChild(row);
        });
    }

    var statusEl = document.getElementById('api-live-status');
    if (statusEl && window.AppConfig) {
        window.AppConfig.apiFetch('/info')
            .then(function (r) { return r.json(); })
            .then(function (info) {
                var rlText = info.rate_limit
                    ? (info.rate_limit.max_requests + ' req/' + info.rate_limit.window_seconds + 's')
                    : '-';
                var concText = info.concurrency
                    ? (info.concurrency.active + '/' + info.concurrency.max_concurrent)
                    : '-';
                statusEl.textContent = 'API Online (' + info.server + ') \u00B7 Model: ' +
                    info.model_version + ' \u00B7 MPI Nodes: ' + info.mpi_process_count +
                    ' \u00B7 Cache: ' + (info.cache ? info.cache.size : 0) +
                    ' \u00B7 Rate Limit: ' + rlText +
                    ' \u00B7 Konkurensi: ' + concText;
            })
            .catch(function () {
                statusEl.textContent = 'API Offline (pastikan python api.py berjalan di port 5000).';
            });
    }
})();
