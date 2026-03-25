/* ============================================
   Stellar Advance Marketing Dashboard
   Frontend Logic & Live Updates
   ============================================ */

// --- Toast Notifications ---
function showToast(message, type = 'info') {
  const container = document.getElementById('toast-container');
  if (!container) return;
  const toast = document.createElement('div');
  toast.className = `toast ${type}`;
  toast.innerHTML = `<span>${message}</span>`;
  container.appendChild(toast);
  setTimeout(() => { toast.style.opacity = '0'; setTimeout(() => toast.remove(), 300); }, 4000);
}

// --- API Helper ---
async function api(endpoint, options = {}) {
  try {
    const resp = await fetch(`/api/${endpoint}`, {
      headers: { 'Content-Type': 'application/json' },
      ...options,
    });
    return await resp.json();
  } catch (e) {
    showToast(`API error: ${e.message}`, 'error');
    return null;
  }
}

// --- Format Helpers ---
function formatCurrency(n) {
  return new Intl.NumberFormat('en-US', { style: 'currency', currency: 'USD' }).format(n || 0);
}

function formatNumber(n) {
  return new Intl.NumberFormat('en-US').format(n || 0);
}

function timeAgo(dateStr) {
  if (!dateStr) return '—';
  const d = new Date(dateStr);
  const now = new Date();
  const diff = (now - d) / 1000;
  if (diff < 60) return 'Just now';
  if (diff < 3600) return `${Math.floor(diff / 60)}m ago`;
  if (diff < 86400) return `${Math.floor(diff / 3600)}h ago`;
  return `${Math.floor(diff / 86400)}d ago`;
}

function statusBadge(status) {
  const map = {
    active: 'success', winner: 'success', live: 'success',
    paused: 'warning', pending: 'warning', draft: 'muted',
    failed: 'danger',
    New: 'info', Contacted: 'purple', Qualified: 'warning', Funded: 'success',
  };
  return `<span class="badge badge-${map[status] || 'muted'}">${status}</span>`;
}

function platformIcon(platform) {
  const icons = {
    facebook: 'f', instagram: 'IG', google_ads: 'G', google: 'G',
    tiktok: 'Tk', linkedin: 'in', youtube: 'YT',
  };
  return icons[platform] || '?';
}

// ====================================================
// Dashboard Page
// ====================================================
async function loadDashboard() {
  const stats = await api('stats');
  if (!stats) return;

  setText('stat-spend', formatCurrency(stats.total_spend));
  setText('stat-leads', formatNumber(stats.total_leads));
  setText('stat-cpl', formatCurrency(stats.cost_per_lead));
  setText('stat-campaigns', stats.active_campaigns);
  setText('stat-budget-remaining', formatCurrency(stats.budget_remaining));

  if (stats.best_ad) {
    setText('stat-best-ad', `${stats.best_ad.headline} (${stats.best_ad.platform})`);
  }
  if (stats.best_platform) {
    setText('stat-best-platform', stats.best_platform.platform);
  }

  // Budget gauge
  const pct = Math.min(100, (stats.total_spend / stats.monthly_budget) * 100);
  const gauge = document.getElementById('budget-gauge-fill');
  if (gauge) {
    gauge.style.width = `${pct}%`;
    gauge.className = 'budget-gauge-fill' + (pct > 90 ? ' danger' : pct > 70 ? ' warning' : '');
  }
  setText('budget-pct', `${pct.toFixed(1)}% used`);

  // Load recent leads table
  loadRecentLeads();
  // Load active campaigns
  loadActiveCampaigns();
  // Load action log
  loadActionLog();
  // Load chart
  loadChart();
  // Load platform status
  loadPlatformStatus();
}

async function loadRecentLeads() {
  const leads = await api('leads');
  const tbody = document.getElementById('recent-leads-body');
  if (!tbody || !leads) return;

  if (leads.length === 0) {
    tbody.innerHTML = '<tr><td colspan="6" class="text-muted" style="text-align:center;padding:30px;">No leads yet. Leads will appear here when your ads start generating them.</td></tr>';
    return;
  }

  tbody.innerHTML = leads.slice(0, 8).map(l => `
    <tr>
      <td><strong>${l.name || '—'}</strong></td>
      <td>${l.phone || '—'}</td>
      <td>${l.business_name || '—'}</td>
      <td>${l.funding_amount || '—'}</td>
      <td>${statusBadge(l.status)}</td>
      <td>${timeAgo(l.created_at)}</td>
    </tr>
  `).join('');
}

