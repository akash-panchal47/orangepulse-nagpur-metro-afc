/* OrangePulse AFC — Nagpur Metro Live PIS Screen & 3-Coach Animated Train Engine */

window.NagpurLiveScreen = (function () {
  const esc = (s) => (window.MetroFlow ? window.MetroFlow.escapeHtml(s) : String(s ?? ''));

  // Sleek 3-Coach Nagpur Metro Train SVG (inline GPU-animated graphic)
  function buildMetroTrainSVG(lineColor, reverse = false) {
    const flip = reverse ? 'transform: scaleX(-1);' : '';
    const col = esc(lineColor || '#F97316');
    return `
      <svg width="86" height="22" viewBox="0 0 86 22" style="${flip}" aria-hidden="true">
        <!-- Coach 1 (Rear) -->
        <rect x="2" y="4" width="24" height="14" rx="3" fill="#E2E8F0" stroke="#0F172A" stroke-width="1"/>
        <rect x="2" y="4" width="24" height="3.5" rx="1.5" fill="${col}"/>
        <rect x="5" y="9.5" width="4.5" height="4.5" rx="1" fill="#0B1220"/>
        <rect x="11.5" y="9.5" width="4.5" height="4.5" rx="1" fill="#0B1220"/>
        <rect x="18" y="9.5" width="4.5" height="4.5" rx="1" fill="#0B1220"/>
        <!-- Coupler -->
        <rect x="26" y="10" width="3" height="3" fill="#64748B"/>
        <!-- Coach 2 (Middle) -->
        <rect x="29" y="4" width="25" height="14" rx="2" fill="#F8FAFC" stroke="#0F172A" stroke-width="1"/>
        <rect x="29" y="4" width="25" height="3.5" fill="${col}"/>
        <rect x="32" y="9.5" width="4.5" height="4.5" rx="1" fill="#0B1220"/>
        <rect x="39" y="9.5" width="4.5" height="4.5" rx="1" fill="#0B1220"/>
        <rect x="46" y="9.5" width="4.5" height="4.5" rx="1" fill="#0B1220"/>
        <!-- Coupler -->
        <rect x="54" y="10" width="3" height="3" fill="#64748B"/>
        <!-- Coach 3 (Aerodynamic Front Cab + Headlight) -->
        <path d="M57 4 H76 Q83 4 84 12 L84 16 Q84 18 81 18 H57 Z" fill="#FFFFFF" stroke="#0F172A" stroke-width="1"/>
        <path d="M57 4 H76 Q80 4 82 7.5 H57 Z" fill="${col}"/>
        <rect x="60" y="9.5" width="5" height="4.5" rx="1" fill="#0B1220"/>
        <rect x="67" y="9.5" width="5" height="4.5" rx="1" fill="#0B1220"/>
        <path d="M74 9 H79 Q82 9 82.5 13 H74 Z" fill="#0EA5E9"/>
        <!-- Glowing Headlight -->
        <circle cx="83.5" cy="15" r="2" fill="#FACC15"/>
      </svg>
    `;
  }

  // Schematic X-Corridor Coordinates (ViewBox 0 0 920 500)
  function computeRouteCoords(route) {
    const stations = route.stations || [];
    const sitIdx = stations.findIndex((s) => s.station_code === 'SIT');
    const isOrange = route.route_code === 'ORANGE';
    const isAqua = route.route_code === 'AQUA';

    return stations.map((st, idx) => {
      let x = 80 + (idx / Math.max(1, stations.length - 1)) * 760;
      let y = isOrange ? 160 : 340;

      if (isOrange && sitIdx >= 0) {
        x = 460;
        if (idx <= sitIdx) {
          const t = sitIdx === 0 ? 1 : idx / sitIdx;
          y = 34 + t * (250 - 34);
        } else {
          const rem = Math.max(1, stations.length - 1 - sitIdx);
          const t = (idx - sitIdx) / rem;
          y = 250 + t * (466 - 250);
        }
      } else if (isAqua && sitIdx >= 0) {
        y = 250;
        if (idx <= sitIdx) {
          const t = sitIdx === 0 ? 1 : idx / sitIdx;
          x = 870 - t * (870 - 460);
        } else {
          const rem = Math.max(1, stations.length - 1 - sitIdx);
          const t = (idx - sitIdx) / rem;
          x = 460 - t * (460 - 50);
        }
      }
      return Object.assign({}, st, { x, y });
    });
  }

  function renderTrainCards(containerEl, trains) {
    if (!containerEl) return;
    if (!trains || !trains.length) {
      containerEl.innerHTML = '<div class="text-secondary small p-3">No active trains running on configured corridors.</div>';
      return;
    }

    containerEl.innerHTML = trains.map((t) => {
      const statusBadge = t.status === 'AT_PLATFORM'
        ? '<span class="badge bg-success"><span class="mf-live-dot me-1" style="background:#fff;"></span>BOARDING</span>'
        : (t.status === 'APPROACHING'
          ? '<span class="badge bg-warning text-dark">APPROACHING</span>'
          : '<span class="badge bg-info text-dark">IN TRANSIT</span>');

      const upcomingHtml = (t.upcoming_stops || []).slice(0, 3).map((u) => `
        <span class="badge bg-dark border border-secondary border-opacity-50 text-light fw-normal" style="font-size:0.68rem;">
          ${esc(u.station_code)} <span class="text-mf">${esc(u.eta_minutes)}m</span>
        </span>
      `).join('');

      const pct = Math.max(12, Math.min(88, t.segment_progress_pct || 12));

      return `
        <div class="op-train-card mb-2" data-train-id="${esc(t.train_id)}">
          <div class="d-flex flex-wrap justify-content-between align-items-center gap-2 mb-1">
            <div class="d-flex align-items-center gap-2">
              <span class="badge fw-bold text-white op-mono" style="background:${esc(t.line_color)};">${esc(t.train_id)}</span>
              <span class="fw-bold text-white small">${esc(t.direction_label)}</span>
            </div>
            <div class="d-flex align-items-center gap-2">
              ${statusBadge}
              <span class="op-mono small text-aqua fw-bold" data-eta-sec="${t.eta_next_station_sec}">${t.eta_next_station_sec}s</span>
            </div>
          </div>

          <div class="d-flex justify-content-between align-items-center small text-light opacity-75">
            <span><i class="bi bi-geo-alt-fill text-mf me-1"></i>Now: <strong class="text-white">${esc(t.current_station.station_name)}</strong> (${esc(t.current_station.station_code)})</span>
            <span>Next: <strong class="text-aqua">${esc(t.next_station.station_name)}</strong></span>
          </div>

          <div class="op-elevated-rail">
            <div class="op-elevated-fill op-track-animated" style="width:${pct}%; background-color:${esc(t.line_color)};"></div>
            <div class="op-train-marker" style="left:${pct}%;">
              ${buildMetroTrainSVG(t.line_color, false)}
            </div>
          </div>

          <div class="d-flex flex-wrap justify-content-between align-items-center gap-1">
            <div class="d-flex flex-wrap gap-1">${upcomingHtml}</div>
            <span class="text-secondary" style="font-size:0.68rem;">Sitabuldi: <strong class="text-light">${esc(t.sitabuldi_platform || 'P1')}</strong> &bull; Doors: <strong class="text-light">${esc(t.door_side)}</strong></span>
          </div>
        </div>
      `;
    }).join('');
  }

  function renderCoachStrip(containerEl, train, routeObj) {
    if (!containerEl || !train || !routeObj) return;
    const stations = train.direction === 'DOWN' ? routeObj.stations : [...routeObj.stations].reverse();
    const curCode = train.current_station.station_code;
    const curIdx = stations.findIndex((s) => s.station_code === curCode);

    containerEl.innerHTML = stations.map((st, idx) => {
      const cls = idx < curIdx ? 'is-done' : (idx === curIdx ? 'is-current' : '');
      const interCls = st.is_interchange ? 'is-interchange' : '';
      return `
        <div class="op-coach-stop ${cls} ${interCls}" style="--stop-line-color:${esc(routeObj.line_color)};">
          <div class="op-coach-dot">
            ${idx === curIdx ? '<i class="bi bi-train-front-fill"></i>' : (st.is_interchange ? '<i class="bi bi-arrow-left-right"></i>' : '')}
          </div>
          <div class="op-mono fw-bold text-white" style="font-size:0.68rem;">${esc(st.station_code)}</div>
          <div class="text-light opacity-75 text-truncate px-1" style="font-size:0.67rem;" title="${esc(st.station_name)}">${esc(st.station_name)}</div>
        </div>
      `;
    }).join('');
  }

  function renderNagpurMapSVG(svgEl, data, options = {}) {
    if (!svgEl || !data || !data.routes) return;
    const onStationSelect = options.onStationSelect || null;
    const coordByRoute = {};
    let linesSvg = '';
    let nodesSvg = '';
    let trainsSvg = '';

    const drawnStations = new Set();

    data.routes.forEach((route) => {
      const coords = computeRouteCoords(route);
      coordByRoute[route.route_code] = coords;
      if (coords.length < 2) return;

      const pts = coords.map((c) => `${c.x.toFixed(1)},${c.y.toFixed(1)}`).join(' ');
      linesSvg += `
        <polyline points="${pts}" fill="none" stroke="${esc(route.line_color)}" stroke-opacity="0.22" stroke-width="14" stroke-linecap="round" stroke-linejoin="round"></polyline>
        <polyline points="${pts}" fill="none" stroke="${esc(route.line_color)}" stroke-width="5" stroke-linecap="round" stroke-linejoin="round"></polyline>
      `;

      const isOrange = route.route_code === 'ORANGE';
      coords.forEach((c, idx) => {
        if (drawnStations.has(c.station_code) && c.station_code !== 'SIT') return;
        drawnStations.add(c.station_code);

        const isSit = c.station_code === 'SIT';
        const isTerminal = idx === 0 || idx === coords.length - 1;
        let labelX = c.x;
        let labelY = c.y;
        let anchor = 'middle';

        if (isSit) {
          labelX = c.x + 16;
          labelY = c.y - 14;
          anchor = 'start';
        } else if (isOrange) {
          const rightSide = idx % 2 === 0;
          labelX = rightSide ? c.x + 14 : c.x - 14;
          labelY = c.y + 4;
          anchor = rightSide ? 'start' : 'end';
        } else {
          const above = idx % 2 === 0;
          labelX = c.x;
          labelY = above ? c.y - 14 : c.y + 20;
          anchor = 'middle';
        }

        const rSize = isSit ? 9 : (isTerminal ? 6.5 : 4.5);
        const strokeCol = isSit ? '#FACC15' : esc(route.line_color);
        const showName = isSit || isTerminal || ['AIR', 'NRS', 'SUB', 'JRS', 'ZML', 'KPK', 'LAD'].includes(c.station_code);

        nodesSvg += `
          <g class="op-map-node" data-station-id="${c.station_id}" data-station-code="${esc(c.station_code)}" data-station-name="${esc(c.station_name)}" data-colony="${esc(c.colony_name || '')}">
            <circle cx="${c.x.toFixed(1)}" cy="${c.y.toFixed(1)}" r="13" fill="transparent"></circle>
            <circle class="op-node-ring" cx="${c.x.toFixed(1)}" cy="${c.y.toFixed(1)}" r="${rSize}" fill="#0B1220" stroke="${strokeCol}" stroke-width="${isSit ? 3.5 : 2.5}"></circle>
            <text x="${labelX.toFixed(1)}" y="${labelY.toFixed(1)}" text-anchor="${anchor}" fill="${isSit ? '#FACC15' : (showName ? '#E2E8F0' : '#94A3B8')}" font-size="${isSit ? 11.5 : (showName ? 10 : 8.5)}" font-weight="${isSit || isTerminal ? 700 : 500}" font-family="Space Grotesk, sans-serif">
              ${esc(showName ? c.station_name : c.station_code)}
            </text>
          </g>
        `;
      });
    });

    (data.trains || []).forEach((t) => {
      const coords = coordByRoute[t.route_code] || [];
      const fromPt = coords.find((c) => c.station_code === t.current_station.station_code);
      const toPt = coords.find((c) => c.station_code === t.next_station.station_code);
      if (!fromPt || !toPt) return;

      const frac = Math.max(0, Math.min(1, (t.segment_progress_pct || 0) / 100));
      const tx = fromPt.x + (toPt.x - fromPt.x) * frac;
      const ty = fromPt.y + (toPt.y - fromPt.y) * frac;
      const offsetX = t.route_code === 'ORANGE' ? (t.direction === 'DOWN' ? -13 : 13) : 0;
      const offsetY = t.route_code === 'AQUA' ? (t.direction === 'DOWN' ? -13 : 13) : 0;
      const angle = Math.atan2(toPt.y - fromPt.y, toPt.x - fromPt.x) * (180 / Math.PI);

      trainsSvg += `
        <g class="op-map-train" style="transform: translate(${(tx + offsetX).toFixed(1)}px, ${(ty + offsetY).toFixed(1)}px);" data-train="${esc(t.train_id)}">
          <g transform="rotate(${angle.toFixed(1)})">
            <rect x="-22" y="-7" width="44" height="14" rx="5" fill="#FFFFFF" stroke="${esc(t.line_color)}" stroke-width="2"></rect>
            <rect x="-20" y="-5" width="40" height="3.5" rx="2" fill="${esc(t.line_color)}"></rect>
            <circle cx="19" cy="2" r="2" fill="#FACC15"></circle>
            <text x="-2" y="4.5" text-anchor="middle" fill="#0B1220" font-size="7" font-weight="700" font-family="JetBrains Mono, monospace">${esc(t.train_id.split('-')[1] || t.train_id)}</text>
          </g>
        </g>
      `;
    });

    svgEl.innerHTML = `
      <defs>
        <pattern id="opGrid" width="28" height="28" patternUnits="userSpaceOnUse">
          <path d="M 28 0 L 0 0 0 28" fill="none" stroke="rgba(255,255,255,0.04)" stroke-width="1"/>
        </pattern>
      </defs>
      <rect width="920" height="500" fill="url(#opGrid)"></rect>
      ${linesSvg}
      ${nodesSvg}
      ${trainsSvg}
    `;

    if (onStationSelect) {
      svgEl.querySelectorAll('.op-map-node').forEach((node) => {
        node.addEventListener('click', function () {
          onStationSelect({
            station_id: node.dataset.stationId,
            station_code: node.dataset.stationCode,
            station_name: node.dataset.stationName,
            colony_name: node.dataset.colony,
          });
        });
      });
    }
  }

  function mountDashboard(config) {
    const {
      initialData = null,
      trainsContainer = null,
      svgMap = null,
      coachStrip = null,
      coachTrainSelect = null,
      clockEl = null,
      ridersEl = null,
      trainsCountEl = null,
      onStationSelect = null,
      pollIntervalMs = 4000,
    } = config;

    let currentData = initialData;
    let selectedTrainId = null;

    function applyData(data) {
      currentData = data;
      if (clockEl && data.server_time_display) clockEl.textContent = data.server_time_display;
      if (ridersEl && data.network) ridersEl.textContent = data.network.in_transit_riders;
      if (trainsCountEl && data.network) trainsCountEl.textContent = data.network.active_trains;

      if (trainsContainer) renderTrainCards(trainsContainer, data.trains);
      if (svgMap) renderNagpurMapSVG(svgMap, data, { onStationSelect });

      if (coachStrip && data.trains && data.trains.length) {
        if (!selectedTrainId || !data.trains.some((t) => t.train_id === selectedTrainId)) {
          selectedTrainId = data.trains[0].train_id;
        }
        if (coachTrainSelect) {
          coachTrainSelect.innerHTML = data.trains.map((t) =>
            `<option value="${esc(t.train_id)}" ${t.train_id === selectedTrainId ? 'selected' : ''}>${esc(t.train_id)} • ${esc(t.route_code)} (${esc(t.direction_label)})</option>`
          ).join('');
        }
        const activeTrain = data.trains.find((t) => t.train_id === selectedTrainId) || data.trains[0];
        const activeRoute = data.routes.find((r) => r.route_code === activeTrain.route_code);
        renderCoachStrip(coachStrip, activeTrain, activeRoute);
      }
    }

    if (coachTrainSelect) {
      coachTrainSelect.addEventListener('change', function () {
        selectedTrainId = coachTrainSelect.value;
        if (currentData) applyData(currentData);
      });
    }

    if (currentData) applyData(currentData);

    async function refresh() {
      try {
        const res = await fetch('/api/routes/live-trains/');
        if (res.ok) {
          const json = await res.json();
          applyData(json);
        }
      } catch (_) {}
    }

    refresh();
    setInterval(refresh, pollIntervalMs);

    setInterval(() => {
      document.querySelectorAll('[data-eta-sec]').forEach((el) => {
        const cur = parseInt(el.dataset.etaSec || '0', 10);
        if (cur > 1) {
          el.dataset.etaSec = String(cur - 1);
          el.textContent = `${cur - 1}s`;
        }
      });
    }, 1000);

    return { refresh };
  }

  return {
    buildMetroTrainSVG,
    mountDashboard,
    renderTrainCards,
    renderNagpurMapSVG,
    renderCoachStrip,
  };
})();
