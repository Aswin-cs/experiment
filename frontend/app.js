(() => {
  const MODES = ["AUTO", "FINGER_ONLY", "HEAD_ONLY", "EYE_ONLY", "BODY_ONLY", "PAUSED"];
  const BG_THEMES = ["#111318", "#161329", "#0E1D17", "#23121B", "#1E1910"];
  let bgThemeIdx = 0;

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
  const clickToastText = document.getElementById("clickToastText");

  const smoothingSlider = document.getElementById("smoothingSlider");
  const smoothingVal = document.getElementById("smoothingVal");
  const marginSlider = document.getElementById("marginSlider");
  const marginVal = document.getElementById("marginVal");
  const pinchSlider = document.getElementById("pinchSlider");
  const pinchVal = document.getElementById("pinchVal");

  const cursorToggleBtn = document.getElementById("cursorToggleBtn");
  const cursorToggleState = document.getElementById("cursorToggleState");
  const stopServerBtn = document.getElementById("stopServerBtn");
  const soundToggleBtn = document.getElementById("soundToggleBtn");
  const soundIcon = document.getElementById("soundIcon");
  const soundLabel = document.getElementById("soundLabel");
  const eyeClosedAlert = document.getElementById("eyeClosedAlert");
  const eyeClosedCount = document.getElementById("eyeClosedCount");
  const resetEyeCountBtn = document.getElementById("resetEyeCountBtn");
  const extraPersonAlert = document.getElementById("extraPersonAlert");
  const personAlertBtn = document.getElementById("personAlertBtn");
  const personAlertState = document.getElementById("personAlertState");
  const skeletonViewBtn = document.getElementById("skeletonViewBtn");
  const skeletonViewState = document.getElementById("skeletonViewState");
  const recordSkeletonBtn = document.getElementById("recordSkeletonBtn");
  const recordSkeletonIcon = document.getElementById("recordSkeletonIcon");
  const recordSkeletonLabel = document.getElementById("recordSkeletonLabel");
  const recordSkeletonBadge = document.getElementById("recordSkeletonBadge");
  const recordingDownloads = document.getElementById("recordingDownloads");
  const downloadMp4Link = document.getElementById("downloadMp4Link");
  const downloadJsonLink = document.getElementById("downloadJsonLink");
  const screenshotDownloadWrap = document.getElementById("screenshotDownloadWrap");
  const downloadScreenshotLink = document.getElementById("downloadScreenshotLink");
  const downloadScreenshotLabel = document.getElementById("downloadScreenshotLabel");
  const helpBtn = document.getElementById("helpBtn");
  const helpModal = document.getElementById("helpModal");
  const closeHelpBtn = document.getElementById("closeHelpBtn");
  const gotItHelpBtn = document.getElementById("gotItHelpBtn");
  const modeButtons = Array.from(document.querySelectorAll(".mode-btn"));

  let ws = null;
  let currentMode = "AUTO";
  let cursorEnabled = true;
  let soundEnabled = true;
  let personAlertEnabled = true;
  let skeletonOnly = false;
  let wasEyesClosed = false;
  let wasExtraPerson = false;
  let audioCtx = null;
  let stoppedByUser = false;
  let toastTimeout = null;
  let eyeAlertTimeout = null;
  let personAlertTimeout = null;

  function unlockAlerts() {
    try {
      const AudioContextClass = window.AudioContext || window.webkitAudioContext;
      if (AudioContextClass && !audioCtx) {
        audioCtx = new AudioContextClass();
      }
      if (audioCtx && audioCtx.state === "suspended") {
        audioCtx.resume();
      }
    } catch (_) {
      // Ignore audio unlock errors
    }
  }

  window.addEventListener("pointerdown", unlockAlerts, { once: true });
  window.addEventListener("keydown", unlockAlerts, { once: true });

  function showEyeClosedIndicator() {
    eyeClosedAlert.classList.remove("hidden");
    clearTimeout(eyeAlertTimeout);
    eyeAlertTimeout = setTimeout(() => {
      eyeClosedAlert.classList.add("hidden");
    }, 1500);
  }

  function playEyeClosedBeep() {
    if (!soundEnabled) return;
    try {
      const AudioContextClass = window.AudioContext || window.webkitAudioContext;
      if (!AudioContextClass) return;
      if (!audioCtx) {
        audioCtx = new AudioContextClass();
      }
      if (audioCtx.state === "suspended") {
        audioCtx.resume();
      }
      const now = audioCtx.currentTime;
      const osc = audioCtx.createOscillator();
      const gain = audioCtx.createGain();
      osc.type = "sine";
      osc.frequency.setValueAtTime(587.33, now);       // D5
      osc.frequency.setValueAtTime(880.0, now + 0.08); // A5
      gain.gain.setValueAtTime(0.14, now);
      gain.gain.exponentialRampToValueAtTime(0.001, now + 0.22);
      osc.connect(gain);
      gain.connect(audioCtx.destination);
      osc.start(now);
      osc.stop(now + 0.23);
    } catch (_) {
      // Ignore audio errors if blocked by browser autoplay policy
    }
  }

  function playExtraPersonBeep() {
    if (!soundEnabled) return;
    try {
      const AudioContextClass = window.AudioContext || window.webkitAudioContext;
      if (!AudioContextClass) return;
      if (!audioCtx) {
        audioCtx = new AudioContextClass();
      }
      if (audioCtx.state === "suspended") {
        audioCtx.resume();
      }
      const now = audioCtx.currentTime;
      const osc = audioCtx.createOscillator();
      const gain = audioCtx.createGain();
      osc.type = "triangle";
      osc.frequency.setValueAtTime(660.0, now);        // E5
      osc.frequency.setValueAtTime(440.0, now + 0.12); // A4 descending warning
      gain.gain.setValueAtTime(0.18, now);
      gain.gain.exponentialRampToValueAtTime(0.001, now + 0.32);
      osc.connect(gain);
      gain.connect(audioCtx.destination);
      osc.start(now);
      osc.stop(now + 0.33);
    } catch (_) {
      // Ignore audio errors
    }
  }

  function showExtraPersonIndicator() {
    extraPersonAlert.classList.remove("hidden");
    clearTimeout(personAlertTimeout);
    personAlertTimeout = setTimeout(() => {
      extraPersonAlert.classList.add("hidden");
    }, 1500);
  }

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
      btn.classList.toggle("bg-m3-primaryContainer", isSelected);
      btn.classList.toggle("text-m3-onPrimaryContainer", isSelected);
      btn.classList.toggle("border-m3-primary", isSelected);
      btn.classList.toggle("bg-m3-containerHigh", !isSelected);
      btn.classList.toggle("border-m3-outline/60", !isSelected);
      btn.classList.toggle("text-m3-onSurface", !isSelected);
    });
  }

  function updateCursorToggle(enabled) {
    cursorEnabled = enabled;
    cursorToggleState.textContent = enabled ? "ON" : "OFF";
    cursorToggleBtn.classList.toggle("bg-m3-secondaryContainer", enabled);
    cursorToggleBtn.classList.toggle("text-m3-onSecondaryContainer", enabled);
    cursorToggleBtn.classList.toggle("bg-m3-containerHigh", !enabled);
    cursorToggleBtn.classList.toggle("text-m3-onSurfaceVariant", !enabled);
  }

  function updateStateBadge(activeSource) {
    stateBadge.textContent = activeSource;
    stateBadge.className = "px-3 py-0.5 rounded-full text-xs font-medium border ";

    if (activeSource === "FINGER") {
      stateBadge.className += "bg-m3-secondaryContainer text-m3-onSecondaryContainer border-m3-secondary/40";
      boundingBoxOverlay.style.borderColor = "rgba(109, 213, 140, 0.9)";
      overlayLabel.textContent = "FINGER BOX";
      overlayLabel.className =
        "absolute -top-7 left-2.5 text-[11px] font-mono font-medium px-2 py-0.5 rounded-md bg-m3-surface/95 text-m3-secondary border border-m3-secondary/40 shadow";
    } else if (activeSource === "HEAD") {
      stateBadge.className += "bg-m3-primaryContainer text-m3-onPrimaryContainer border-m3-primary/40";
      boundingBoxOverlay.style.borderColor = "rgba(168, 199, 250, 0.9)";
      overlayLabel.textContent = "HEAD BOX";
      overlayLabel.className =
        "absolute -top-7 left-2.5 text-[11px] font-mono font-medium px-2 py-0.5 rounded-md bg-m3-surface/95 text-m3-primary border border-m3-primary/40 shadow";
    } else if (activeSource === "EYE") {
      stateBadge.className += "bg-purple-500/20 text-purple-200 border-purple-400/40";
      boundingBoxOverlay.style.borderColor = "rgba(216, 180, 254, 0.9)";
      overlayLabel.textContent = "EYE BOX";
      overlayLabel.className =
        "absolute -top-7 left-2.5 text-[11px] font-mono font-medium px-2 py-0.5 rounded-md bg-m3-surface/95 text-purple-300 border border-purple-400/40 shadow";
    } else if (activeSource === "BODY") {
      stateBadge.className += "bg-teal-500/20 text-teal-200 border-teal-400/40";
      boundingBoxOverlay.style.borderColor = "rgba(94, 234, 212, 0.9)";
      overlayLabel.textContent = "BODY BOX";
      overlayLabel.className =
        "absolute -top-7 left-2.5 text-[11px] font-mono font-medium px-2 py-0.5 rounded-md bg-m3-surface/95 text-teal-300 border border-teal-400/40 shadow";
    } else if (activeSource === "PAUSED") {
      stateBadge.className += "bg-amber-500/20 text-amber-200 border-amber-400/40";
      boundingBoxOverlay.style.borderColor = "rgba(196, 198, 208, 0.45)";
      overlayLabel.textContent = "PAUSED";
    } else {
      stateBadge.className += "bg-m3-containerHigh text-m3-onSurfaceVariant border-m3-outline/50";
      boundingBoxOverlay.style.borderColor = "rgba(196, 198, 208, 0.45)";
      overlayLabel.textContent = "ACTIVE BOX";
    }
  }

  function updateOverlayBox(marginPx, frameW, frameH, activeSource) {
    const w = frameW || 640;
    const h = frameH || 480;
    let mx = Math.min(marginPx, w / 2 - 20);
    let my = Math.min(marginPx, h / 2 - 20);
    if (activeSource === "HEAD") {
      mx = Math.min(marginPx * 1.4, w / 2 - 20);
      my = Math.min(marginPx * 1.1, h / 2 - 20);
    } else if (activeSource === "EYE") {
      mx = Math.min(marginPx * 1.5, w / 2 - 20);
      my = Math.min(marginPx * 1.3, h / 2 - 20);
    }

    const pctX = (mx / w) * 100;
    const pctY = (my / h) * 100;
    boundingBoxOverlay.style.left = `${pctX}%`;
    boundingBoxOverlay.style.right = `${pctX}%`;
    boundingBoxOverlay.style.top = `${pctY}%`;
    boundingBoxOverlay.style.bottom = `${pctY}%`;
  }

  function flashClick(clickEvent) {
    if (!clickEvent) return;
    if (clickEvent === "STOP_APP") {
      stoppedByUser = true;
      updateStateBadge("PAUSED");
      wsStatus.textContent = "Stopped (👌)";
      wsStatus.className = "font-medium text-m3-error";
      wsDot.className = "w-2.5 h-2.5 rounded-full bg-m3-error";
      clickToastText.textContent = "STOPPING APP";
      clickToast.className =
        "h-8 px-3 rounded-lg font-medium uppercase tracking-wider flex items-center gap-1.5 transition-all duration-150 scale-105 bg-m3-errorContainer text-m3-onErrorContainer border border-m3-error";
      return;
    } else if (clickEvent === "LIKE_THEME") {
      bgThemeIdx = (bgThemeIdx + 1) % BG_THEMES.length;
      document.body.style.backgroundColor = BG_THEMES[bgThemeIdx];
      clickToastText.textContent = "LIKE 👍 THEME";
      clickToast.className =
        "h-8 px-3 rounded-lg font-medium uppercase tracking-wider flex items-center gap-1.5 transition-all duration-150 scale-105 bg-m3-primary text-m3-onPrimary border border-m3-primary";
    } else if (clickEvent === "SCREENSHOT") {
      clickToastText.textContent = "SCREENSHOT!";
      clickToast.className =
        "h-8 px-3 rounded-lg font-medium uppercase tracking-wider flex items-center gap-1.5 transition-all duration-150 scale-105 bg-amber-400 text-slate-950 border border-amber-300";
    } else {
      clickToastText.textContent = clickEvent === "LEFT_CLICK" ? "LEFT CLICK!" : "RIGHT CLICK!";
      clickToast.className =
        "h-8 px-3 rounded-lg font-medium uppercase tracking-wider flex items-center gap-1.5 transition-all duration-150 scale-105 " +
        (clickEvent === "LEFT_CLICK"
          ? "bg-m3-secondary text-m3-bg border border-m3-secondary"
          : "bg-m3-primary text-m3-onPrimary border border-m3-primary");
    }

    clearTimeout(toastTimeout);
    toastTimeout = setTimeout(() => {
      clickToastText.textContent = "No Click";
      clickToast.className =
        "h-8 px-3 rounded-lg bg-m3-containerHigh border border-m3-outline/50 text-m3-onSurfaceVariant font-medium uppercase tracking-wider flex items-center gap-1.5 transition-all duration-150";
    }, 850);
  }

  function connectWebSocket() {
    const protocol = window.location.protocol === "https:" ? "wss:" : "ws:";
    const wsUrl = `${protocol}//${window.location.host}/ws`;
    ws = new WebSocket(wsUrl);

    ws.onopen = () => {
      wsStatus.textContent = "Connected";
      wsStatus.className = "font-medium text-m3-secondary";
      wsDot.className = "w-2.5 h-2.5 rounded-full bg-m3-secondary animate-pulse";
    };

    ws.onclose = () => {
      if (stoppedByUser) {
        wsStatus.textContent = "Stopped";
        wsStatus.className = "font-medium text-m3-onSurfaceVariant";
        wsDot.className = "w-2.5 h-2.5 rounded-full bg-m3-outline";
        return;
      }
      wsStatus.textContent = "Reconnecting...";
      wsStatus.className = "font-medium text-m3-error";
      wsDot.className = "w-2.5 h-2.5 rounded-full bg-m3-error";
      setTimeout(connectWebSocket, 1500);
    };

    ws.onmessage = (event) => {
      const data = JSON.parse(event.data);

      if (data.frame) {
        videoFeed.src = `data:image/jpeg;base64,${data.frame}`;
      }

      fpsValue.textContent = Number(data.fps || 0).toFixed(1);
      eyeClosedCount.textContent = String(data.eye_closed_count ?? 0);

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
        if (typeof data.config.person_alert_enabled === "boolean") {
          personAlertEnabled = data.config.person_alert_enabled;
          personAlertState.textContent = personAlertEnabled ? "ON" : "OFF";
          personAlertBtn.classList.toggle("bg-m3-primaryContainer", personAlertEnabled);
          personAlertBtn.classList.toggle("text-m3-onPrimaryContainer", personAlertEnabled);
          personAlertBtn.classList.toggle("bg-m3-containerHigh", !personAlertEnabled);
          personAlertBtn.classList.toggle("text-m3-onSurfaceVariant", !personAlertEnabled);
        }
        if (typeof data.config.skeleton_only === "boolean") {
          skeletonOnly = data.config.skeleton_only;
          skeletonViewState.textContent = skeletonOnly ? "ON" : "OFF";
          skeletonViewBtn.classList.toggle("bg-teal-500/25", skeletonOnly);
          skeletonViewBtn.classList.toggle("border-teal-400", skeletonOnly);
          skeletonViewBtn.classList.toggle("bg-m3-containerHigh", !skeletonOnly);
          skeletonViewBtn.classList.toggle("border-m3-outline/60", !skeletonOnly);
        }
      }

      if (data.click_event) {
        flashClick(data.click_event);
      }

      const eyesClosedNow =
        data.active_source === "EYE" &&
        (Boolean(data.eyes_closed) || data.click_event === "LEFT_CLICK");
      if (eyesClosedNow) {
        showEyeClosedIndicator();
        if (!wasEyesClosed) {
          playEyeClosedBeep();
        }
      }
      wasEyesClosed = Boolean(data.eyes_closed);

      const extraPersonNow = Boolean(data.extra_person_detected);
      if (extraPersonNow) {
        showExtraPersonIndicator();
        if (!wasExtraPerson) {
          playExtraPersonBeep();
        }
      }
      wasExtraPerson = extraPersonNow;

      const isRec = Boolean(data.recording_skeleton);
      recordSkeletonIcon.textContent = isRec ? "stop_circle" : "fiber_manual_record";
      recordSkeletonLabel.textContent = isRec ? "Stop Recording" : "Record Skeleton";
      recordSkeletonBadge.textContent = isRec ? `REC ${data.recorded_frames || 0}f` : "IDLE";
      recordSkeletonBtn.classList.toggle("bg-rose-600/30", isRec);
      recordSkeletonBtn.classList.toggle("border-rose-400", isRec);
      recordSkeletonBtn.classList.toggle("bg-m3-containerHigh", !isRec);
      recordSkeletonBtn.classList.toggle("border-m3-outline/60", !isRec);

      if (!isRec && data.last_recording) {
        downloadMp4Link.href = `/recordings/${encodeURIComponent(data.last_recording.video_file)}`;
        downloadJsonLink.href = `/recordings/${encodeURIComponent(data.last_recording.json_file)}`;
        recordingDownloads.classList.remove("hidden");
      }

      if (data.last_screenshot) {
        downloadScreenshotLink.href = `/screenshots/${encodeURIComponent(data.last_screenshot)}`;
        downloadScreenshotLabel.textContent = `Download ${data.last_screenshot}`;
        screenshotDownloadWrap.classList.remove("hidden");
      }
    };
  }

  function stopApplication() {
    stoppedByUser = true;
    sendConfig({ action: "stop" });
    updateStateBadge("PAUSED");
    wsStatus.textContent = "Stopped";
    wsStatus.className = "font-medium text-m3-onSurfaceVariant";
    wsDot.className = "w-2.5 h-2.5 rounded-full bg-m3-outline";
  }

  function updateSliderTrack(slider) {
    const min = Number(slider.min || 0);
    const max = Number(slider.max || 100);
    const val = Number(slider.value || min);
    const pct = ((val - min) / Math.max(1, max - min)) * 100;
    slider.style.setProperty("--pct", `${pct}%`);
  }

  [smoothingSlider, marginSlider, pinchSlider].forEach(updateSliderTrack);

  smoothingSlider.addEventListener("input", (e) => {
    const val = Number(e.target.value);
    smoothingVal.textContent = String(val);
    updateSliderTrack(e.target);
    sendConfig({ smoothing: val });
  });

  marginSlider.addEventListener("input", (e) => {
    const val = Number(e.target.value);
    marginVal.textContent = `${val}px`;
    updateSliderTrack(e.target);
    sendConfig({ box_margin: val });
  });

  pinchSlider.addEventListener("input", (e) => {
    const val = Number(e.target.value);
    pinchVal.textContent = `${val}px`;
    updateSliderTrack(e.target);
    sendConfig({ pinch_threshold: val });
  });

  modeButtons.forEach((btn) => {
    btn.addEventListener("click", () => {
      sendConfig({ mode: btn.dataset.mode });
    });
  });

  cursorToggleBtn.addEventListener("click", () => {
    sendConfig({ cursor_enabled: !cursorEnabled });
  });

  personAlertBtn.addEventListener("click", () => {
    sendConfig({ person_alert_enabled: !personAlertEnabled });
  });

  skeletonViewBtn.addEventListener("click", () => {
    sendConfig({ skeleton_only: !skeletonOnly });
  });

  recordSkeletonBtn.addEventListener("click", () => {
    sendConfig({ action: "toggle_skeleton_record" });
  });

  soundToggleBtn.addEventListener("click", () => {
    soundEnabled = !soundEnabled;
    unlockAlerts();
    sendConfig({ sound_enabled: soundEnabled });
    soundIcon.textContent = soundEnabled ? "volume_up" : "volume_off";
    soundIcon.className = `material-symbols-rounded text-[16px] ${soundEnabled ? "text-m3-secondary" : "text-m3-onSurfaceVariant"}`;
    soundLabel.textContent = soundEnabled ? "Sound ON" : "Sound OFF";
  });

  stopServerBtn.addEventListener("click", stopApplication);

  resetEyeCountBtn.addEventListener("click", () => {
    sendConfig({ action: "reset_eye_count" });
    eyeClosedCount.textContent = "0";
  });

  function openHelp() {
    helpModal.classList.remove("hidden");
  }

  function closeHelp() {
    helpModal.classList.add("hidden");
  }

  helpBtn.addEventListener("click", openHelp);
  closeHelpBtn.addEventListener("click", closeHelp);
  gotItHelpBtn.addEventListener("click", closeHelp);
  helpModal.addEventListener("click", (e) => {
    if (e.target === helpModal) closeHelp();
  });

  window.addEventListener("keydown", (e) => {
    if (e.target.tagName === "INPUT") return;
    if (!helpModal.classList.contains("hidden")) {
      if (e.key === "Escape" || e.key.toLowerCase() === "h" || e.key === "?") {
        closeHelp();
      }
      return;
    }
    if (e.key === "1") sendConfig({ mode: "AUTO" });
    else if (e.key === "2") sendConfig({ mode: "FINGER_ONLY" });
    else if (e.key === "3") sendConfig({ mode: "HEAD_ONLY" });
    else if (e.key === "4") sendConfig({ mode: "EYE_ONLY" });
    else if (e.key === "5") sendConfig({ mode: "BODY_ONLY" });
    else if (e.key === "6") sendConfig({ mode: "PAUSED" });
    else if (e.key.toLowerCase() === "m") {
      const nextIdx = (MODES.indexOf(currentMode) + 1) % MODES.length;
      sendConfig({ mode: MODES[nextIdx] });
    } else if (e.code === "Space") {
      e.preventDefault();
      sendConfig({ cursor_enabled: !cursorEnabled });
    } else if (e.key.toLowerCase() === "s") {
      sendConfig({ skeleton_only: !skeletonOnly });
    } else if (e.key.toLowerCase() === "h" || e.key === "?") {
      openHelp();
    } else if (e.key.toLowerCase() === "q" || e.key === "Escape") {
      stopApplication();
    }
  });

  connectWebSocket();
})();
