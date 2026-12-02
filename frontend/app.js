(() => {
  const MODES = ["AUTO", "FINGER_ONLY", "HEAD_ONLY", "PAUSED"];

  const videoFeed = document.getElementById("videoFeed");
  const boundingBoxOverlay = document.getElementById("boundingBoxOverlay");
  const overlayLabel = document.getElementById("overlayLabel");
  const stateBadge = document.getElementById("stateBadge");
  const modeLabel = document.getElementById("modeLabel");
  const fpsValue = document.getElementById("fpsValue");
  const coordsValue = document.getElementById("coordsValue");
  const wsStatus = document.getElementById("wsStatus");
  const wsDot = document.getElementById("wsDot");
  const clickToast = document.getElementById("clickToast");

  const smoothingSlider = document.getElementById("smoothingSlider");
  const smoothingVal = document.getElementById("smoothingVal");
  const marginSlider = document.getElementById("marginSlider");
  const marginVal = document.getElementById("marginVal");
  const pinchSlider = document.getElementById("pinchSlider");
  const pinchVal = document.getElementById("pinchVal");

  const cursorToggleBtn = document.getElementById("cursorToggleBtn");
  const cursorToggleState = document.getElementById("cursorToggleState");
  const stopServerBtn = document.getElementById("stopServerBtn");
  const modeButtons = Array.from(document.querySelectorAll(".mode-btn"));

  let ws = null;
  let currentMode = "AUTO";
  let cursorEnabled = true;
  let stoppedByUser = false;
  let toastTimeout = null;

  function sendConfig(payload) {
    if (ws && ws.readyState === WebSocket.OPEN) {
      ws.send(JSON.stringify(payload));
    }
  }

  function updateModeButtons(activeMode) {
    currentMode = activeMode;
    modeLabel.textContent = `MODE: ${activeMode}`;
    modeButtons.forEach((btn) => {
      const isSelected = btn.dataset.mode === activeMode;
      btn.classList.toggle("bg-sky-600", isSelected);
      btn.classList.toggle("border-sky-400", isSelected);
      btn.classList.toggle("text-white", isSelected);
      btn.classList.toggle("bg-slate-800", !isSelected);
      btn.classList.toggle("border-slate-700", !isSelected);
    });
  }

  function updateCursorToggle(enabled) {
    cursorEnabled = enabled;
    cursorToggleState.textContent = enabled ? "ON" : "OFF";
    cursorToggleBtn.classList.toggle("bg-emerald-600", enabled);
    cursorToggleBtn.classList.toggle("hover:bg-emerald-500", enabled);
    cursorToggleBtn.classList.toggle("bg-rose-600", !enabled);
    cursorToggleBtn.classList.toggle("hover:bg-rose-500", !enabled);
  }

  function updateStateBadge(activeSource) {
    stateBadge.textContent = activeSource;
    stateBadge.className =
      "px-2.5 py-0.5 rounded-full text-xs font-semibold border ";

    if (activeSource === "FINGER") {
      stateBadge.className += "bg-emerald-500/20 text-emerald-300 border-emerald-500/40";
      boundingBoxOverlay.style.borderColor = "rgba(52, 211, 153, 0.85)";
      overlayLabel.textContent = "FINGER BOX";
      overlayLabel.className =
        "absolute -top-6 left-2 text-[11px] font-mono font-semibold px-1.5 py-0.5 rounded bg-slate-900/90 text-emerald-400 border border-emerald-500/40";
    } else if (activeSource === "HEAD") {
      stateBadge.className += "bg-sky-500/20 text-sky-300 border-sky-500/40";
      boundingBoxOverlay.style.borderColor = "rgba(56, 189, 248, 0.85)";
      overlayLabel.textContent = "HEAD BOX";
      overlayLabel.className =
        "absolute -top-6 left-2 text-[11px] font-mono font-semibold px-1.5 py-0.5 rounded bg-slate-900/90 text-sky-400 border border-sky-500/40";
    } else if (activeSource === "PAUSED") {
      stateBadge.className += "bg-amber-500/20 text-amber-300 border-amber-500/40";
      boundingBoxOverlay.style.borderColor = "rgba(148, 163, 184, 0.5)";
      overlayLabel.textContent = "PAUSED";
    } else {
      stateBadge.className += "bg-slate-800 text-slate-300 border-slate-700";
      boundingBoxOverlay.style.borderColor = "rgba(148, 163, 184, 0.5)";
      overlayLabel.textContent = "ACTIVE BOX";
    }
  }

  function updateOverlayBox(marginPx, frameW, frameH, activeSource) {
    const w = frameW || 640;
    const h = frameH || 480;
    const mx = activeSource === "HEAD" ? Math.min(marginPx * 1.4, w / 2 - 20) : Math.min(marginPx, w / 2 - 20);
    const my = activeSource === "HEAD" ? Math.min(marginPx * 1.1, h / 2 - 20) : Math.min(marginPx, h / 2 - 20);

    const pctX = (mx / w) * 100;
    const pctY = (my / h) * 100;
    boundingBoxOverlay.style.left = `${pctX}%`;
    boundingBoxOverlay.style.right = `${pctX}%`;
    boundingBoxOverlay.style.top = `${pctY}%`;
    boundingBoxOverlay.style.bottom = `${pctY}%`;
  }

  function flashClick(clickEvent) {
    if (!clickEvent) return;
    clickToast.textContent = clickEvent === "LEFT_CLICK" ? "LEFT CLICK!" : "RIGHT CLICK!";
    clickToast.className =
      "px-3 py-1.5 rounded-lg font-semibold text-xs uppercase tracking-wider transition-all duration-150 " +
      (clickEvent === "LEFT_CLICK"
        ? "bg-emerald-500 text-slate-950 border border-emerald-300 scale-105"
        : "bg-amber-500 text-slate-950 border border-amber-300 scale-105");

    clearTimeout(toastTimeout);
    toastTimeout = setTimeout(() => {
      clickToast.textContent = "No Click";
      clickToast.className =
        "px-3 py-1.5 rounded-lg bg-slate-800 border border-slate-700 text-slate-400 font-semibold text-xs uppercase tracking-wider transition-all duration-150";
    }, 650);
  }

  function connectWebSocket() {
    const protocol = window.location.protocol === "https:" ? "wss:" : "ws:";
    const wsUrl = `${protocol}//${window.location.host}/ws`;
    ws = new WebSocket(wsUrl);

    ws.onopen = () => {
      wsStatus.textContent = "Connected";
      wsStatus.className = "font-medium text-emerald-400";
      wsDot.className = "w-3 h-3 rounded-full bg-emerald-400 animate-pulse";
    };

    ws.onclose = () => {
      if (stoppedByUser) {
        wsStatus.textContent = "Stopped";
        wsStatus.className = "font-medium text-slate-400";
        wsDot.className = "w-3 h-3 rounded-full bg-slate-500";
        return;
      }
      wsStatus.textContent = "Reconnecting...";
      wsStatus.className = "font-medium text-rose-400";
      wsDot.className = "w-3 h-3 rounded-full bg-rose-500";
      setTimeout(connectWebSocket, 1500);
    };

    ws.onmessage = (event) => {
      const data = JSON.parse(event.data);

      if (data.frame) {
        videoFeed.src = `data:image/jpeg;base64,${data.frame}`;
      }

      fpsValue.textContent = Number(data.fps || 0).toFixed(1);

      if (data.coords) {
        coordsValue.textContent = `(${data.coords.landmark_x}, ${data.coords.landmark_y}) → (${data.coords.screen_x}, ${data.coords.screen_y})`;
      } else {
        coordsValue.textContent = "—";
      }

      updateModeButtons(data.mode);
      updateCursorToggle(data.cursor_enabled);
      updateStateBadge(data.active_source);

      if (data.config) {
        updateOverlayBox(data.config.box_margin, data.frame_width, data.frame_height, data.active_source);
      }

      if (data.click_event) {
        flashClick(data.click_event);
      }
    };
  }

  // Slider listeners
  smoothingSlider.addEventListener("input", (e) => {
    const val = Number(e.target.value);
    smoothingVal.textContent = String(val);
    sendConfig({ smoothing: val });
  });

  marginSlider.addEventListener("input", (e) => {
    const val = Number(e.target.value);
    marginVal.textContent = `${val}px`;
    sendConfig({ box_margin: val });
  });

  pinchSlider.addEventListener("input", (e) => {
    const val = Number(e.target.value);
    pinchVal.textContent = `${val}px`;
    sendConfig({ pinch_threshold: val });
  });

  // Mode buttons
  modeButtons.forEach((btn) => {
    btn.addEventListener("click", () => {
      sendConfig({ mode: btn.dataset.mode });
    });
  });

  function stopApplication() {
    stoppedByUser = true;
    sendConfig({ action: "stop" });
    updateStateBadge("PAUSED");
    wsStatus.textContent = "Stopped";
    wsStatus.className = "font-medium text-slate-400";
    wsDot.className = "w-3 h-3 rounded-full bg-slate-500";
  }

  // Cursor toggle button
  cursorToggleBtn.addEventListener("click", () => {
    sendConfig({ cursor_enabled: !cursorEnabled });
  });

  // Stop app button
  stopServerBtn.addEventListener("click", stopApplication);

  // Keyboard shortcuts
  window.addEventListener("keydown", (e) => {
    if (e.target.tagName === "INPUT") return;
    if (e.key === "1") sendConfig({ mode: "AUTO" });
    else if (e.key === "2") sendConfig({ mode: "FINGER_ONLY" });
    else if (e.key === "3") sendConfig({ mode: "HEAD_ONLY" });
    else if (e.key === "4") sendConfig({ mode: "PAUSED" });
    else if (e.key.toLowerCase() === "m") {
      const nextIdx = (MODES.indexOf(currentMode) + 1) % MODES.length;
      sendConfig({ mode: MODES[nextIdx] });
    } else if (e.code === "Space") {
      e.preventDefault();
      sendConfig({ cursor_enabled: !cursorEnabled });
    } else if (e.key.toLowerCase() === "q" || e.key === "Escape") {
      stopApplication();
    }
  });

  connectWebSocket();
})();
