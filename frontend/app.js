const $ = (id) => document.getElementById(id);

async function loadMessages() {
  try {
    const res = await fetch("/api/messages");
    if (!res.ok) throw new Error("semua server mati");
    $("served-by").textContent = res.headers.get("X-Served-By") || "-";
    const msgs = await res.json();
    const list = $("list");
    list.innerHTML = "";
    if (msgs.length === 0) {
      const li = document.createElement("li");
      li.className = "empty";
      li.textContent = "Belum ada pesan.";
      list.appendChild(li);
      return;
    }
    for (const m of msgs.slice().reverse()) {
      const li = document.createElement("li");
      const meta = document.createElement("div");
      meta.className = "meta";
      meta.textContent = m.name + " • " + m.time;
      const body = document.createElement("div");
      body.className = "body";
      body.textContent = m.text; // textContent: aman dari XSS
      li.append(meta, body);
      list.appendChild(li);
    }
  } catch (e) {
    $("served-by").textContent = "tidak ada (semua server mati)";
  }
}

async function loadStatus() {
  try {
    const res = await fetch("/api/status");
    const servers = await res.json();
    const box = $("servers");
    box.innerHTML = "";
    for (const s of servers) {
      const span = document.createElement("span");
      span.className = "badge " + (s.alive ? "up" : "down");
      span.textContent = s.addr + (s.alive ? " • HIDUP" : " • MATI");
      box.appendChild(span);
    }
  } catch (e) {
    $("servers").textContent = "Load balancer tidak terjangkau";
  }
}

$("form").addEventListener("submit", async (ev) => {
  ev.preventDefault();
  const info = $("info");
  info.className = "info";
  info.textContent = "Mengirim...";
  try {
    const res = await fetch("/api/messages", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name: $("name").value, text: $("text").value }),
    });
    if (!res.ok) throw new Error((await res.text()).trim());
    const data = await res.json();
    info.textContent =
      "Terkirim, disalin ke " + data.replicated_to + " server.";
    $("text").value = "";
    loadMessages();
  } catch (e) {
    info.className = "info error";
    info.textContent = "Gagal: " + e.message;
  }
});

loadMessages();
loadStatus();
setInterval(loadMessages, 3000);
setInterval(loadStatus, 2000);
