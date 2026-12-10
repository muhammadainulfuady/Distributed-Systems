(function () {
    var form = document.getElementById('auth-form');
    if (!form) { return; }

    var mode = form.dataset.mode; // "login" atau "register"
    var alertEl = document.getElementById('auth-alert');
    var submitBtn = document.getElementById('auth-submit');

    function showAlert(msg, isOk) {
        alertEl.textContent = msg;
        alertEl.className = 'alert ' + (isOk ? 'alert-ok' : 'alert-error');
        alertEl.hidden = false;
    }

    form.addEventListener('submit', function (e) {
        e.preventDefault();
        alertEl.hidden = true;

        var username = document.getElementById('username').value.trim();
        var password = document.getElementById('password').value;

        if (mode === 'register') {
            var confirmEl = document.getElementById('confirm-password');
            if (confirmEl && password !== confirmEl.value) {
                showAlert('Konfirmasi password tidak cocok.', false);
                return;
            }
        }

        submitBtn.disabled = true;
        var originalText = submitBtn.textContent;
        submitBtn.textContent = 'Memproses...';

        var endpoint = mode === 'register' ? '/register' : '/login';

        window.AppConfig.apiFetch(endpoint, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ username: username, password: password })
        })
        .then(function (res) {
            return res.json().then(function (data) {
                return { ok: res.ok, data: data };
            });
        })
        .then(function (result) {
            if (!result.ok) {
                showAlert(result.data.error || 'Terjadi kesalahan.', false);
                submitBtn.disabled = false;
                submitBtn.textContent = originalText;
                return;
            }

            if (mode === 'register') {
                showAlert('Registrasi berhasil! Mengalihkan ke halaman login...', true);
                setTimeout(function () {
                    window.location.href = 'login.html';
                }, 1000);
                return;
            }

            window.AppConfig.setAuth(result.data.token, result.data.user);
            window.location.href = 'index.html';
        })
        .catch(function () {
            showAlert('Gagal terhubung ke server API (' + window.AppConfig.API_BASE + ').', false);
            submitBtn.disabled = false;
            submitBtn.textContent = originalText;
        });
    });
})();
