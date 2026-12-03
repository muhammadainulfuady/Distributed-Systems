/**
 * Modul API Client (Vanilla JS Fetch API)
 * Berkomunikasi dengan Backend REST API Native PHP.
 */
window.MpiApiClient = (() => {
  let baseUrl = "http://localhost:8000";

  function setBaseUrl(url) {
    baseUrl = String(url || "").trim().replace(/\/+$/, "");
  }

  function getBaseUrl() {
    return baseUrl;
  }

  async function request(path, options = {}) {
    const endpoint = `${baseUrl}${path}`;
    const response = await fetch(endpoint, {
      headers: {
        "Content-Type": "application/json",
        Accept: "application/json",
      },
      ...options,
    });

    const text = await response.text();
    let data = null;

    try {
      data = text ? JSON.parse(text) : {};
    } catch {
      throw new Error(`Respons server bukan JSON yang valid (HTTP ${response.status}).`);
    }

    if (!response.ok) {
      const msg = data && data.message ? data.message : `Permintaan gagal (HTTP ${response.status}).`;
      throw new Error(msg);
    }

    return data;
  }

  function checkHealth() {
    return request("/api/health", { method: "GET" });
  }

  function getOperations() {
    return request("/api/mpi/operations", { method: "GET" });
  }

  function runSimulation(payload) {
    return request("/api/mpi/run", {
      method: "POST",
      body: JSON.stringify(payload),
    });
  }

  return {
    setBaseUrl,
    getBaseUrl,
    checkHealth,
    getOperations,
    runSimulation,
  };
})();
