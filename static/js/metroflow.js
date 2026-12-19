/* OrangePulse AFC Shared Frontend Utilities & Command Palette */

window.MetroFlow = (function () {
  function getCsrfToken() {
    const meta = document.querySelector('meta[name="csrf-token"]');
    if (meta && meta.content) return meta.content;
    const match = document.cookie.match(/(?:^|;\s*)csrftoken=([^;]+)/);
    return match ? decodeURIComponent(match[1]) : '';
  }

  function showToast(message, variant = 'info') {
    const container = document.getElementById('mf-toast-container');
    if (!container) return;

    const iconMap = {
      success: 'bi-check-circle-fill text-success',
      danger: 'bi-exclamation-octagon-fill text-danger',
      error: 'bi-exclamation-octagon-fill text-danger',
      warning: 'bi-exclamation-triangle-fill text-warning',
      info: 'bi-info-circle-fill text-mf',
    };
    const icon = iconMap[variant] || iconMap.info;

    const el = document.createElement('div');
    el.className = 'toast align-items-center border-0 shadow-lg mb-2';
    el.setAttribute('role', 'alert');
    el.innerHTML = `
      <div class="d-flex bg-white rounded-3 border">
        <div class="toast-body d-flex align-items-center gap-2">
          <i class="bi ${icon} fs-5"></i>
          <span class="fw-medium">${escapeHtml(message)}</span>
        </div>
        <button type="button" class="btn-close me-2 m-auto" data-bs-dismiss="toast"></button>
      </div>
    `;
    container.appendChild(el);
    const toast = new bootstrap.Toast(el, { delay: 4500 });
    toast.show();
    el.addEventListener('hidden.bs.toast', () => el.remove());
  }

  function escapeHtml(str) {
    const div = document.createElement('div');
    div.textContent = str == null ? '' : String(str);
    return div.innerHTML;
  }

  async function apiFetch(url, options = {}) {
    const headers = Object.assign(
      {
        'Content-Type': 'application/json',
        'X-CSRFToken': getCsrfToken(),
      },
      options.headers || {}
    );
    const response = await fetch(url, Object.assign({}, options, { headers }));
    let data = {};
    try {
      data = await response.json();
    } catch (_) {
      data = {};
    }
    return { ok: response.ok, status: response.status, data };
  }

  return {
    getCsrfToken,
    showToast,
    escapeHtml,
    apiFetch,
  };
})();

document.addEventListener('DOMContentLoaded', function () {
  // Laptop Collapsible Sidebar
  const sidebar = document.getElementById('opSidebar');
  const toggleBtn = document.getElementById('opSidebarToggle');
  if (sidebar && toggleBtn) {
    if (localStorage.getItem('op_sidebar_collapsed') === '1') {
      sidebar.classList.add('collapsed');
    }
    toggleBtn.addEventListener('click', function () {
      sidebar.classList.toggle('collapsed');
      localStorage.setItem('op_sidebar_collapsed', sidebar.classList.contains('collapsed') ? '1' : '0');
    });
  }

  // Ctrl+K Quick Command Palette
  const cmdModalEl = document.getElementById('opCommandModal');
  const cmdInput = document.getElementById('opCommandInput');
  const cmdTriggers = document.querySelectorAll('[data-open-cmd]');
  if (cmdModalEl && window.bootstrap) {
    const cmdModal = new bootstrap.Modal(cmdModalEl);
    const openPalette = () => {
      cmdModal.show();
      setTimeout(() => cmdInput && cmdInput.focus(), 180);
    };
    cmdTriggers.forEach(btn => btn.addEventListener('click', openPalette));
    document.addEventListener('keydown', function (e) {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault();
        openPalette();
      }
    });
    if (cmdInput) {
      cmdInput.addEventListener('input', function () {
        const q = cmdInput.value.trim().toLowerCase();
        document.querySelectorAll('#opCommandList a').forEach(item => {
          const hay = (item.textContent + ' ' + (item.dataset.cmd || '')).toLowerCase();
          item.classList.toggle('d-none', q && !hay.includes(q));
        });
      });
    }
  }
});
