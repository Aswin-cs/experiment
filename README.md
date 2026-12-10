# AI Virtual Mouse

A real-time, camera-based AI Virtual Mouse combining **finger tracking**, **head tracking**, and **eye (iris) tracking** using **OpenCV** and **MediaPipe Holistic** (`refine_face_landmarks=True`), paired with a **FastAPI + WebSocket** backend and a **Material Design 3** dark-mode web dashboard.

---

## Features

- **6 Tracking Modes**
  - **AUTO (Default):** Priority 1 tracks your right-hand Index Finger Tip (`8`) and Thumb Pinch (`4`) for Left Click (plus Open Palm `🖐️` to pause, Peace sign `✌️` for Screenshot, Thumbs Up `👍` to cycle UI background color, and Okay sign `👌` to stop the app); automatically falls back to Head Tracking when your hand leaves the frame.
  - **FINGER_ONLY:** Tracks Index Finger Tip (`8`) inside the active box; pinch Index (`8`) + Thumb (`4`) to Left Click, hold Open Palm (`🖐️`) to pause cursor control, show a Peace sign (`✌️`) to capture a full-screen screenshot into `screenshots/`, show a Thumbs Up (`👍`) to change the dashboard background color, or hold an Okay sign (`👌`) to stop the project.
  - **HEAD_ONLY:** Tracks Nose Tip (`1`) inside a tighter central box; open mouth (`13` vs `14`) to Right Click.
  - **EYE_ONLY:** Tracks iris centers (`468` & `473`); deliberate blink triggers Left Click, mouth open triggers Right Click, and includes an **Eyes Closed** counter + reset button.
  - **BODY_ONLY:** Full-body pose skeleton tracking (`33` landmarks) using your Right Wrist (`16`, or Nose `0` fallback) to move the cursor, raising your Left Hand above your Left Shoulder (`15` above `11`) to Left Click, and opening your mouth to Right Click.
  - **PAUSED:** Freezes OS cursor movement while keeping the camera preview active.
- **Material 3 Web Dashboard (`frontend/`)**
  - Live mirrored webcam viewport with dynamic active bounding box overlay and state badges.
  - Real-time WebSocket tuning sliders: **Cursor Smoothing** (`1`–`15`), **Active Box Margin** (`10px`–`200px`), and **Pinch Click Threshold** (`15px`–`60px`).
  - **Skeleton-Only View (`S`):** Toggle the live viewport between the webcam feed and a black-background skeleton/points-only view (Pose, Hands, and Face Contours).
  - **Skeleton-Only Recording (`.mp4` + `.json`):** Records a black-background skeleton-only video (Pose, Left/Right Hands, Face Contours) alongside timestamped 3D mocap landmark JSON in `recordings/`, with direct **MP4** and **Mocap JSON** download buttons for animation and video editing.
  - **Sound Alerts** (`Sound ON/OFF`) with distinct tones for **Eyes Closed** and **Multi-Person Alert** (when another person enters the active field).
  - Built-in **Help** guide (`H` or `?`) and live telemetry bar (FPS, landmark/screen coordinates, WebSocket status, click flash, and Eyes Closed count).
- **Global Windows Hotkeys**
  - `Ctrl + Shift + P` — Pause / resume OS cursor control from any app.
  - `Ctrl + Shift + Q` — Stop the tracker and shut down the server.

---

## Project Structure

```text
.
├── backend/
│   ├── __init__.py
│   ├── server.py        # FastAPI app, static file serving, and /ws WebSocket endpoint
│   └── tracker.py       # Background OpenCV + MediaPipe Holistic/FaceDetection + PyAutoGUI
├── frontend/
│   ├── index.html       # Material Design 3 dark-mode control dashboard (Tailwind CDN)
│   └── app.js           # WebSocket client, live sliders, overlay, audio alerts, shortcuts
├── config.py            # Tunable constants for standalone OpenCV mode
├── controller.py        # PyAutoGUI cursor mapper, smoothing, drag-and-drop, scroll
├── main.py              # Standalone OpenCV HUD application (alternative to web UI)
├── recordings/          # Exported skeleton-only .mp4 videos and .json mocap files
├── requirements.txt     # Pinned Python dependencies
└── .gitignore
```

---

## Setup & Run (Python 3.10–3.12)

### 1. Create Virtual Environment & Install Dependencies
```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

### 2. Start the Web Dashboard (Recommended)
Run from your interactive Windows terminal so `pyautogui` can control your desktop cursor:
```powershell
.\.venv\Scripts\python.exe -m uvicorn backend.server:app --port 8000
```
Then open **http://127.0.0.1:8000** in your browser.

### 3. Or Run Standalone OpenCV Mode
```powershell
.\.venv\Scripts\python.exe main.py
```
- Press `M` to cycle modes (`AUTO` → `FINGER_ONLY` → `HEAD_ONLY` → `PAUSED`).
- Press `Q` to quit.

---

## Dashboard Keyboard Shortcuts

| Shortcut | Action |
| :--- | :--- |
| `1` – `6` | Switch directly to `AUTO`, `FINGER`, `HEAD`, `EYE`, `BODY`, or `PAUSED` |
| `M` | Cycle through tracking modes |
| `Space` | Toggle OS Cursor Control ON / OFF |
| `S` | Toggle Skeleton-Only View ON / OFF |
| `H` or `?` | Open the Help dialog |
| `Q` or `Esc` | Stop the tracker & server (or close Help dialog) |
| `Ctrl + Shift + P` | Global pause / resume cursor control |
| `Ctrl + Shift + Q` | Global stop application |

---

## Troubleshooting

- **Windows USB Webcam Error (`-1072875772`):** Both `backend/tracker.py` and `main.py` automatically set `OPENCV_VIDEOIO_MSMF_ENABLE_HW_TRANSFORMS=0` before importing `cv2` to avoid Media Foundation hardware-transform issues on USB webcams.
- **No Sound in Browser:** Click anywhere on the dashboard once to unlock the browser's Web Audio API. Windows `winsound` tones also play directly from the Python backend when `Sound ON` is active.
