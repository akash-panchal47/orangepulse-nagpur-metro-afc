/* Shared AFC Gate Scanner & Simulator Controller for Entry and Exit Gates */

window.AFCGateController = (function () {
  function init(config) {
    const mode = config.mode; // 'ENTRY' or 'EXIT'
    const endpoint = config.validateUrl;
    const resolveUrl = config.resolveUrl || null;
    const stationId = config.stationId;

    const gateSelect = document.getElementById('afcGateSelect');
    const usbInput = document.getElementById('afcUsbQrInput');
    const usbBtn = document.getElementById('afcUsbSubmitBtn');
    const manualInput = document.getElementById('afcManualTicketInput');
    const manualBtn = document.getElementById('afcManualSubmitBtn');
    const qrFileInput = document.getElementById('afcQrFileInput');
    const startCamBtn = document.getElementById('afcStartCamBtn');
    const stopCamBtn = document.getElementById('afcStopCamBtn');
    const camStatusEl = document.getElementById('afcCamStatus');
    const camReaderId = 'afcQrReader';

    const gateHousing = document.getElementById('afcGateHousing');
    const gateStatusLabel = document.getElementById('afcGateStatusLabel');
    const gateCounterLabel = document.getElementById('afcGateCounterLabel');
    const resultPanel = document.getElementById('afcResultPanel');
    const passageBtn = document.getElementById('afcTriggerPassageBtn');
    const txBody = document.getElementById('afcRecentTxBody');

    let html5Qr = null;
    let isCameraRunning = false;
    let autoCloseTimer = null;
    let lastScanAt = 0;

    function playGateTone(granted) {
      const toggle = document.getElementById('afcSoundToggle');
      if (toggle && !toggle.checked) return;
      try {
        const Ctx = window.AudioContext || window.webkitAudioContext;
        if (!Ctx) return;
        const ctx = new Ctx();
        const now = ctx.currentTime;
        const freqs = granted ? [880, 1320] : [220, 175];
        freqs.forEach((hz, idx) => {
          const osc = ctx.createOscillator();
          const gain = ctx.createGain();
          osc.type = granted ? 'sine' : 'sawtooth';
          osc.frequency.setValueAtTime(hz, now + idx * 0.11);
          gain.gain.setValueAtTime(0.08, now + idx * 0.11);
          gain.gain.exponentialRampToValueAtTime(0.001, now + idx * 0.11 + 0.12);
          osc.connect(gain);
          gain.connect(ctx.destination);
          osc.start(now + idx * 0.11);
          osc.stop(now + idx * 0.11 + 0.13);
        });
      } catch (_) {}
    }

    function updateGateVisual(gateData, visualOverride = null) {
      if (!gateHousing || !gateData) return;
      const visualState = visualOverride || gateData.status;
      gateHousing.classList.remove('state-CLOSED', 'state-OPEN', 'state-DENIED', 'state-LOCKED', 'state-OUT_OF_SERVICE');
      gateHousing.classList.add('state-' + visualState);
      if (gateStatusLabel) {
        gateStatusLabel.textContent = visualState.replace(/_/g, ' ');
      }
      if (gateCounterLabel) {
        const count = mode === 'ENTRY' ? gateData.entry_counter : gateData.exit_counter;
        gateCounterLabel.textContent = count;
      }
      if (passageBtn) {
        passageBtn.disabled = gateData.status !== 'OPEN';
      }
    }

    async function sendPassageSensor() {
      const gateId = gateSelect ? gateSelect.value : null;
      if (!gateId) return;
      const res = await MetroFlow.apiFetch(`/api/afc/gates/${gateId}/commands/`, {
        method: 'POST',
        body: JSON.stringify({
          command_type: 'PASSAGE_SENSOR',
          notes: 'Simulated IR passage sensor cleared gate'
        })
      });
      if (res.ok && res.data.gate) {
        updateGateVisual(res.data.gate);
        MetroFlow.showToast(`Passage sensor triggered: ${res.data.gate.gate_code} returned to CLOSED.`, 'info');
      }
    }

    function renderValidationResult(ok, data) {
      if (!resultPanel) return;
      let html = '';
      if (ok && data.granted) {
        html = `
          <div class="alert alert-success border-0 rounded-4 shadow-sm mb-0">
            <div class="d-flex align-items-center gap-2 mb-2">
              <i class="bi bi-check-circle-fill fs-3"></i>
              <div>
                <div class="fw-bold fs-5">${MetroFlow.escapeHtml(data.code)}</div>
                <div class="small">${MetroFlow.escapeHtml(data.message)}</div>
              </div>
            </div>
            ${data.ticket ? `
            <div class="bg-white text-dark rounded-3 p-3 small mt-2 border">
              <div><strong>Ticket:</strong> ${MetroFlow.escapeHtml(data.ticket.ticket_reference)}</div>
              <div><strong>Passenger:</strong> ${MetroFlow.escapeHtml(data.ticket.passenger)}</div>
              <div><strong>Route:</strong> ${MetroFlow.escapeHtml(data.ticket.source)} &rarr; ${MetroFlow.escapeHtml(data.ticket.destination)}</div>
              <div><strong>Status:</strong> <span class="badge-status status-${MetroFlow.escapeHtml(data.ticket.status)}">${MetroFlow.escapeHtml(data.ticket.status)}</span></div>
              ${data.journey && data.journey.duration ? `<div class="mt-1"><strong>Duration:</strong> ${MetroFlow.escapeHtml(data.journey.duration)}</div>` : ''}
            </div>` : ''}
          </div>
        `;
      } else if (data.requires_resolution) {
        html = `
          <div class="alert alert-warning border-0 rounded-4 shadow-sm mb-0">
            <div class="d-flex align-items-center gap-2 mb-2">
              <i class="bi bi-exclamation-triangle-fill fs-3 text-warning"></i>
              <div>
                <div class="fw-bold fs-5">DESTINATION MISMATCH HOLD</div>
                <div class="small">${MetroFlow.escapeHtml(data.message)}</div>
              </div>
            </div>
            <div class="bg-white text-dark rounded-3 p-3 small mt-2 border">
              <div><strong>Ticket:</strong> ${MetroFlow.escapeHtml(data.ticket.ticket_reference)}</div>
              <div><strong>Booked Destination:</strong> ${MetroFlow.escapeHtml(data.ticket.destination)}</div>
              <div><strong>Excess Fare Due (DEMO):</strong> <span class="fw-bold text-danger">₹${MetroFlow.escapeHtml(data.journey.excess_fare_due)}</span></div>
              <div class="mt-3 d-grid">
                <button type="button" class="btn btn-mf btn-sm" id="afcResolveMismatchBtn">
                  <i class="bi bi-shield-check me-1"></i>Collect Demo Excess Fare &amp; Open Exit Gate
                </button>
              </div>
            </div>
          </div>
        `;
      } else {
        html = `
          <div class="alert alert-danger border-0 rounded-4 shadow-sm mb-0">
            <div class="d-flex align-items-center gap-2">
              <i class="bi bi-x-octagon-fill fs-3"></i>
              <div>
                <div class="fw-bold fs-5">${MetroFlow.escapeHtml(data.code || 'DENIED')}</div>
                <div class="small">${MetroFlow.escapeHtml(data.message || data.error || 'Ticket validation denied.')}</div>
              </div>
            </div>
          </div>
        `;
      }
      resultPanel.innerHTML = html;

      const resolveBtn = document.getElementById('afcResolveMismatchBtn');
      if (resolveBtn && resolveUrl && data.ticket) {
        resolveBtn.addEventListener('click', async function () {
          resolveBtn.disabled = true;
          const res = await MetroFlow.apiFetch(resolveUrl, {
            method: 'POST',
            body: JSON.stringify({
              gate_id: parseInt(gateSelect.value, 10),
              station_id: stationId,
              ticket_reference: data.ticket.ticket_reference,
              collect_excess_fare: true,
              notes: 'Resolved at Exit Gate UI'
            })
          });
          if (res.ok) {
            MetroFlow.showToast(res.data.message, 'success');
            if (res.data.gate) updateGateVisual(res.data.gate);
            resultPanel.innerHTML = `
              <div class="alert alert-success border-0 rounded-4 shadow-sm mb-0">
                <i class="bi bi-check-circle-fill me-2"></i><strong>Resolved:</strong> ${MetroFlow.escapeHtml(res.data.message)}
                (Excess paid: ₹${MetroFlow.escapeHtml(res.data.excess_fare_paid)})
              </div>
            `;
            clearTimeout(autoCloseTimer);
            autoCloseTimer = setTimeout(sendPassageSensor, 4000);
            refreshRecentTransactions();
          } else {
            MetroFlow.showToast(res.data.error || 'Failed to resolve exception.', 'danger');
            resolveBtn.disabled = false;
          }
        });
      }
    }

    async function refreshRecentTransactions() {
      if (!txBody) return;
      const res = await MetroFlow.apiFetch(`/api/reports/transactions/?station_id=${stationId}&transaction_type=${mode}`);
      if (!res.ok || !res.data.results) return;
      txBody.innerHTML = '';
      const rows = res.data.results.slice(0, 10);
      if (rows.length === 0) {
        txBody.innerHTML = '<tr><td colspan="5" class="text-center text-muted py-3">No gate scans recorded yet.</td></tr>';
        return;
      }
      rows.forEach(tx => {
        const tr = document.createElement('tr');
        tr.innerHTML = `
          <td class="fw-semibold tabular-nums">${MetroFlow.escapeHtml(tx.transaction_ref)}</td>
          <td>${MetroFlow.escapeHtml(tx.gate_code)}</td>
          <td class="tabular-nums">${MetroFlow.escapeHtml(tx.ticket_reference || '—')}</td>
          <td><span class="badge-status status-${MetroFlow.escapeHtml(tx.result)}">${MetroFlow.escapeHtml(tx.result)}</span></td>
          <td class="small text-muted">${MetroFlow.escapeHtml(tx.failure_reason || 'Verified')}</td>
        `;
        txBody.appendChild(tr);
      });
    }

    async function submitScan({ qrPayload = '', ticketReference = '' }) {
      const gateId = gateSelect ? gateSelect.value : null;
      if (!gateId) {
        MetroFlow.showToast('Please select an active AFC gate.', 'warning');
        return;
      }
      const res = await MetroFlow.apiFetch(endpoint, {
        method: 'POST',
        body: JSON.stringify({
          gate_id: parseInt(gateId, 10),
          station_id: stationId,
          qr_payload: qrPayload,
          ticket_reference: ticketReference
        })
      });

      renderValidationResult(res.ok, res.data);

      if (res.data && res.data.gate) {
        if (res.ok && res.data.granted) {
          playGateTone(true);
          updateGateVisual(res.data.gate, 'OPEN');
          MetroFlow.showToast(res.data.message, 'success');
          clearTimeout(autoCloseTimer);
          autoCloseTimer = setTimeout(sendPassageSensor, 4500);
        } else {
          playGateTone(false);
          updateGateVisual(res.data.gate, 'DENIED');
          MetroFlow.showToast(res.data.message || res.data.error || 'Validation failed.', 'danger');
          setTimeout(() => updateGateVisual(res.data.gate), 2200);
        }
      }
      refreshRecentTransactions();
    }

    // 1-Click Quick-Tap Station Queue buttons (demo convenience)
    document.querySelectorAll('.quick-tap-ticket').forEach(btn => {
      btn.addEventListener('click', function () {
        const ref = btn.dataset.ref;
        if (ref) submitScan({ ticketReference: ref });
      });
    });

    // USB Keyboard-wedge QR input
    if (usbInput) {
      usbInput.addEventListener('keydown', function (e) {
        if (e.key === 'Enter') {
          e.preventDefault();
          const val = usbInput.value.trim();
          if (val) {
            usbInput.value = '';
            submitScan({ qrPayload: val });
          }
        }
      });
    }
    if (usbBtn && usbInput) {
      usbBtn.addEventListener('click', function () {
        const val = usbInput.value.trim();
        if (val) {
          usbInput.value = '';
          submitScan({ qrPayload: val });
        }
      });
    }

    // Manual Ticket Reference lookup
    if (manualBtn && manualInput) {
      manualBtn.addEventListener('click', function () {
        const val = manualInput.value.trim();
        if (val) submitScan({ ticketReference: val });
      });
      manualInput.addEventListener('keydown', function (e) {
        if (e.key === 'Enter') {
          e.preventDefault();
          const val = manualInput.value.trim();
          if (val) submitScan({ ticketReference: val });
        }
      });
    }

    // Passage Sensor Simulation button
    if (passageBtn) {
      passageBtn.addEventListener('click', sendPassageSensor);
    }

    // Sync gate card when dropdown changes
    if (gateSelect) {
      gateSelect.addEventListener('change', async function () {
        const res = await MetroFlow.apiFetch(`/api/afc/gates/${gateSelect.value}/status/`);
        if (res.ok && res.data.gate) updateGateVisual(res.data.gate);
      });
    }

    // QR Image File Scanning via html5-qrcode
    if (qrFileInput && typeof Html5Qrcode !== 'undefined') {
      qrFileInput.addEventListener('change', async function (e) {
        if (!e.target.files || e.target.files.length === 0) return;
        const file = e.target.files[0];
        const fileScanner = new Html5Qrcode(camReaderId);
        try {
          const decodedText = await fileScanner.scanFile(file, true);
          MetroFlow.showToast('QR code decoded from image.', 'info');
          await submitScan({ qrPayload: decodedText });
        } catch (err) {
          MetroFlow.showToast('Could not read a valid QR code from that image.', 'danger');
        } finally {
          qrFileInput.value = '';
        }
      });
    }

    // Live Webcam QR Scanning via html5-qrcode
    if (startCamBtn && typeof Html5Qrcode !== 'undefined') {
      startCamBtn.addEventListener('click', async function () {
        if (isCameraRunning) return;
        try {
          html5Qr = new Html5Qrcode(camReaderId);
          camStatusEl.textContent = 'Requesting camera permission...';
          camStatusEl.className = 'badge bg-warning text-dark';
          await html5Qr.start(
            { facingMode: 'environment' },
            { fps: 10, qrbox: { width: 220, height: 220 } },
            (decodedText) => {
              const now = Date.now();
              if (now - lastScanAt < 2500) return;
              lastScanAt = now;
              submitScan({ qrPayload: decodedText });
            },
            () => {}
          );
          isCameraRunning = true;
          camStatusEl.textContent = 'Camera Active';
          camStatusEl.className = 'badge bg-success';
          startCamBtn.classList.add('d-none');
          stopCamBtn.classList.remove('d-none');
        } catch (err) {
          camStatusEl.textContent = 'Camera unavailable / permission denied';
          camStatusEl.className = 'badge bg-danger';
          MetroFlow.showToast('Camera access failed: ' + (err.message || err), 'danger');
        }
      });
    }

    if (stopCamBtn) {
      stopCamBtn.addEventListener('click', async function () {
        if (html5Qr && isCameraRunning) {
          await html5Qr.stop();
          await html5Qr.clear();
          isCameraRunning = false;
          camStatusEl.textContent = 'Camera Standby';
          camStatusEl.className = 'badge bg-secondary';
          stopCamBtn.classList.add('d-none');
          startCamBtn.classList.remove('d-none');
        }
      });
    }
  }

  return { init };
})();
