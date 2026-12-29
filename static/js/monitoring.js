(function () {
  function _csrf(){
    try {
      if (typeof csrftoken === 'function') return csrftoken();
      const m = document.querySelector('meta[name="csrf-token"]');
      if (m && m.content) return m.content;
      const match = document.cookie.match(/csrf_token=([^;]+)/);
      return match ? decodeURIComponent(match[1]) : '';
    } catch(e){ return ''; }
  }

  function tr(key, fallback, vars) {
    let text = (window.I18N && window.I18N[key]) || fallback || key;
    if (vars) {
      for (const [k, v] of Object.entries(vars)) {
        text = text.replace(`{${k}}`, String(v));
      }
    }
    return text;
  }

  function showNotice(message, type = "info", duration = 3200) {
    const text = String(message || "");
    if (!text) return;

    if (window.toast) {
      if (type === "error" && typeof window.toast.error === "function") {
        window.toast.error(text, { duration });
        return;
      }
      if (type === "success" && typeof window.toast.success === "function") {
        window.toast.success(text, { duration });
        return;
      }
      if (typeof window.toast.info === "function") {
        window.toast.info(text, { duration });
        return;
      }
      if (typeof window.toast === "function") {
        window.toast(text);
        return;
      }
    }

    // Fallback: discreet dark-themed toast banner (never native alert)
    let container = document.getElementById("dw-inline-toast-container");
    if (!container) {
      container = document.createElement("div");
      container.id = "dw-inline-toast-container";
      container.style.cssText =
        "position:fixed;top:80px;right:20px;z-index:2000;display:flex;flex-direction:column;gap:8px;max-width:360px;";
      document.body.appendChild(container);
    }
    const banner = document.createElement("div");
    const borderColor =
      type === "error"
        ? "rgba(220, 38, 38, 0.55)"
        : type === "success"
        ? "rgba(16, 185, 129, 0.5)"
        : "rgba(255, 255, 255, 0.16)";
    const textColor = type === "error" ? "#fca5a5" : "#ffffff";
    banner.setAttribute("role", type === "error" ? "alert" : "status");
    banner.style.cssText =
      `background:rgba(22,22,26,0.95);color:${textColor};border:1px solid ${borderColor};` +
      "border-radius:12px;padding:12px 16px;font-size:0.92rem;box-shadow:0 12px 30px rgba(0,0,0,0.45);" +
      "backdrop-filter:blur(12px);transition:opacity 0.25s ease;";
    banner.textContent = text;
    container.appendChild(banner);
    setTimeout(() => {
      banner.style.opacity = "0";
      setTimeout(() => banner.remove(), 260);
    }, duration);
  }

  console.log("monitoring.js loaded");

  async function fetchMonitors() {
    try {
      const res = await fetch("/api/monitors", { 
        credentials: "same-origin",
        headers: {
          'X-CSRFToken': _csrf()
        }
      });
      const json = await res.json();
      if (!json.ok) throw new Error(json.error || "Monitor API failed");
      return {
        artists: new Set((json.data?.artists ?? json.artists) || []),
        playlists: new Set((json.data?.playlists ?? json.playlists) || []),
      };
    } catch (e) {
      console.warn("[monitoring] failed to load monitors:", e);
      return { artists: new Set(), playlists: new Set() };
    }
  }

  async function callMonitorAPI(kind, target, action, releaseTypes) {
    try {
      const payload = { kind, target, action };
      if (Array.isArray(releaseTypes)) {
        payload.release_types = releaseTypes;
      }
      const res = await fetch("/api/monitor", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-CSRFToken": _csrf()
        },
        credentials: "same-origin",
        body: JSON.stringify(payload)
      });
      const json = await res.json().catch(() => ({}));
      if (!res.ok && json.ok !== false) {
        return { ok: false, error: json.error || `HTTP ${res.status}` };
      }
      return json;
    } catch (e) {
      console.error("[monitoring] API call failed:", e);
      return { ok: false, error: e.message || "Network error" };
    }
  }

  // React to monitor API changes to keep all buttons (hero + sticky) in sync
  window.addEventListener('monitor:changed', (ev) => {
    const { kind, target, action, release_types } = ev.detail || {};
    if (!kind || !target || !action) return;
    document.querySelectorAll(`[data-monitor-button][data-type="${kind}"][data-entity-id="${target}"]`).forEach(btn => {
      btn.classList.add('pill-btn');
      if (Array.isArray(release_types) && release_types.length) {
        btn.dataset.releaseTypes = release_types.join(',');
      }
      if (action === 'add' || action === 'update') {
        btn.classList.add('monitoring');
        btn.textContent = tr('artist.monitored', 'Monitored');
        btn.setAttribute('aria-pressed', 'true');
      } else {
        btn.classList.remove('monitoring');
        btn.textContent = tr('artist.monitor', 'Monitor');
        btn.setAttribute('aria-pressed', 'false');
      }
    });
  });

  function applyMonitoringState({ artists, playlists }) {
    document.querySelectorAll("[data-monitor-button]").forEach((btn) => {
      const type = (btn.dataset.type || "").toLowerCase();
      const id = (btn.dataset.entityId || "").trim();
      if (!type || !id) return;
      const monitored = (type === "artist" && artists.has(id)) || (type === "playlist" && playlists.has(id));
      btn.classList.add("pill-btn");
      if (monitored) {
        btn.classList.add("monitoring");
        btn.textContent = tr('artist.monitored', 'Monitored');
        btn.setAttribute("aria-pressed", "true");
      } else {
        btn.classList.remove("monitoring");
        btn.textContent = tr('artist.monitor', 'Monitor');
        btn.setAttribute("aria-pressed", "false");
      }
    });
  }

  function wireMonitorButtons() {
    // Hover label preview: "Monitored" -> "Unmonitor" on hover
    document.addEventListener("mouseenter", (ev) => {
      const btn = ev.target && ev.target.closest ? ev.target.closest("[data-monitor-button]") : null;
      if (!btn || btn.disabled) return;
      if (btn.classList.contains("monitoring")) {
        btn.textContent = tr('artist.unmonitor', 'Unmonitor');
      }
    }, true);

    document.addEventListener("mouseleave", (ev) => {
      const btn = ev.target && ev.target.closest ? ev.target.closest("[data-monitor-button]") : null;
      if (!btn || btn.disabled) return;
      if (btn.classList.contains("monitoring")) {
        btn.textContent = tr('artist.monitored', 'Monitored');
      }
    }, true);

    // Edit release types button on /artist/<id> for already-monitored artists
    document.addEventListener("click", (ev) => {
      const editBtn = ev.target.closest("[data-edit-follow-types]");
      if (!editBtn) return;
      ev.preventDefault();
      ev.stopPropagation();

      const id = (editBtn.dataset.entityId || "").trim();
      const name = editBtn.getAttribute("data-entity-name") || "Artist";
      if (!id || typeof window.openFollowArtistModal !== "function") return;

      const mainBtn = document.querySelector(`[data-monitor-button][data-type="artist"][data-entity-id="${id}"]`);
      const rawTypes = (mainBtn && mainBtn.dataset.releaseTypes) ? mainBtn.dataset.releaseTypes.split(",").filter(Boolean) : ["album", "ep", "single"];

      window.openFollowArtistModal({
        artistName: name,
        deezerId: id,
        isMonitored: true,
        releaseTypes: rawTypes.length ? rawTypes : ["album", "ep", "single"],
        onConfirm: async (selectedTypes) => {
          const result = await callMonitorAPI("artist", id, "update", selectedTypes);
          if (result && result.ok) {
            const finalTypes = Array.isArray(result.release_types) && result.release_types.length
              ? result.release_types
              : selectedTypes;
            window.dispatchEvent(new CustomEvent("monitor:changed", {
              detail: { kind: "artist", target: id, action: "update", release_types: finalTypes }
            }));
            showNotice(tr("follow_modal.updated", "Release types updated for {name}", { name }), "success", 2400);
            return true;
          }
          const rawDetail = (result && (result.error || result.stderr || result.stdout)) || "";
          throw new Error(String(rawDetail).trim() || "Failed to update release types");
        }
      });
    }, true);

    document.addEventListener("click", async (ev) => {
      const btn = ev.target.closest("[data-monitor-button]");
      if (!btn) return;
      
      ev.preventDefault();
      ev.stopPropagation();

      if (btn.disabled) return;

      const type = (btn.dataset.type || "").toLowerCase();
      const id = (btn.dataset.entityId || "").trim();
      const name = btn.getAttribute("data-entity-name") || "this item";
      
      if (!type || !id) {
        console.warn("[monitoring] Missing type or entity ID");
        return;
      }

      const wasMonitored = btn.classList.contains("monitoring");
      const action = wasMonitored ? "remove" : "add";

      // When following an artist and the per-artist follow modal is present, open it first
      if (type === "artist" && action === "add" && typeof window.openFollowArtistModal === "function") {
        window.openFollowArtistModal({
          artistName: name,
          deezerId: id,
          isMonitored: false,
          releaseTypes: ["album", "ep", "single"],
          onConfirm: async (selectedTypes) => {
            const result = await callMonitorAPI("artist", id, "add", selectedTypes);
            if (result && result.ok) {
              const finalTypes = Array.isArray(result.release_types) && result.release_types.length
                ? result.release_types
                : selectedTypes;
              btn.classList.add("monitoring");
              btn.textContent = tr("artist.monitored", "Monitored");
              btn.setAttribute("aria-pressed", "true");
              btn.dataset.releaseTypes = finalTypes.join(",");
              window.dispatchEvent(new CustomEvent("monitor:changed", {
                detail: { kind: "artist", target: id, action: "add", release_types: finalTypes }
              }));
              showNotice(
                result.already_monitored
                  ? tr("artist.already_monitoring", "Already monitoring {name}", { name })
                  : tr("artist.now_monitoring", "Now monitoring {name} for new releases", { name }),
                result.already_monitored ? "info" : "success",
                2400
              );
              return true;
            }
            const rawDetail = (result && (result.error || result.stderr || result.stdout)) || "";
            throw new Error(String(rawDetail).trim() || "Failed to add monitor");
          }
        });
        return;
      }

      // Set button to updating state
      btn.textContent = tr('artist.updating', 'Updating...');
      btn.disabled = true;
      btn.setAttribute("aria-busy", "true");

      try {
        const result = await callMonitorAPI(type, id, action);
        
        if (result && result.ok) {
          if (action === "add") {
            btn.classList.add("monitoring");
            btn.textContent = tr('artist.monitored', 'Monitored');
            btn.setAttribute("aria-pressed", "true");
          } else {
            btn.classList.remove("monitoring");
            btn.textContent = tr('artist.monitor', 'Monitor');
            btn.setAttribute("aria-pressed", "false");
          }
          
          // Dispatch event for other UI components (e.g., sticky header button)
          window.dispatchEvent(new CustomEvent('monitor:changed', {
            detail: { kind: type, target: id, action }
          }));
          
          if (action === "add") {
            if (result.already_monitored) {
              showNotice(tr('artist.already_monitoring', 'Already monitoring {name}', { name }), "info", 2400);
            } else {
              showNotice(tr('artist.now_monitoring', 'Now monitoring {name} for new releases', { name }), "success", 2400);
            }
          } else {
            showNotice(tr('artist.stopped_monitoring', 'Stopped monitoring {name}', { name }), "info", 2400);
          }
        } else {
          // Restore previous state and surface real backend error via toast
          btn.textContent = wasMonitored ? tr('artist.monitored', 'Monitored') : tr('artist.monitor', 'Monitor');
          const rawDetail = (result && (result.error || result.stderr || result.stdout)) || "";
          const errorMsg = String(rawDetail).trim() || `Failed to ${action} monitor`;
          showNotice(errorMsg, "error", 4500);
          console.error("[monitoring] Toggle failed:", result);
        }
      } catch (e) {
        btn.textContent = wasMonitored ? tr('artist.monitored', 'Monitored') : tr('artist.monitor', 'Monitor');
        console.error("[monitoring] Toggle error:", e);
        showNotice(e && e.message ? e.message : "Error updating monitor", "error", 4500);
      } finally {
        btn.disabled = false;
        btn.removeAttribute("aria-busy");
      }
    }, true);
  }

  function _showToast(msg, level) {
    const kind = level || "info";
    if (window.toast && typeof window.toast[kind] === "function") {
      window.toast[kind](msg);
      return;
    }
    if (window.toast && typeof window.toast.info === "function") {
      window.toast.info(msg);
      return;
    }
    if (typeof window.notify === "function") {
      window.notify(msg, kind === "error" ? 4000 : 2500);
    }
  }

  function _trVars(key, fallback, vars) {
    let text = tr(key, fallback);
    if (vars) {
      for (const [k, v] of Object.entries(vars)) {
        text = text.replace(`{${k}}`, String(v));
      }
    }
    return text;
  }

  // Expose a global refresh to re-sync monitored state on demand
  window.refreshMonitoringUI = async function(showFeedback = false) {
    try {
      const data = await fetchMonitors();
      applyMonitoringState(data);
      if (showFeedback) {
        _showToast(tr("artist.rescan_done", "Library refreshed"), "success");
      }
    } catch (e) {
      console.error("[monitoring] Refresh failed:", e);
      if (showFeedback) {
        _showToast(tr("artist.rescan_error", "Failed to refresh"), "error");
      }
    }
  };

  function _applyArtistRescanUI(data) {
    if (!data || !data.ok) return;
    const ownedSet = new Set((data.owned_release_ids || []).map(String));
    const inLibLabel = tr("artist.in_library", "In library");
    const missingLabel = tr("artist.missing", "Missing");

    document.querySelectorAll(".card[data-release-id]").forEach(card => {
      const rid = String(card.getAttribute("data-release-id") || "").trim();
      if (!rid) return;
      const badge = card.querySelector(".in-library-badge");
      if (!badge) return;
      if (ownedSet.has(rid)) {
        badge.classList.remove("missing-badge");
        badge.textContent = inLibLabel;
        const quickBtn = card.querySelector(".card-quick-dl-btn");
        if (quickBtn) quickBtn.remove();
      } else {
        badge.classList.add("missing-badge");
        badge.textContent = missingLabel;
      }
    });

    const stats = data.stats || {};
    const statsItem = document.getElementById("artistLibStatsItem");
    const statsText = document.getElementById("artistLibStatsText");
    if (statsItem && statsText) {
      if (stats.in_library) {
        const parts = [
          _trVars("monitoring.albums_count", "{count} album(s)", { count: stats.albums_count || 0 }),
          _trVars("library.tracks_count", "{count} track(s)", { count: stats.tracks_count || 0 })
        ];
        if (stats.size_formatted) parts.push(stats.size_formatted);
        statsText.textContent = parts.join(" · ");
        statsItem.style.display = "";
      } else {
        statsText.textContent = "";
        statsItem.style.display = "none";
      }
    }
  }

  function wireRefreshButton(){
    const btns = document.querySelectorAll("[data-refresh-monitor]");
    if (!btns.length) return;
    btns.forEach(btn => {
      btn.addEventListener("click", async (e) => {
        e.preventDefault();
        btn.setAttribute("aria-busy", "true");
        btn.disabled = true;
        const originalText = btn.textContent;
        btn.textContent = "⟳ " + tr("artist.refreshing", "Refreshing…");

        const artistId = (btn.getAttribute("data-artist-id") || "").trim();
        try {
          if (artistId) {
            const res = await fetch(`/api/artist/${encodeURIComponent(artistId)}/rescan`, {
              method: "POST",
              headers: { "X-CSRFToken": _csrf() },
              credentials: "same-origin"
            });
            const data = await res.json().catch(() => ({}));
            if (res.ok && data.ok) {
              _applyArtistRescanUI(data);
              try {
                const monData = await fetchMonitors();
                applyMonitoringState(monData);
              } catch (_) {}
              _showToast(tr("artist.rescan_done", "Artist library refreshed"), "success");
            } else {
              _showToast((data && data.error) || tr("artist.rescan_error", "Failed to refresh artist library"), "error");
            }
          } else {
            await fetch("/api/refresh_monitors", {
              method: "POST",
              headers: { "X-CSRFToken": _csrf() },
              credentials: "same-origin"
            });
            await window.refreshMonitoringUI(true);
          }
        } catch (err) {
          console.error("[monitoring] Refresh failed:", err);
          _showToast((err && err.message) || tr("artist.rescan_error", "Failed to refresh artist library"), "error");
        } finally {
          btn.removeAttribute("aria-busy");
          btn.disabled = false;
          btn.textContent = originalText;
        }
      });
    });
  }

  async function init() {
    wireMonitorButtons();
    wireRefreshButton();
    const data = await fetchMonitors();
    applyMonitoringState(data);
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();