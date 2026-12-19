/* OrangePulse AFC — Searchable Line-Aware Station Picker (Aqua Blue & Orange Line) */

window.OrangeStationPicker = (function () {
  const esc = (s) => (window.MetroFlow ? window.MetroFlow.escapeHtml(s) : String(s ?? ''));

  function attach(selectEl, stationsData, options = {}) {
    if (!selectEl || !stationsData || !stationsData.length) return;
    if (selectEl.dataset.pickerAttached === '1') return;
    selectEl.dataset.pickerAttached = '1';

    const pairedOriginSelect = options.pairedOriginSelect || null;
    const placeholder = options.placeholder || 'Select Station...';

    // Keep native <select> in DOM for form submission & tests, hide visually
    selectEl.classList.add('op-native-select-hidden');

    const wrap = document.createElement('div');
    wrap.className = 'op-picker-wrap';
    selectEl.parentNode.insertBefore(wrap, selectEl);
    wrap.appendChild(selectEl);

    const trigger = document.createElement('button');
    trigger.type = 'button';
    trigger.className = 'op-picker-trigger form-select form-select-sm text-start d-flex align-items-center justify-content-between gap-2';
    wrap.appendChild(trigger);

    const panel = document.createElement('div');
    panel.className = 'op-picker-panel shadow-lg d-none';
    panel.innerHTML = `
      <div class="p-2 border-bottom bg-light">
        <div class="input-group input-group-sm mb-2">
          <span class="input-group-text bg-white"><i class="bi bi-search text-muted"></i></span>
          <input type="search" class="form-control op-picker-search" placeholder="Search Nagpur station, code, area...">
        </div>
        <div class="d-flex gap-1 op-picker-tabs">
          <button type="button" class="btn btn-xs btn-dark active" data-line="ALL">All (${stationsData.length})</button>
          <button type="button" class="btn btn-xs btn-outline-info fw-semibold" data-line="AQUA">
            <span class="d-inline-block rounded-circle me-1" style="width:7px;height:7px;background:#06B6D4;"></span>Aqua
          </button>
          <button type="button" class="btn btn-xs btn-outline-warning fw-semibold text-dark" data-line="ORANGE">
            <span class="d-inline-block rounded-circle me-1" style="width:7px;height:7px;background:#F97316;"></span>Orange
          </button>
        </div>
      </div>
      <div class="op-picker-list"></div>
    `;
    wrap.appendChild(panel);

    const searchInput = panel.querySelector('.op-picker-search');
    const listEl = panel.querySelector('.op-picker-list');
    let activeLine = 'ALL';

    const byId = {};
    stationsData.forEach((s) => { byId[String(s.id)] = s; });

    function lineBadgesHtml(st) {
      if (!st.lines || !st.lines.length) return '';
      return st.lines.map((ln) => {
        const isOr = ln.code === 'ORANGE';
        const cls = isOr ? 'bg-mf-soft text-mf-dark' : 'bg-aqua-soft text-aqua-dark';
        return `<span class="badge ${cls} op-mono" style="font-size:0.62rem;">${esc(ln.code)}</span>`;
      }).join(' ');
    }

    function updateTrigger() {
      const val = String(selectEl.value || '');
      const st = byId[val];
      if (!st) {
        trigger.innerHTML = `<span class="text-muted text-truncate">${esc(placeholder)}</span>`;
        return;
      }
      trigger.innerHTML = `
        <span class="d-flex align-items-center gap-1 text-truncate">
          <span class="badge bg-navy text-white op-mono" style="font-size:0.66rem;">${esc(st.code)}</span>
          <strong class="text-dark text-truncate">${esc(st.name)}</strong>
        </span>
        <span class="d-flex align-items-center gap-1 flex-shrink-0">${lineBadgesHtml(st)}</span>
      `;
    }

    function renderList() {
      const q = (searchInput.value || '').trim().toLowerCase();
      const originSt = pairedOriginSelect ? byId[String(pairedOriginSelect.value || '')] : null;
      const originLines = originSt ? (originSt.lines || []).map((l) => l.code) : [];

      const filtered = stationsData.filter((st) => {
        const lineCodes = (st.lines || []).map((l) => l.code);
        const matchLine = activeLine === 'ALL' || lineCodes.includes(activeLine);
        const hay = `${st.name} ${st.code} ${st.colony || ''} ${lineCodes.join(' ')}`.toLowerCase();
        const matchQ = !q || hay.includes(q);
        return matchLine && matchQ;
      });

      if (!filtered.length) {
        listEl.innerHTML = '<div class="p-3 text-center text-muted small">No matching Nagpur station.</div>';
        return;
      }

      listEl.innerHTML = filtered.map((st) => {
        const lineCodes = (st.lines || []).map((l) => l.code);
        const primaryCol = st.is_interchange ? '#FACC15' : (st.lines && st.lines[0] ? st.lines[0].color : '#F97316');
        const isSelected = String(selectEl.value) === String(st.id);

        let transferHint = '';
        if (originSt && String(originSt.id) !== String(st.id)) {
          const sharesLine = lineCodes.some((c) => originLines.includes(c));
          if (sharesLine) {
            transferHint = '<span class="badge bg-success-subtle text-success" style="font-size:0.6rem;">Direct</span>';
          } else if (originLines.length && lineCodes.length) {
            transferHint = '<span class="badge bg-warning-subtle text-dark" style="font-size:0.6rem;">Via Sitabuldi</span>';
          }
        }

        return `
          <button type="button" class="op-picker-item ${isSelected ? 'active' : ''}" data-id="${st.id}">
            <div class="d-flex align-items-center justify-content-between gap-2 w-100">
              <div class="d-flex align-items-center gap-2 text-start text-truncate">
                <span class="rounded-circle flex-shrink-0" style="width:9px;height:9px;background:${esc(primaryCol)};"></span>
                <div class="text-truncate">
                  <div class="fw-semibold text-dark small text-truncate">${esc(st.name)} <span class="text-muted op-mono">(${esc(st.code)})</span></div>
                  ${st.colony ? `<div class="text-muted text-truncate" style="font-size:0.68rem;">${esc(st.colony)}</div>` : ''}
                </div>
              </div>
              <div class="d-flex align-items-center gap-1 flex-shrink-0">
                ${transferHint}
                ${lineBadgesHtml(st)}
              </div>
            </div>
          </button>
        `;
      }).join('');

      listEl.querySelectorAll('.op-picker-item').forEach((item) => {
        item.addEventListener('click', function () {
          selectEl.value = item.dataset.id;
          selectEl.dispatchEvent(new Event('change', { bubbles: true }));
          updateTrigger();
          panel.classList.add('d-none');
        });
      });
    }

    trigger.addEventListener('click', function (e) {
      e.stopPropagation();
      const wasOpen = !panel.classList.contains('d-none');
      document.querySelectorAll('.op-picker-panel').forEach((p) => p.classList.add('d-none'));
      if (!wasOpen) {
        panel.classList.remove('d-none');
        renderList();
        setTimeout(() => searchInput && searchInput.focus(), 50);
      }
    });

    panel.addEventListener('click', (e) => e.stopPropagation());
    searchInput.addEventListener('input', renderList);

    panel.querySelectorAll('.op-picker-tabs button').forEach((tab) => {
      tab.addEventListener('click', function () {
        panel.querySelectorAll('.op-picker-tabs button').forEach((b) => b.classList.remove('active', 'btn-dark'));
        tab.classList.add('active');
        activeLine = tab.dataset.line;
        renderList();
      });
    });

    selectEl.addEventListener('change', updateTrigger);
    if (pairedOriginSelect) {
      pairedOriginSelect.addEventListener('change', function () {
        if (!panel.classList.contains('d-none')) renderList();
      });
    }

    document.addEventListener('click', () => panel.classList.add('d-none'));
    updateTrigger();
  }

  return { attach };
})();