async function loadActiveCampaigns() {
  const campaigns = await api('campaigns');
  const tbody = document.getElementById('active-campaigns-body');
  if (!tbody || !campaigns) return;

  const active = campaigns.filter(c => ['active', 'winner'].includes(c.status));

  if (active.length === 0) {
    tbody.innerHTML = '<tr><td colspan="7" class="text-muted" style="text-align:center;padding:30px;">No active campaigns. Launch your first campaign from the Ads page.</td></tr>';
    return;
  }

  tbody.innerHTML = active.slice(0, 10).map(c => `
    <tr>
      <td>
        <div class="flex items-center gap-1">
          <span class="platform-icon ${c.platform}" style="width:28px;height:28px;border-radius:6px;display:inline-flex;align-items:center;justify-content:center;font-size:12px;font-weight:700;">${platformIcon(c.platform)}</span>
          ${c.headline || c.name}
        </div>
      </td>
      <td>${c.platform}</td>
      <td>${statusBadge(c.status)}</td>
      <td>${formatCurrency(c.daily_budget)}/day</td>
      <td>${formatNumber(c.impressions)}</td>
      <td>${formatNumber(c.leads)}</td>
      <td>${formatCurrency(c.cpl)}</td>
    </tr>
  `).join('');
}

async function loadActionLog() {
  const logs = await api('logs?limit=20');
  const container = document.getElementById('action-log');
  if (!container || !logs) return;

  if (logs.length === 0) {
    container.innerHTML = '<div class="empty-state"><p>No actions recorded yet.</p></div>';
    return;
  }

  container.innerHTML = logs.map(l => `
    <div class="log-item">
      <span class="log-time">${timeAgo(l.created_at)}</span>
      <span class="log-agent">${l.agent}</span>
      <span class="log-details">${l.details}</span>
    </div>
  `).join('');
}

async function loadPlatformStatus() {
  const platforms = await api('platforms');
  const container = document.getElementById('platform-status');
  if (!container || !platforms) return;

  container.innerHTML = platforms.map(p => `
    <div style="display:flex;align-items:center;justify-content:space-between;padding:10px 0;border-bottom:1px solid var(--border);">
      <div class="flex items-center gap-1">
        <span class="platform-icon ${p.platform}" style="width:32px;height:32px;border-radius:6px;display:inline-flex;align-items:center;justify-content:center;font-size:13px;font-weight:700;">${platformIcon(p.platform)}</span>
        <span style="text-transform:capitalize;font-weight:500;">${p.platform.replace('_', ' ')}</span>
      </div>
      ${statusBadge(p.status)}
    </div>
  `).join('');
}

