/**
 * Logika Utama Frontend MPI-SimWeb (Vanilla JavaScript)
 * Mengelola state UI, pemanggilan API PHP, dan pemutaran trace step-by-step.
 */
(() => {
  const state = {
    operations: [],
    lastResult: null,
    activeStepIndex: -1,
    playTimerId: null,
  };

  const els = {
    apiStatusPill: document.getElementById("apiStatusPill"),
    apiStatusText: document.getElementById("apiStatusText"),
    apiBaseInput: document.getElementById("apiBaseInput"),
    btnReconnect: document.getElementById("btnReconnect"),
    mpiForm: document.getElementById("mpiForm"),
    operationSelect: document.getElementById("operationSelect"),
    operationDescription: document.getElementById("operationDescription"),
    commSizeInput: document.getElementById("commSizeInput"),
    commSizeBadge: document.getElementById("commSizeBadge"),
    broadcastGroup: document.getElementById("broadcastGroup"),
    broadcastInput: document.getElementById("broadcastInput"),
    dataInput: document.getElementById("dataInput"),
    btnRandomData: document.getElementById("btnRandomData"),
    formErrorBanner: document.getElementById("formErrorBanner"),
    btnRunMpi: document.getElementById("btnRunMpi"),
    btnPlayTrace: document.getElementById("btnPlayTrace"),
    btnNextStep: document.getElementById("btnNextStep"),
    btnResetTrace: document.getElementById("btnResetTrace"),
    stepCounterTag: document.getElementById("stepCounterTag"),
    stepMessageText: document.getElementById("stepMessageText"),
    ranksGrid: document.getElementById("ranksGrid"),
    metricFinalResult: document.getElementById("metricFinalResult"),
    metricOperationName: document.getElementById("metricOperationName"),
    metricTotalMessages: document.getElementById("metricTotalMessages"),
    metricCommSize: document.getElementById("metricCommSize"),
    metricExecTime: document.getElementById("metricExecTime"),
    traceSummaryBadge: document.getElementById("traceSummaryBadge"),
    traceConsoleList: document.getElementById("traceConsoleList"),
  };

  function setStatus(mode, text) {
    els.apiStatusPill.classList.remove("status-checking", "status-online", "status-offline");
    els.apiStatusPill.classList.add(`status-${mode}`);
    els.apiStatusText.textContent = text;
  }

  function showError(message) {
    els.formErrorBanner.textContent = message;
    els.formErrorBanner.classList.remove("is-hidden");
  }

  function hideError() {
    els.formErrorBanner.textContent = "";
    els.formErrorBanner.classList.add("is-hidden");
  }

  function formatValue(val) {
    if (Array.isArray(val)) {
      return `[${val.join(", ")}]`;
    }
    if (val && typeof val === "object") {
      if (Array.isArray(val.scaled)) {
        return `x${val.multiplier} -> [${val.scaled.join(", ")}] (sum: ${val.sum})`;
      }
      return JSON.stringify(val);
    }
    return String(val);
  }

  function renderIdleTopology(commSize) {
    const cards = [];
    for (let rank = 0; rank < commSize; rank++) {
      const isMaster = rank === 0;
      cards.push(`
        <article class="rank-card ${isMaster ? "is-master" : ""}" data-rank="${rank}">
          <div class="rank-head">
            <div class="rank-title-wrap">
              <span class="rank-role">${isMaster ? "Master Node" : "Worker Node"}</span>
              <span class="rank-id">Rank ${rank}</span>
            </div>
            <span class="rank-state-pill">Idle</span>
          </div>
          <div class="rank-block">
            <span class="label-sm">LOCAL DATA</span>
            <span class="rank-mono">[ menunggu API ]</span>
          </div>
          <div class="rank-block">
            <span class="label-sm">PARTIAL RESULT</span>
            <span class="rank-mono">—</span>
          </div>
        </article>
      `);
    }
    els.ranksGrid.innerHTML = cards.join("");
  }

  function renderRanksFromResult(result, activeStep = null) {
    const ranks = result.ranks || [];
    els.ranksGrid.innerHTML = ranks
      .map((item) => {
        const isMaster = item.rank === 0;
        let stateClass = "";
        let stateLabel = "Selesai";

        if (activeStep) {
          if (activeStep.primitive === "LOCAL_COMPUTE" && activeStep.from_rank === item.rank) {
            stateClass = "is-computing";
            stateLabel = "Computing";
          } else if (activeStep.from_rank === item.rank && activeStep.to_rank !== item.rank) {
            stateClass = "is-sending";
            stateLabel = `Send -> R${activeStep.to_rank}`;
          } else if (activeStep.to_rank === item.rank && activeStep.from_rank !== item.rank) {
            stateClass = "is-receiving";
            stateLabel = `Recv <- R${activeStep.from_rank}`;
          } else if (activeStep.from_rank === item.rank && activeStep.to_rank === item.rank) {
            stateClass = "is-computing";
            stateLabel = activeStep.primitive;
          } else {
            stateLabel = "Standby";
          }
        }

        return `
          <article class="rank-card ${isMaster ? "is-master" : ""} ${stateClass}" data-rank="${item.rank}">
            <div class="rank-head">
              <div class="rank-title-wrap">
                <span class="rank-role">${escapeHtml(item.role)} Node</span>
                <span class="rank-id">Rank ${item.rank}</span>
              </div>
              <span class="rank-state-pill">${escapeHtml(stateLabel)}</span>
            </div>
            <div class="rank-block">
              <span class="label-sm">LOCAL DATA</span>
              <span class="rank-mono">${escapeHtml(formatValue(item.local_data))}</span>
            </div>
            <div class="rank-block">
              <span class="label-sm">PARTIAL RESULT</span>
              <span class="rank-mono">${escapeHtml(formatValue(item.partial_result))}</span>
            </div>
          </article>
        `;
      })
      .join("");
  }

  function renderMetrics(result) {
    const meta = result.meta || {};
    const opObj = state.operations.find((op) => op.id === meta.operation);

    els.metricFinalResult.textContent = formatValue(result.final_result);
    els.metricOperationName.textContent = opObj ? opObj.name : meta.operation || "—";
    els.metricTotalMessages.textContent = `${meta.total_messages ?? 0} pesan`;
    els.metricCommSize.textContent = `${meta.comm_size ?? 0} ranks`;
    els.metricExecTime.textContent = `${meta.execution_time_ms ?? 0} ms`;
  }

  function renderTraceConsole(trace, activeIndex) {
    els.traceSummaryBadge.textContent = `${trace.length} Langkah`;

    if (!trace.length) {
      els.traceConsoleList.innerHTML = `<li class="trace-empty">Tidak ada langkah trace.</li>`;
      return;
    }

    els.traceConsoleList.innerHTML = trace
      .map((entry, idx) => {
        const activeClass = idx === activeIndex ? "is-active" : "";
        return `
          <li class="trace-item ${activeClass}">
            <div class="trace-item-left">
              <span class="trace-step-num">#${String(entry.step).padStart(2, "0")}</span>
              <span class="trace-primitive">${escapeHtml(entry.primitive)}</span>
              <span class="trace-log-text">${escapeHtml(entry.log)}</span>
            </div>
          </li>
        `;
      })
      .join("");
  }

  function updateSpotlight(trace, activeIndex) {
    if (!trace.length) {
      els.stepCounterTag.textContent = "SIAP DIEKSEKUSI";
      els.stepMessageText.textContent =
        "Tekan Jalankan MPI via API untuk mengirim permintaan ke backend PHP.";
      return;
    }

    if (activeIndex < 0) {
      els.stepCounterTag.textContent = `EKSEKUSI SELESAI · ${trace.length} LANGKAH TERCATAT`;
      els.stepMessageText.textContent =
        "Klik Play Trace atau Next Step untuk memutar ulang alur pengiriman pesan antar-rank.";
      return;
    }

    const current = trace[activeIndex];
    els.stepCounterTag.textContent = `STEP ${activeIndex + 1} / ${trace.length} · ${current.primitive}`;
    els.stepMessageText.textContent = current.log;
  }

  function applyStep(index) {
    if (!state.lastResult) return;
    const trace = state.lastResult.trace || [];
    state.activeStepIndex = index;

    const currentStep = index >= 0 && index < trace.length ? trace[index] : null;
    renderRanksFromResult(state.lastResult, currentStep);
    renderTraceConsole(trace, index);
    updateSpotlight(trace, index);
  }

  function stopPlayback() {
    if (state.playTimerId !== null) {
      clearInterval(state.playTimerId);
      state.playTimerId = null;
    }
    els.btnPlayTrace.textContent = "Play Trace";
  }

  function startPlayback() {
    if (!state.lastResult || !state.lastResult.trace.length) return;

    if (state.playTimerId !== null) {
      stopPlayback();
      return;
    }

    const trace = state.lastResult.trace;
    if (state.activeStepIndex >= trace.length - 1 || state.activeStepIndex < 0) {
      applyStep(0);
    }

    els.btnPlayTrace.textContent = "Pause";
    state.playTimerId = setInterval(() => {
      if (state.activeStepIndex >= trace.length - 1) {
        stopPlayback();
        return;
      }
      applyStep(state.activeStepIndex + 1);
    }, 850);
  }

  function updateOperationDetails() {
    const selectedId = els.operationSelect.value;
    const selected = state.operations.find((item) => item.id === selectedId);
    if (selected) {
      els.operationDescription.textContent = selected.description;
      els.broadcastGroup.classList.toggle("is-hidden", !selected.requires_broadcast);
    } else {
      els.broadcastGroup.classList.toggle("is-hidden", selectedId !== "bcast");
    }
  }

  function parseNumericArray(rawText) {
    const parts = rawText
      .split(/[\s,;]+/)
      .map((s) => s.trim())
      .filter((s) => s.length > 0);

    if (!parts.length) {
      throw new Error("Dataset input tidak boleh kosong. Masukkan minimal 2 angka.");
    }

    const numbers = parts.map((token) => {
      const num = Number(token);
      if (!Number.isFinite(num)) {
        throw new Error(`Nilai "${token}" bukan angka yang valid.`);
      }
      return num;
    });

    if (numbers.length < 2 || numbers.length > 100) {
      throw new Error("Jumlah angka harus antara 2 hingga 100 elemen.");
    }

    return numbers;
  }

  async function initializeConnection() {
    window.MpiApiClient.setBaseUrl(els.apiBaseInput.value);
    setStatus("checking", "Menghubungkan ke API PHP...");

    try {
      const health = await window.MpiApiClient.checkHealth();
      setStatus("online", `Connected · PHP ${health.php_version}`);

      const opsResponse = await window.MpiApiClient.getOperations();
      state.operations = opsResponse.operations || [];

      if (state.operations.length) {
        els.operationSelect.innerHTML = state.operations
          .map((op) => `<option value="${escapeHtml(op.id)}">${escapeHtml(op.name)}</option>`)
          .join("");
        updateOperationDetails();
      }
      hideError();
    } catch (err) {
      setStatus("offline", "API PHP Tidak Terjangkau");
      showError(
        `Gagal terhubung ke Backend PHP (${window.MpiApiClient.getBaseUrl()}): ${err.message}. Pastikan server PHP berjalan.`
      );
    }
  }

  async function handleFormSubmit(event) {
    event.preventDefault();
    hideError();
    stopPlayback();

    let parsedData;
    try {
      parsedData = parseNumericArray(els.dataInput.value);
    } catch (err) {
      showError(err.message);
      return;
    }

    const operation = els.operationSelect.value;
    const commSize = Number.parseInt(els.commSizeInput.value, 10);
    const payload = {
      operation,
      comm_size: commSize,
      data: parsedData,
    };

    if (operation === "bcast") {
      const bVal = Number(els.broadcastInput.value);
      if (!Number.isFinite(bVal)) {
        showError("Nilai Broadcast harus berupa angka yang valid.");
        return;
      }
      payload.broadcast_value = bVal;
    }

    els.btnRunMpi.disabled = true;
    els.btnRunMpi.textContent = "Memproses di PHP...";

    try {
      const result = await window.MpiApiClient.runSimulation(payload);
      state.lastResult = result;
      state.activeStepIndex = -1;

      renderRanksFromResult(result, null);
      renderMetrics(result);
      renderTraceConsole(result.trace || [], -1);
      updateSpotlight(result.trace || [], -1);

      const hasTrace = Array.isArray(result.trace) && result.trace.length > 0;
      els.btnPlayTrace.disabled = !hasTrace;
      els.btnNextStep.disabled = !hasTrace;
      els.btnResetTrace.disabled = !hasTrace;
    } catch (err) {
      showError(err.message);
    } finally {
      els.btnRunMpi.disabled = false;
      els.btnRunMpi.textContent = "Jalankan MPI via API";
    }
  }

  function generateRandomDataset() {
    const count = 8;
    const values = [];
    for (let i = 0; i < count; i++) {
      values.push(Math.floor(Math.random() * 90) + 10);
    }
    els.dataInput.value = values.join(", ");
  }

  function escapeHtml(text) {
    return String(text)
      .replaceAll("&", "&amp;")
      .replaceAll("<", "&lt;")
      .replaceAll(">", "&gt;")
      .replaceAll('"', "&quot;")
      .replaceAll("'", "&#39;");
  }

  // Event Listeners
  els.commSizeInput.addEventListener("input", () => {
    const size = Number.parseInt(els.commSizeInput.value, 10);
    els.commSizeBadge.textContent = `${size} Ranks`;
    if (!state.lastResult) {
      renderIdleTopology(size);
    }
  });

  els.operationSelect.addEventListener("change", updateOperationDetails);
  els.btnRandomData.addEventListener("click", generateRandomDataset);
  els.btnReconnect.addEventListener("click", initializeConnection);
  els.mpiForm.addEventListener("submit", handleFormSubmit);

  els.btnPlayTrace.addEventListener("click", startPlayback);
  els.btnNextStep.addEventListener("click", () => {
    if (!state.lastResult) return;
    stopPlayback();
    const trace = state.lastResult.trace || [];
    const nextIdx = state.activeStepIndex + 1 >= trace.length ? 0 : state.activeStepIndex + 1;
    applyStep(nextIdx);
  });
  els.btnResetTrace.addEventListener("click", () => {
    stopPlayback();
    applyStep(-1);
  });

  // Boot
  renderIdleTopology(Number.parseInt(els.commSizeInput.value, 10));
  initializeConnection();
})();
