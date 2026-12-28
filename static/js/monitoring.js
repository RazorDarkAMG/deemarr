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

  async function callMonitorAPI(kind, target, action) {
    try {
      const res = await fetch("/api/monitor", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-CSRFToken": _csrf()
        },
        credentials: "same-origin",
        body: JSON.stringify({ kind, target, action })
      });
      const json = await res.json();
      return json;
    } catch (e) {
      console.error("[monitoring] API call failed:", e);
      return { ok: false, error: e.message };
    }
  }

  // React to monitor API changes to keep buttons in sync
  window.addEventListener('monitor:changed', (ev) => {
    const { kind, target, action } = ev.detail || {};
    if(!kind || !target || !action) return;
    document.querySelectorAll(`[data-monitor-button][data-type="${kind}"][data-entity-id="${target}"]`).forEach(btn => {
      btn.classList.add('pill-btn');
      if(action === 'add'){
        btn.classList.add('monitoring');
        btn.textContent = 'Monitoring';
        btn.setAttribute('aria-pressed', 'true');
      } else {
        btn.classList.remove('monitoring');
        btn.textContent = 'Monitor';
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
        if (!/monitoring/i.test(btn.textContent)) btn.textContent = "Monitoring";
        btn.setAttribute("aria-pressed", "true");
      } else {
        btn.classList.remove("monitoring");
        if (!/monitor(ing)?/i.test(btn.textContent)) btn.textContent = "Monitor";
        btn.setAttribute("aria-pressed", "false");
      }
    });
  }

  function wireMonitorButtons() {
    document.addEventListener("click", async (ev) => {
      const btn = ev.target.closest("[data-monitor-button]");
      if (!btn) return;
      
      ev.preventDefault();
      ev.stopPropagation();

      const type = (btn.dataset.type || "").toLowerCase();
      const id = (btn.dataset.entityId || "").trim();
      const name = btn.getAttribute("data-entity-name") || "this item";
      
      if (!type || !id) {
        console.warn("[monitoring] Missing type or entity ID");
        return;
      }

      // If already monitoring, show notification and return
      if (btn.classList.contains("monitoring")) {
        if (typeof window.notify === "function") {
          window.notify(`You are already monitoring ${name} future releases`, 2200);
        } else {
          alert(`You are already monitoring ${name} future releases`);
        }
        return;
      }

      // Set button to loading state
      const originalText = btn.textContent;
      btn.textContent = "Adding...";
      btn.disabled = true;
      btn.setAttribute("aria-busy", "true");

      try {
        const result = await callMonitorAPI(type, id, "add");
        
        if (result.ok) {
          // Update button state
          btn.classList.add("monitoring");
          btn.textContent = "Monitoring";
          btn.setAttribute("aria-pressed", "true");
          
          // Dispatch event for other UI components
          window.dispatchEvent(new CustomEvent('monitor:changed', {
            detail: { kind: type, target: id, action: 'add' }
          }));
          
          // Show success notification
          if (typeof window.notify === "function") {
            window.notify(`Now monitoring ${name} for new releases`, 2000);
          } else if (typeof window.toast === "function") {
            window.toast(`Now monitoring ${name}`);
          }
        } else {
          // Show error
          const errorMsg = result.error || "Failed to add monitor";
          if (typeof window.notify === "function") {
            window.notify(`Error: ${errorMsg}`, 3000);
          } else {
            alert(`Error: ${errorMsg}`);
          }
          console.error("[monitoring] Add failed:", result);
        }
      } catch (e) {
        console.error("[monitoring] Add error:", e);
        if (typeof window.notify === "function") {
          window.notify("Error adding monitor", 3000);
        } else {
          alert("Error adding monitor");
        }
      } finally {
        // Reset button state if not successful
        if (!btn.classList.contains("monitoring")) {
          btn.textContent = originalText;
        }
        btn.disabled = false;
        btn.removeAttribute("aria-busy");
      }
    }, true);
  }

  // Expose a global refresh to re-sync monitored state on demand
  window.refreshMonitoringUI = async function(showFeedback = false) {
    try {
      const data = await fetchMonitors();
      applyMonitoringState(data);
      if (showFeedback) {
        if (typeof window.toast === "function") {
          window.toast("Monitor state refreshed");
        } else if (typeof window.notify === "function") {
          window.notify("Monitor state refreshed", 1500);
        }
      }
    } catch (e) {
      console.error("[monitoring] Refresh failed:", e);
      if (showFeedback) {
        if (typeof window.notify === "function") {
          window.notify("Failed to refresh monitor state", 3000);
        }
      }
    }
  };

  function wireRefreshButton(){
    const btn = document.querySelector("[data-refresh-monitor]");
    if(!btn) return;
    btn.addEventListener("click", async (e)=>{
      e.preventDefault();
      btn.setAttribute("aria-busy","true");
      btn.disabled = true;
      const originalText = btn.textContent;
      btn.textContent = "Refreshing...";
      
      try { 
        // Call API to refresh server-side cache first
        await fetch("/api/refresh_monitors", {
          method: "POST",
          headers: {
            "X-CSRFToken": _csrf()
          },
          credentials: "same-origin"
        });
        
        // Then refresh UI
        await window.refreshMonitoringUI(true); 
      } catch (e) {
        console.error("[monitoring] Refresh failed:", e);
        if (typeof window.notify === "function") {
          window.notify("Failed to refresh monitors", 3000);
        }
      } finally { 
        btn.removeAttribute("aria-busy");
        btn.disabled = false;
        btn.textContent = originalText;
      }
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