async function loadChart() {
  const data = await api('chart-data');
  const canvas = document.getElementById('spend-leads-chart');
  if (!canvas || !data || data.length === 0) return;

  if (typeof Chart === 'undefined') return;

  const labels = data.map(d => d.date);
  new Chart(canvas, {
    type: 'line',
    data: {
      labels,
      datasets: [
        {
          label: 'Facebook Spend',
          data: data.map(d => d.facebook_spend),
          borderColor: '#1877f2',
          backgroundColor: 'rgba(24,119,242,0.1)',
          fill: true,
          tension: 0.4,
        },
        {
          label: 'Instagram Spend',
          data: data.map(d => d.instagram_spend),
          borderColor: '#e6683c',
          backgroundColor: 'rgba(230,104,60,0.1)',
          fill: true,
          tension: 0.4,
        },
        {
          label: 'Facebook Leads',
          data: data.map(d => d.facebook_leads),
          borderColor: '#22c55e',
          backgroundColor: 'rgba(34,197,94,0.1)',
          fill: false,
          tension: 0.4,
          yAxisID: 'y1',
        },
        {
          label: 'Instagram Leads',
          data: data.map(d => d.instagram_leads),
          borderColor: '#a855f7',
          backgroundColor: 'rgba(168,85,247,0.1)',
          fill: false,
          tension: 0.4,
          yAxisID: 'y1',
        },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      plugins: {
        legend: { labels: { color: '#b8a9d4', font: { size: 12 } } },
      },
      scales: {
        x: { ticks: { color: '#8b7aaa' }, grid: { color: 'rgba(61,45,92,0.3)' } },
        y: { ticks: { color: '#8b7aaa', callback: v => '$' + v }, grid: { color: 'rgba(61,45,92,0.3)' }, title: { display: true, text: 'Spend ($)', color: '#8b7aaa' } },
        y1: { position: 'right', ticks: { color: '#8b7aaa' }, grid: { display: false }, title: { display: true, text: 'Leads', color: '#8b7aaa' } },
      },
    },
  });
}

// ====================================================
// Ads Page
// ====================================================
async function loadAdsPage() {
  const campaigns = await api('campaigns');
  const tbody = document.getElementById('all-campaigns-body');
  if (!tbody || !campaigns) return;

  if (campaigns.length === 0) {
    tbody.innerHTML = '<tr><td colspan="9" class="text-muted" style="text-align:center;padding:40px;">No campaigns created yet. Click "Launch New Ads" to get started.</td></tr>';
    return;
  }

  tbody.innerHTML = campaigns.map(c => `
    <tr>
      <td>
        <div class="flex items-center gap-1">
          <span class="platform-icon ${c.platform}" style="width:28px;height:28px;border-radius:6px;display:inline-flex;align-items:center;justify-content:center;font-size:12px;font-weight:700;">${platformIcon(c.platform)}</span>
          <div>
            <div style="font-weight:600;">${c.headline || c.name}</div>
            <div style="font-size:12px;color:var(--text-muted);">${c.angle || ''}</div>
          </div>
        </div>
      </td>
      <td>${c.platform}</td>
      <td>${statusBadge(c.status)}</td>
      <td>${formatCurrency(c.daily_budget)}</td>
      <td>${formatNumber(c.impressions)}</td>
      <td>${formatNumber(c.clicks)}</td>
      <td>${formatNumber(c.leads)}</td>
      <td>${formatCurrency(c.cpl)}</td>
      <td>
        ${c.status === 'active' || c.status === 'winner' ?
          `<button class="btn btn-sm btn-danger" onclick="pauseCampaign(${c.id})">Pause</button>` :
          `<span class="text-muted">—</span>`
        }
      </td>
    </tr>
  `).join('');
}

async function launchNewAds() {
  const btn = document.getElementById('btn-launch-ads');
  if (btn) { btn.disabled = true; btn.innerHTML = '<span class="spinner"></span> Launching...'; }

  showToast('AI is generating ad variations and launching campaigns...', 'info');
  const result = await api('campaigns/launch', { method: 'POST' });

  if (result && result.success) {
    showToast(`Successfully launched ${result.launched.length} ads!`, 'success');
    loadAdsPage();
  } else {
    showToast(`Launch failed: ${result?.error || 'Unknown error'}`, 'error');
  }

  if (btn) { btn.disabled = false; btn.innerHTML = 'Launch New Ads'; }
}

async function reviewAds() {
  showToast('AI is reviewing ad performance...', 'info');
  const result = await api('campaigns/review', { method: 'POST' });
  if (result && result.success) {
    showToast('Ad review complete!', 'success');
    loadAdsPage();
  } else {
    showToast(`Review failed: ${result?.error || 'Unknown error'}`, 'error');
  }
}

async function pauseCampaign(id) {
  const result = await api(`campaigns/${id}/pause`, { method: 'POST' });
  if (result && result.success) {
    showToast('Campaign paused', 'success');
    loadAdsPage();
  }
}

// ====================================================
// Leads Page
// ====================================================
async function loadLeadsPage() {
  const filter = document.getElementById('lead-status-filter')?.value || 'all';
  const leads = await api(`leads?status=${filter}`);
  const tbody = document.getElementById('leads-table-body');
  if (!tbody || !leads) return;

  // Update counts
  const allLeads = await api('leads?status=all');
  if (allLeads) {
    const counts = { New: 0, Contacted: 0, Qualified: 0, Funded: 0 };
    allLeads.forEach(l => { if (counts[l.status] !== undefined) counts[l.status]++; });
    setText('count-new', counts.New);
    setText('count-contacted', counts.Contacted);
    setText('count-qualified', counts.Qualified);
    setText('count-funded', counts.Funded);
    setText('count-total', allLeads.length);
  }

  if (leads.length === 0) {
    tbody.innerHTML = '<tr><td colspan="8" class="text-muted" style="text-align:center;padding:40px;">No leads found.</td></tr>';
    return;
  }

  tbody.innerHTML = leads.map(l => `
    <tr>
      <td><strong>${l.name || '—'}</strong></td>
      <td>${l.phone || '—'}</td>
      <td>${l.email || '—'}</td>
      <td>${l.business_name || '—'}</td>
      <td>${l.industry || '—'}</td>
      <td>${l.funding_amount || '—'}</td>
      <td>
        <select class="form-control" style="width:130px;padding:6px 10px;font-size:12px;" onchange="updateLeadStatus(${l.id}, this.value)">
          ${['New', 'Contacted', 'Qualified', 'Funded'].map(s =>
            `<option value="${s}" ${l.status === s ? 'selected' : ''}>${s}</option>`
          ).join('')}
        </select>
      </td>
      <td>${timeAgo(l.created_at)}</td>
    </tr>
  `).join('');
}

async function updateLeadStatus(id, status) {
  const result = await api(`leads/${id}/status`, {
    method: 'POST',
    body: JSON.stringify({ status }),
  });
  if (result && result.success) {
    showToast(`Lead updated to ${status}`, 'success');
    loadLeadsPage();
  }
}

async function syncLeads() {
  showToast('Syncing leads from Facebook...', 'info');
  const result = await api('leads/sync', { method: 'POST' });
  if (result && result.success) {
    showToast(`Sync complete! ${result.new_leads} new leads.`, 'success');
    loadLeadsPage();
  }
}

function showAddLeadModal() {
  document.getElementById('add-lead-modal').classList.add('active');
}

function hideAddLeadModal() {
  document.getElementById('add-lead-modal').classList.remove('active');
}

async function addLead(e) {
  e.preventDefault();
  const form = e.target;
  const data = Object.fromEntries(new FormData(form));
  const result = await api('leads', { method: 'POST', body: JSON.stringify(data) });
  if (result && result.success) {
    showToast('Lead added!', 'success');
    hideAddLeadModal();
    form.reset();
    loadLeadsPage();
  }
}

// ====================================================
// Social Scheduler Page
// ====================================================
async function loadSchedulerPage() {
  const posts = await api('social/posts');
  const container = document.getElementById('social-posts-list');
  if (!container || !posts) return;

  if (posts.length === 0) {
    container.innerHTML = '<div class="empty-state"><div class="icon">&#128221;</div><h3>No posts yet</h3><p>Click "Post Now" to generate and publish your first social media post.</p></div>';
    return;
  }

  container.innerHTML = posts.map(p => {
    let platforms = '—';
    try { platforms = JSON.parse(p.platforms).join(', '); } catch(e) { platforms = p.platforms; }
    return `
      <div class="post-card">
        <div class="post-text">${p.text || ''}</div>
        <div class="post-meta">
          ${statusBadge(p.status)}
          <span>Platforms: ${platforms}</span>
          <span>Topic: ${p.topic || '—'}</span>
          <span>${timeAgo(p.posted_at)}</span>
        </div>
      </div>
    `;
  }).join('');
}

async function postNow() {
  const btn = document.getElementById('btn-post-now');
  if (btn) { btn.disabled = true; btn.innerHTML = '<span class="spinner"></span> Generating...'; }

  showToast('AI is generating and posting content...', 'info');
  const result = await api('social/post-now', { method: 'POST' });
  if (result && result.success) {
    showToast('Content posted!', 'success');
    loadSchedulerPage();
  } else {
    showToast('Post failed', 'error');
  }

  if (btn) { btn.disabled = false; btn.innerHTML = 'Post Now'; }
}

async function generatePreview() {
  const container = document.getElementById('content-preview');
  if (!container) return;
  container.innerHTML = '<div class="loading-overlay"><span class="spinner"></span> Generating preview...</div>';

  const result = await api('social/generate', { method: 'POST' });
  if (result && result.success) {
    container.innerHTML = `
      <div class="post-card">
        <div class="post-text">${result.content.text}</div>
        <div class="post-meta">
          <span class="badge badge-info">Preview</span>
          <span>Topic: ${result.content.topic}</span>
        </div>
      </div>
    `;
  } else {
    container.innerHTML = '<p class="text-muted">Failed to generate preview.</p>';
  }
}

// ====================================================
// Platforms Page
// ====================================================
async function loadPlatformsPage() {
  const platforms = await api('platforms');
  const container = document.getElementById('platforms-list');
  if (!container || !platforms) return;

  const labels = {
    facebook: 'Facebook Ads',
    instagram: 'Instagram Ads',
    google_ads: 'Google Ads',
    tiktok: 'TikTok Ads',
    linkedin: 'LinkedIn Ads',
    youtube: 'YouTube Ads',
  };

  const credFields = {
    google_ads: 'Google Ads Developer Token',
    tiktok: 'TikTok Access Token',
    linkedin: 'LinkedIn Access Token',
    youtube: 'Google Ads Developer Token',
  };

  container.innerHTML = platforms.map(p => `
    <div class="platform-card" style="margin-bottom:16px;">
      <div class="platform-info">
        <div class="platform-icon ${p.platform}">${platformIcon(p.platform)}</div>
        <div class="platform-details">
          <h3>${labels[p.platform] || p.platform}</h3>
          <div class="meta">${p.status === 'live' ? (p.connected_at ? 'Connected ' + timeAgo(p.connected_at) : 'Active — payment on file') : 'Awaiting API credentials'}</div>
        </div>
      </div>
      <div>
        ${p.status === 'live' ?
          '<span class="badge badge-success">LIVE</span>' :
          `<button class="btn btn-primary btn-sm" onclick="showConnectModal('${p.platform}', '${credFields[p.platform] || 'API Credential'}')">Connect</button>`
        }
      </div>
    </div>
  `).join('');
}

let connectingPlatform = null;

function showConnectModal(platform, fieldLabel) {
  connectingPlatform = platform;
  document.getElementById('connect-modal').classList.add('active');
  document.getElementById('connect-field-label').textContent = fieldLabel;
  document.getElementById('connect-platform-name').textContent = platform.replace('_', ' ');
  document.getElementById('connect-credential').value = '';
}

function hideConnectModal() {
  document.getElementById('connect-modal').classList.remove('active');
  connectingPlatform = null;
}

async function connectPlatform() {
  const credential = document.getElementById('connect-credential').value.trim();
  if (!credential) { showToast('Please enter a credential', 'error'); return; }

  const result = await api('platforms/connect', {
    method: 'POST',
    body: JSON.stringify({ platform: connectingPlatform, credentials: credential }),
  });

  if (result && result.success) {
    showToast(`${connectingPlatform} connected!`, 'success');
    hideConnectModal();
    loadPlatformsPage();
  }
}

// ====================================================
// Run Agent
// ====================================================
async function runAgent(name) {
  showToast(`Running ${name.replace('_', ' ')}...`, 'info');
  const result = await api('agents/run', {
    method: 'POST',
    body: JSON.stringify({ agent: name }),
  });
  if (result && result.success) {
    showToast(`${name.replace('_', ' ')} started!`, 'success');
  }
}

// ====================================================
// Utility
// ====================================================
function setText(id, text) {
  const el = document.getElementById(id);
  if (el) el.textContent = text;
}

// Mobile sidebar toggle
function toggleSidebar() {
  document.querySelector('.sidebar')?.classList.toggle('open');
}

// Auto-refresh every 30 seconds
function startAutoRefresh(loadFn) {
  loadFn();
  setInterval(loadFn, 30000);
}
