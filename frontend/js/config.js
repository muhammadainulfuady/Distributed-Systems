(function () {
    var host = window.location.hostname || 'localhost';
    var savedBase = localStorage.getItem('api_base');
    var apiBase = savedBase || ('http://' + host + ':5000');

    function getToken() {
        return localStorage.getItem('auth_token') || '';
    }

    function getUser() {
        try {
            var raw = localStorage.getItem('auth_user');
            return raw ? JSON.parse(raw) : null;
        } catch (e) {
            return null;
        }
    }

    function setAuth(token, user) {
        localStorage.setItem('auth_token', token);
        localStorage.setItem('auth_user', JSON.stringify(user));
    }

    function clearAuth() {
        localStorage.removeItem('auth_token');
        localStorage.removeItem('auth_user');
    }

    function apiFetch(path, options) {
        var opts = options || {};
        var headers = Object.assign({}, opts.headers || {});
        var token = getToken();
        if (token && !headers.Authorization) {
            headers.Authorization = 'Bearer ' + token;
        }
        opts.headers = headers;
        return fetch(apiBase + path, opts);
    }

    function renderAuthNav() {
        var container = document.getElementById('nav-auth');
        if (!container) { return; }

        var user = getUser();
        var token = getToken();
        container.innerHTML = '';

        if (token && user) {
            var pill = document.createElement('span');
            pill.className = 'user-pill';
            pill.textContent = user.username;

            var btnLogout = document.createElement('button');
            btnLogout.type = 'button';
            btnLogout.className = 'btn btn-secondary btn-small';
            btnLogout.textContent = 'Logout';
            btnLogout.addEventListener('click', function () {
                apiFetch('/logout', { method: 'POST' }).finally(function () {
                    clearAuth();
                    window.location.href = 'login.html';
                });
            });

            container.appendChild(pill);
            container.appendChild(btnLogout);
        } else {
            var loginLink = document.createElement('a');
            loginLink.href = 'login.html';
            loginLink.className = 'btn btn-secondary btn-small';
            loginLink.textContent = 'Login';

            var regLink = document.createElement('a');
            regLink.href = 'register.html';
            regLink.className = 'btn btn-primary btn-small';
            regLink.textContent = 'Register';

            container.appendChild(loginLink);
            container.appendChild(regLink);
        }
    }

    window.AppConfig = {
        API_BASE: apiBase,
        getToken: getToken,
        getUser: getUser,
        setAuth: setAuth,
        clearAuth: clearAuth,
        apiFetch: apiFetch,
        renderAuthNav: renderAuthNav
    };

    document.addEventListener('DOMContentLoaded', renderAuthNav);
})();
