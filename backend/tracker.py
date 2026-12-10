"""Background computer-vision tracker using OpenCV, MediaPipe Holistic, and PyAutoGUI."""

from __future__ import annotations

import os

# Fix Windows Media Foundation error -1072875772 on USB webcams before importing cv2
os.environ.setdefault("OPENCV_VIDEOIO_MSMF_ENABLE_HW_TRANSFORMS", "0")
# Reduce verbose TensorFlow Lite / MediaPipe C++ startup logs
os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "2")
os.environ.setdefault("GLOG_minloglevel", "2")

import base64
import ctypes
import json
import math
import threading
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

import cv2
import mediapipe as mp
import numpy as np
import pyautogui

pyautogui.FAILSAFE = False
pyautogui.PAUSE = 0

VALID_MODES = ("AUTO", "FINGER_ONLY", "HEAD_ONLY", "EYE_ONLY", "BODY_ONLY", "PAUSED")
RECORDINGS_DIR = Path(__file__).resolve().parent.parent / "recordings"
SCREENSHOTS_DIR = Path(__file__).resolve().parent.parent / "screenshots"


@dataclass
class TrackerConfig:
    """Live-tunable parameters controllable from the WebSocket UI."""

    smoothing: int = 5          # 1 (raw/fast) to 15 (very smooth)
    box_margin: int = 50        # 10px to 200px active control margin (smaller = larger box)
    pinch_threshold: int = 30   # 15px to 60px distance between index (8) & thumb (4)
    mouth_threshold: float = 0.035  # Normalized vertical lip distance (13 vs 14)
    blink_threshold: float = 0.19   # Eye Aspect Ratio threshold for deliberate blink click
    mode: str = "AUTO"          # AUTO | FINGER_ONLY | HEAD_ONLY | EYE_ONLY | PAUSED
    cursor_enabled: bool = True
    sound_enabled: bool = True
    person_alert_enabled: bool = True
    skeleton_only: bool = False


class VirtualMouseTracker:
    """Runs MediaPipe Holistic in a background thread and streams frames + telemetry."""

    def __init__(
        self,
        camera_index: int = 0,
        width: int = 640,
        height: int = 480,
        on_stop: Callable[[], None] | None = None,
    ) -> None:
        self.camera_index = camera_index
        self.width = width
        self.height = height
        self.on_stop = on_stop
        self.screen_width, self.screen_height = pyautogui.size()

        self._config = TrackerConfig()
        self._config_lock = threading.Lock()
        self._state_lock = threading.Lock()

        self._running = False
        self._thread: threading.Thread | None = None

        self._prev_x: float | None = None
        self._prev_y: float | None = None
        self._left_cooldown = 0
        self._right_cooldown = 0
        self._screenshot_cooldown = 0
        self._theme_cooldown = 0
        self._peace_frames = 0
        self._thumbs_up_frames = 0
        self._okay_frames = 0
        self._blink_frames = 0
        self._was_eyes_closed = False
        self._eye_closed_count = 0
        self._was_extra_person = False
        self._hotkey_p_down = False
        self._hotkey_q_down = False

        self._record_lock = threading.Lock()
        self._is_recording_skeleton = False
        self._video_writer: cv2.VideoWriter | None = None
        self._recording_base_name: str = ""
        self._recording_start_time: float = 0.0
        self._recorded_frames_json: list[dict[str, Any]] = []
        self._last_recording: dict[str, Any] | None = None
        self._last_screenshot: str | None = None

        self._latest_payload: dict[str, Any] = {
            "fps": 0.0,
            "mode": self._config.mode,
            "active_source": "IDLE",
            "cursor_enabled": self._config.cursor_enabled,
            "camera_available": False,
            "eyes_closed": False,
            "eye_closed_count": 0,
            "extra_person_detected": False,
            "recording_skeleton": False,
            "recorded_frames": 0,
            "last_recording": None,
            "last_screenshot": None,
            "coords": None,
            "click_event": None,
            "config": asdict(self._config),
            "frame": "",
            "frame_width": self.width,
            "frame_height": self.height,
        }

    def start(self) -> None:
        """Start the background tracking thread if not already running."""
        if self._running:
            return
        self._running = True
        self._thread = threading.Thread(target=self._run_loop, name="VisionTracker", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        """Signal the background thread to stop and wait briefly for exit."""
        self._running = False
        if self._thread is not None:
            self._thread.join(timeout=3.0)
            self._thread = None
        self.stop_skeleton_recording()

    def start_skeleton_recording(self) -> None:
        """Begin recording skeleton-only video (.mp4) and landmark mocap (.json)."""
        with self._record_lock:
            if self._is_recording_skeleton:
                return
            RECORDINGS_DIR.mkdir(parents=True, exist_ok=True)
            stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            self._recording_base_name = f"skeleton_{stamp}"
            video_path = RECORDINGS_DIR / f"{self._recording_base_name}.mp4"
            fourcc = cv2.VideoWriter_fourcc(*"mp4v")
            self._video_writer = cv2.VideoWriter(
                str(video_path), fourcc, 20.0, (self.width, self.height)
            )
            self._recording_start_time = time.perf_counter()
            self._recorded_frames_json = []
            self._is_recording_skeleton = True

    def stop_skeleton_recording(self) -> dict[str, Any] | None:
        """Finalize and save the skeleton-only .mp4 and .json mocap files."""
        with self._record_lock:
            if not self._is_recording_skeleton:
                return self._last_recording
            self._is_recording_skeleton = False
            if self._video_writer is not None:
                self._video_writer.release()
                self._video_writer = None

            json_filename = f"{self._recording_base_name}.json"
            video_filename = f"{self._recording_base_name}.mp4"
            json_path = RECORDINGS_DIR / json_filename
            payload = {
                "fps": 20.0,
                "width": self.width,
                "height": self.height,
                "frame_count": len(self._recorded_frames_json),
                "frames": self._recorded_frames_json,
            }
            json_path.write_text(json.dumps(payload), encoding="utf-8")
            self._last_recording = {
                "video_file": video_filename,
                "json_file": json_filename,
                "frame_count": len(self._recorded_frames_json),
            }
            self._recorded_frames_json = []
            return self._last_recording

    def toggle_skeleton_recording(self) -> bool:
        """Toggle skeleton-only recording on/off and return the new active state."""
        with self._record_lock:
            currently_recording = self._is_recording_skeleton
        if currently_recording:
            self.stop_skeleton_recording()
            return False
        self.start_skeleton_recording()
        return True

    def update_config(self, updates: dict[str, Any]) -> dict[str, Any]:
        """Apply partial live config updates from the WebSocket client."""
        with self._config_lock:
            if "smoothing" in updates:
                self._config.smoothing = int(np.clip(int(updates["smoothing"]), 1, 15))
            if "box_margin" in updates:
                self._config.box_margin = int(np.clip(int(updates["box_margin"]), 10, 200))
            if "pinch_threshold" in updates:
                self._config.pinch_threshold = int(np.clip(int(updates["pinch_threshold"]), 15, 60))
            if "mode" in updates and updates["mode"] in VALID_MODES:
                if self._config.mode != updates["mode"]:
                    self._prev_x = None
                    self._prev_y = None
                self._config.mode = updates["mode"]
            if "cursor_enabled" in updates:
                enabled = bool(updates["cursor_enabled"])
                if not enabled:
                    self._prev_x = None
                    self._prev_y = None
                self._config.cursor_enabled = enabled
            if "sound_enabled" in updates:
                self._config.sound_enabled = bool(updates["sound_enabled"])
            if "person_alert_enabled" in updates:
                self._config.person_alert_enabled = bool(updates["person_alert_enabled"])
            if "skeleton_only" in updates:
                self._config.skeleton_only = bool(updates["skeleton_only"])
            return asdict(self._config)

    def reset_eye_closed_count(self) -> None:
        """Reset the eye-closed counter back to zero."""
        with self._state_lock:
            self._eye_closed_count = 0
            self._latest_payload["eye_closed_count"] = 0

    def get_latest_payload(self) -> dict[str, Any]:
        """Return a thread-safe snapshot of the latest frame and telemetry."""
        with self._state_lock:
            return dict(self._latest_payload)

    def _move_cursor_px(
        self,
        px_x: float,
        px_y: float,
        x_min: int,
        y_min: int,
        x_max: int,
        y_max: int,
        smoothing: int,
        cursor_enabled: bool,
    ) -> tuple[int, int]:
        """Map frame pixel coordinates inside the active box to OS screen coordinates."""
        target_x = float(np.interp(px_x, [x_min, x_max], [0, self.screen_width - 1]))
        target_y = float(np.interp(px_y, [y_min, y_max], [0, self.screen_height - 1]))

        if self._prev_x is None or self._prev_y is None:
            smooth_x, smooth_y = target_x, target_y
        else:
            alpha = 1.0 / max(1, smoothing)
            smooth_x = self._prev_x + alpha * (target_x - self._prev_x)
            smooth_y = self._prev_y + alpha * (target_y - self._prev_y)

        smooth_x = float(np.clip(smooth_x, 0, self.screen_width - 1))
        smooth_y = float(np.clip(smooth_y, 0, self.screen_height - 1))
        self._prev_x, self._prev_y = smooth_x, smooth_y

        ix, iy = int(round(smooth_x)), int(round(smooth_y))
        if cursor_enabled:
            pyautogui.moveTo(ix, iy)
        return ix, iy

    def _make_placeholder_frame(self, text: str) -> np.ndarray:
        """Create a dark status frame when no physical webcam is available."""
        frame = np.zeros((self.height, self.width, 3), dtype=np.uint8)
        frame[:] = (24, 24, 32)
        cv2.putText(
            frame,
            text,
            (self.width // 2 - 190, self.height // 2),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.8,
            (180, 190, 210),
            2,
            cv2.LINE_AA,
        )
        return frame

    def _play_eye_alert_sound(self) -> None:
        """Play a short non-blocking Windows alert tone when eyes close in EYE_ONLY mode."""
        if os.name != "nt":
            return

        def _beep() -> None:
            try:
                import winsound

                winsound.Beep(880, 140)
            except Exception:
                pass

        threading.Thread(target=_beep, daemon=True).start()

    def _play_screenshot_sound(self) -> None:
        """Play a short two-note shutter chime when a peace-sign screenshot is taken."""
        if os.name != "nt":
            return

        def _beep() -> None:
            try:
                import winsound

                winsound.Beep(1046, 80)
                winsound.Beep(1318, 100)
            except Exception:
                pass

        threading.Thread(target=_beep, daemon=True).start()

    @staticmethod
    def _is_open_palm(hand_lms) -> bool:
        """Return True when all four main fingers (index, middle, ring, pinky) are extended."""
        return (
            hand_lms[8].y < hand_lms[6].y - 0.02
            and hand_lms[12].y < hand_lms[10].y - 0.02
            and hand_lms[16].y < hand_lms[14].y - 0.02
            and hand_lms[20].y < hand_lms[18].y - 0.02
        )

    @staticmethod
    def _is_okay_sign(hand_lms) -> bool:
        """Return True when middle (12), ring (16), and pinky (20) are extended (paired with index-thumb pinch)."""
        return (
            hand_lms[12].y < hand_lms[10].y - 0.03
            and hand_lms[16].y < hand_lms[14].y - 0.03
            and hand_lms[20].y < hand_lms[18].y - 0.03
        )

    @staticmethod
    def _is_thumbs_up(hand_lms) -> bool:
        """Return True when thumb (4) is raised upward and the other four fingers are folded."""
        thumb_up = (
            hand_lms[4].y < hand_lms[3].y - 0.03
            and hand_lms[4].y < hand_lms[5].y - 0.03
        )
        fingers_folded = (
            hand_lms[8].y > hand_lms[6].y
            and hand_lms[12].y > hand_lms[10].y
            and hand_lms[16].y > hand_lms[14].y
            and hand_lms[20].y > hand_lms[18].y
        )
        return thumb_up and fingers_folded

    @staticmethod
    def _is_peace_sign(hand_lms) -> bool:
        """Return True when index (8) & middle (12) are raised/spread and ring (16) & pinky (20) are folded."""
        index_up = hand_lms[8].y < hand_lms[6].y - 0.03
        middle_up = hand_lms[12].y < hand_lms[10].y - 0.03
        ring_down = hand_lms[16].y > hand_lms[14].y
        pinky_down = hand_lms[20].y > hand_lms[18].y
        v_spread = math.hypot(hand_lms[8].x - hand_lms[12].x, hand_lms[8].y - hand_lms[12].y) > 0.045
        return index_up and middle_up and ring_down and pinky_down and v_spread

    def _take_screenshot(self, sound_enabled: bool) -> str | None:
        """Capture a full-screen screenshot into screenshots/ and return the filename."""
        try:
            SCREENSHOTS_DIR.mkdir(parents=True, exist_ok=True)
            filename = f"screenshot_{datetime.now().strftime('%Y%m%d_%H%M%S')}.png"
            img = pyautogui.screenshot()
            img.save(str(SCREENSHOTS_DIR / filename))
            if sound_enabled:
                self._play_screenshot_sound()
            return filename
        except Exception:
            return None

    def _play_extra_person_sound(self) -> None:
        """Play a distinct two-tone warning sound when another person enters the active box."""
        if os.name != "nt":
            return

        def _beep() -> None:
            try:
                import winsound

                winsound.Beep(660, 120)
                winsound.Beep(440, 180)
            except Exception:
                pass

        threading.Thread(target=_beep, daemon=True).start()

    def _play_screenshot_sound(self) -> None:
        """Play a short two-note shutter chime when a peace-sign screenshot is taken."""
        if os.name != "nt":
            return

        def _beep() -> None:
            try:
                import winsound

                winsound.Beep(1046, 80)
                winsound.Beep(1318, 100)
            except Exception:
                pass

        threading.Thread(target=_beep, daemon=True).start()

    @staticmethod
    def _is_open_palm(hand_lms) -> bool:
        """Return True when all four main fingers (index, middle, ring, pinky) are extended."""
        return (
            hand_lms[8].y < hand_lms[6].y - 0.02
            and hand_lms[12].y < hand_lms[10].y - 0.02
            and hand_lms[16].y < hand_lms[14].y - 0.02
            and hand_lms[20].y < hand_lms[18].y - 0.02
        )

    @staticmethod
    def _is_okay_sign(hand_lms) -> bool:
        """Return True when middle (12), ring (16), and pinky (20) are extended (paired with index-thumb pinch)."""
        return (
            hand_lms[12].y < hand_lms[10].y - 0.03
            and hand_lms[16].y < hand_lms[14].y - 0.03
            and hand_lms[20].y < hand_lms[18].y - 0.03
        )

    @staticmethod
    def _is_thumbs_up(hand_lms) -> bool:
        """Return True when thumb (4) is raised upward and the other four fingers are folded."""
        thumb_up = (
            hand_lms[4].y < hand_lms[3].y - 0.03
            and hand_lms[4].y < hand_lms[5].y - 0.03
        )
        fingers_folded = (
            hand_lms[8].y > hand_lms[6].y
            and hand_lms[12].y > hand_lms[10].y
            and hand_lms[16].y > hand_lms[14].y
            and hand_lms[20].y > hand_lms[18].y
        )
        return thumb_up and fingers_folded

    @staticmethod
    def _is_peace_sign(hand_lms) -> bool:
        """Return True when index (8) & middle (12) are raised/spread and ring (16) & pinky (20) are folded."""
        index_up = hand_lms[8].y < hand_lms[6].y - 0.03
        middle_up = hand_lms[12].y < hand_lms[10].y - 0.03
        ring_down = hand_lms[16].y > hand_lms[14].y
        pinky_down = hand_lms[20].y > hand_lms[18].y
        v_spread = math.hypot(hand_lms[8].x - hand_lms[12].x, hand_lms[8].y - hand_lms[12].y) > 0.045
        return index_up and middle_up and ring_down and pinky_down and v_spread

    def _take_screenshot(self, sound_enabled: bool) -> str | None:
        """Capture a full-screen screenshot into screenshots/ and return the filename."""
        try:
            SCREENSHOTS_DIR.mkdir(parents=True, exist_ok=True)
            filename = f"screenshot_{datetime.now().strftime('%Y%m%d_%H%M%S')}.png"
            img = pyautogui.screenshot()
            img.save(str(SCREENSHOTS_DIR / filename))
            if sound_enabled:
                self._play_screenshot_sound()
            return filename
        except Exception:
            return None

    def _poll_global_hotkeys(self) -> None:
        """Check global Windows hotkeys: Ctrl+Shift+P (toggle cursor) and Ctrl+Shift+Q (stop)."""
        if os.name != "nt":
            return
        user32 = ctypes.windll.user32
        ctrl = (user32.GetAsyncKeyState(0x11) & 0x8000) != 0
        shift = (user32.GetAsyncKeyState(0x10) & 0x8000) != 0
        p_down = ctrl and shift and (user32.GetAsyncKeyState(ord("P")) & 0x8000) != 0
        q_down = ctrl and shift and (user32.GetAsyncKeyState(ord("Q")) & 0x8000) != 0

        if p_down and not self._hotkey_p_down:
            with self._config_lock:
                self._config.cursor_enabled = not self._config.cursor_enabled
                if not self._config.cursor_enabled:
                    self._prev_x = None
                    self._prev_y = None
        self._hotkey_p_down = p_down

        if q_down and not self._hotkey_q_down:
            self._running = False
            if self.on_stop is not None:
                self.on_stop()
        self._hotkey_q_down = q_down

    def _render_skeleton_canvas(
        self,
        fw: int,
        fh: int,
        results: Any,
        mp_holistic: Any,
    ) -> tuple[np.ndarray, dict[str, Any]]:
        """Render a clean black-background skeleton frame + extract landmark data for animation."""
        canvas = np.zeros((fh, fw, 3), dtype=np.uint8)
        frame_data: dict[str, Any] = {
            "t": round(time.perf_counter() - self._recording_start_time, 4),
            "pose": None,
            "left_hand": None,
            "right_hand": None,
            "face_contour": None,
        }
        if results is None:
            return canvas, frame_data

        def _extract(lms) -> list[list[float]]:
            return [[round(lm.x, 5), round(lm.y, 5), round(lm.z, 5)] for lm in lms.landmark]

        if results.pose_landmarks is not None:
            pose_lms = results.pose_landmarks.landmark
            frame_data["pose"] = _extract(results.pose_landmarks)
            for s, e in mp_holistic.POSE_CONNECTIONS:
                p1, p2 = pose_lms[s], pose_lms[e]
                if p1.visibility > 0.45 and p2.visibility > 0.45:
                    cv2.line(
                        canvas,
                        (int(p1.x * fw), int(p1.y * fh)),
                        (int(p2.x * fw), int(p2.y * fh)),
                        (94, 234, 212),
                        2,
                        cv2.LINE_AA,
                    )
            for lm in pose_lms:
                if lm.visibility > 0.45:
                    cv2.circle(canvas, (int(lm.x * fw), int(lm.y * fh)), 4, (255, 255, 255), -1, cv2.LINE_AA)

        for hand_attr, color, key in (
            ("right_hand_landmarks", (109, 213, 140), "right_hand"),
            ("left_hand_landmarks", (250, 199, 168), "left_hand"),
        ):
            hand_obj = getattr(results, hand_attr, None)
            if hand_obj is not None:
                hlms = hand_obj.landmark
                frame_data[key] = _extract(hand_obj)
                for s, e in mp_holistic.HAND_CONNECTIONS:
                    p1, p2 = hlms[s], hlms[e]
                    cv2.line(
                        canvas,
                        (int(p1.x * fw), int(p1.y * fh)),
                        (int(p2.x * fw), int(p2.y * fh)),
                        color,
                        2,
                        cv2.LINE_AA,
                    )
                for lm in hlms:
                    cv2.circle(canvas, (int(lm.x * fw), int(lm.y * fh)), 3, (255, 255, 255), -1, cv2.LINE_AA)

        if results.face_landmarks is not None:
            flms = results.face_landmarks.landmark
            contour_indices = sorted({idx for pair in mp_holistic.FACEMESH_CONTOURS for idx in pair})
            frame_data["face_contour"] = {
                str(idx): [round(flms[idx].x, 5), round(flms[idx].y, 5), round(flms[idx].z, 5)]
                for idx in contour_indices
            }
            for s, e in mp_holistic.FACEMESH_CONTOURS:
                p1, p2 = flms[s], flms[e]
                cv2.line(
                    canvas,
                    (int(p1.x * fw), int(p1.y * fh)),
                    (int(p2.x * fw), int(p2.y * fh)),
                    (180, 160, 255),
                    1,
                    cv2.LINE_AA,
                )

        return canvas, frame_data

    def _run_loop(self) -> None:
        cap = cv2.VideoCapture(self.camera_index)
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, self.width)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, self.height)
        camera_available = cap.isOpened()

        mp_holistic = mp.solutions.holistic
        mp_face_detection = mp.solutions.face_detection
        prev_time = time.perf_counter()

        with (
            mp_holistic.Holistic(
                min_detection_confidence=0.6,
                min_tracking_confidence=0.6,
                model_complexity=1,
                refine_face_landmarks=True,
            ) as holistic,
            mp_face_detection.FaceDetection(
                model_selection=0,
                min_detection_confidence=0.6,
            ) as face_detector,
        ):
            while self._running:
                self._poll_global_hotkeys()
                if not self._running:
                    break
                with self._config_lock:
                    cfg = TrackerConfig(**asdict(self._config))

                if self._left_cooldown > 0:
                    self._left_cooldown -= 1
                if self._right_cooldown > 0:
                    self._right_cooldown -= 1
                if self._screenshot_cooldown > 0:
                    self._screenshot_cooldown -= 1
                if self._theme_cooldown > 0:
                    self._theme_cooldown -= 1

                if camera_available:
                    ret, raw_frame = cap.read()
                    if not ret:
                        camera_available = False
                        frame = self._make_placeholder_frame("Camera stream interrupted")
                        results = None
                    else:
                        frame = cv2.flip(raw_frame, 1)
                        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                        rgb.flags.writeable = False
                        results = holistic.process(rgb)
                        face_det_results = face_detector.process(rgb) if cfg.person_alert_enabled else None
                        rgb.flags.writeable = True
                else:
                    frame = self._make_placeholder_frame("No Webcam Detected (Standby)")
                    results = None
                    face_det_results = None
                    time.sleep(0.05)

                fh, fw = frame.shape[:2]
                active_source = "IDLE"
                click_event: str | None = None
                coords: dict[str, int] | None = None
                eyes_closed = False
                extra_person_detected = False

                if cfg.person_alert_enabled and face_det_results and face_det_results.detections:
                    box_x_min = min(cfg.box_margin, fw // 2 - 20)
                    box_y_min = min(cfg.box_margin, fh // 2 - 20)
                    box_x_max = fw - box_x_min
                    box_y_max = fh - box_y_min
                    faces_in_box = []
                    for det in face_det_results.detections:
                        bbox = det.location_data.relative_bounding_box
                        cx = int((bbox.xmin + bbox.width * 0.5) * fw)
                        cy = int((bbox.ymin + bbox.height * 0.5) * fh)
                        if box_x_min <= cx <= box_x_max and box_y_min <= cy <= box_y_max:
                            faces_in_box.append((
                                int(bbox.xmin * fw),
                                int(bbox.ymin * fh),
                                int((bbox.xmin + bbox.width) * fw),
                                int((bbox.ymin + bbox.height) * fh),
                            ))
                    if len(faces_in_box) > 1:
                        extra_person_detected = True
                        for x1, y1, x2, y2 in faces_in_box[1:]:
                            cv2.rectangle(frame, (x1, y1), (x2, y2), (0, 80, 255), 2)
                        if not self._was_extra_person and cfg.sound_enabled:
                            self._play_extra_person_sound()
                self._was_extra_person = extra_person_detected

                has_right_hand = results is not None and results.right_hand_landmarks is not None
                has_face = results is not None and results.face_landmarks is not None
                has_pose = results is not None and results.pose_landmarks is not None

                use_finger = False
                use_head = False
                use_eye = False
                use_body = False

                if cfg.mode == "PAUSED":
                    active_source = "PAUSED"
                elif cfg.mode == "AUTO":
                    if has_right_hand:
                        use_finger = True
                        active_source = "FINGER"
                    elif has_face:
                        use_head = True
                        active_source = "HEAD"
                elif cfg.mode == "FINGER_ONLY":
                    if has_right_hand:
                        use_finger = True
                        active_source = "FINGER"
                elif cfg.mode == "HEAD_ONLY":
                    if has_face:
                        use_head = True
                        active_source = "HEAD"
                elif cfg.mode == "EYE_ONLY":
                    if has_face and len(results.face_landmarks.landmark) > 473:
                        use_eye = True
                        active_source = "EYE"
                elif cfg.mode == "BODY_ONLY":
                    if has_pose:
                        use_body = True
                        active_source = "BODY"

                if use_finger and results is not None:
                    x_min = min(cfg.box_margin, fw // 2 - 20)
                    y_min = min(cfg.box_margin, fh // 2 - 20)
                    x_max = fw - x_min
                    y_max = fh - y_min

                    hand_lms = results.right_hand_landmarks.landmark
                    idx_lm = hand_lms[8]
                    thm_lm = hand_lms[4]

                    ix, iy = int(idx_lm.x * fw), int(idx_lm.y * fh)
                    tx, ty = int(thm_lm.x * fw), int(thm_lm.y * fh)

                    cv2.circle(frame, (ix, iy), 8, (0, 255, 255), -1, cv2.LINE_AA)
                    cv2.circle(frame, (tx, ty), 7, (255, 0, 255), -1, cv2.LINE_AA)
                    cv2.line(frame, (ix, iy), (tx, ty), (0, 255, 255), 2)

                    pinch_px = math.hypot(ix - tx, iy - ty)
                    if pinch_px >= cfg.pinch_threshold and self._is_open_palm(hand_lms):
                        active_source = "PAUSED"
                        self._prev_x = None
                        self._prev_y = None
                        self._peace_frames = 0
                        cv2.putText(
                            frame,
                            "OPEN PALM: PAUSED",
                            (16, 36),
                            cv2.FONT_HERSHEY_SIMPLEX,
                            0.75,
                            (0, 191, 255),
                            2,
                            cv2.LINE_AA,
                        )
                    else:
                        sx, sy = self._move_cursor_px(
                            ix, iy, x_min, y_min, x_max, y_max, cfg.smoothing, cfg.cursor_enabled
                        )
                        coords = {"landmark_x": ix, "landmark_y": iy, "screen_x": sx, "screen_y": sy}

                        if pinch_px < cfg.pinch_threshold and self._is_okay_sign(hand_lms):
                            self._okay_frames += 1
                            cv2.putText(
                                frame,
                                f"OKAY SIGN: STOPPING ({self._okay_frames}/10)",
                                (16, 36),
                                cv2.FONT_HERSHEY_SIMPLEX,
                                0.75,
                                (0, 80, 255),
                                2,
                                cv2.LINE_AA,
                            )
                            if self._okay_frames >= 10:
                                click_event = "STOP_APP"
                                self._running = False
                                if self.on_stop is not None:
                                    self.on_stop()
                        else:
                            self._okay_frames = 0
                            if pinch_px < cfg.pinch_threshold and self._left_cooldown == 0:
                                if cfg.cursor_enabled:
                                    pyautogui.click(button="left")
                                self._left_cooldown = 15
                                click_event = "LEFT_CLICK"

                        if pinch_px >= cfg.pinch_threshold and self._is_peace_sign(hand_lms):
                            self._peace_frames += 1
                            if self._peace_frames == 3 and self._screenshot_cooldown == 0:
                                saved_name = self._take_screenshot(cfg.sound_enabled)
                                if saved_name:
                                    self._last_screenshot = saved_name
                                    click_event = "SCREENSHOT"
                                self._screenshot_cooldown = 45
                        else:
                            self._peace_frames = 0

                        if pinch_px >= cfg.pinch_threshold and self._is_thumbs_up(hand_lms):
                            self._thumbs_up_frames += 1
                            if self._thumbs_up_frames == 3 and self._theme_cooldown == 0:
                                click_event = "LIKE_THEME"
                                self._theme_cooldown = 30
                        else:
                            self._thumbs_up_frames = 0

                elif use_head and results is not None:
                    # Tighter central box for comfortable neck movement
                    head_margin_x = min(int(cfg.box_margin * 1.4), fw // 2 - 20)
                    head_margin_y = min(int(cfg.box_margin * 1.1), fh // 2 - 20)
                    x_min, y_min = head_margin_x, head_margin_y
                    x_max, y_max = fw - x_min, fh - y_min

                    face_lms = results.face_landmarks.landmark
                    nose = face_lms[1]
                    upper_lip = face_lms[13]
                    lower_lip = face_lms[14]

                    nx, ny = int(nose.x * fw), int(nose.y * fh)
                    ux, uy = int(upper_lip.x * fw), int(upper_lip.y * fh)
                    lx, ly = int(lower_lip.x * fw), int(lower_lip.y * fh)

                    cv2.circle(frame, (nx, ny), 8, (255, 191, 0), -1, cv2.LINE_AA)
                    cv2.line(frame, (ux, uy), (lx, ly), (255, 0, 255), 2)

                    sx, sy = self._move_cursor_px(
                        nx, ny, x_min, y_min, x_max, y_max, cfg.smoothing, cfg.cursor_enabled
                    )
                    coords = {"landmark_x": nx, "landmark_y": ny, "screen_x": sx, "screen_y": sy}

                    mouth_open = abs(lower_lip.y - upper_lip.y)
                    if mouth_open > cfg.mouth_threshold and self._right_cooldown == 0:
                        if cfg.cursor_enabled:
                            pyautogui.click(button="right")
                        self._right_cooldown = 20
                        click_event = "RIGHT_CLICK"

                elif use_eye and results is not None:
                    eye_margin_x = min(int(cfg.box_margin * 1.5), fw // 2 - 20)
                    eye_margin_y = min(int(cfg.box_margin * 1.3), fh // 2 - 20)
                    x_min, y_min = eye_margin_x, eye_margin_y
                    x_max, y_max = fw - x_min, fh - y_min

                    face_lms = results.face_landmarks.landmark
                    r_iris = face_lms[468]
                    l_iris = face_lms[473]

                    rx, ry = int(r_iris.x * fw), int(r_iris.y * fh)
                    lx, ly = int(l_iris.x * fw), int(l_iris.y * fh)
                    ex, ey = (rx + lx) // 2, (ry + ly) // 2

                    cv2.circle(frame, (rx, ry), 5, (255, 188, 208), -1, cv2.LINE_AA)
                    cv2.circle(frame, (lx, ly), 5, (255, 188, 208), -1, cv2.LINE_AA)
                    cv2.circle(frame, (ex, ey), 4, (0, 255, 255), -1, cv2.LINE_AA)

                    sx, sy = self._move_cursor_px(
                        ex, ey, x_min, y_min, x_max, y_max, cfg.smoothing, cfg.cursor_enabled
                    )
                    coords = {"landmark_x": ex, "landmark_y": ey, "screen_x": sx, "screen_y": sy}

                    left_ear = abs(face_lms[386].y - face_lms[374].y) / max(
                        1e-5, abs(face_lms[263].x - face_lms[362].x)
                    )
                    right_ear = abs(face_lms[159].y - face_lms[145].y) / max(
                        1e-5, abs(face_lms[133].x - face_lms[33].x)
                    )
                    avg_ear = (left_ear + right_ear) * 0.5

                    if avg_ear < cfg.blink_threshold:
                        eyes_closed = True
                        if not self._was_eyes_closed:
                            self._eye_closed_count += 1
                            if cfg.sound_enabled:
                                self._play_eye_alert_sound()
                        self._blink_frames += 1
                        if self._blink_frames == 2 and self._left_cooldown == 0:
                            if cfg.cursor_enabled:
                                pyautogui.click(button="left")
                            self._left_cooldown = 18
                            click_event = "LEFT_CLICK"
                    else:
                        self._blink_frames = 0
                    self._was_eyes_closed = eyes_closed

                    mouth_open = abs(face_lms[14].y - face_lms[13].y)
                    if mouth_open > cfg.mouth_threshold and self._right_cooldown == 0:
                        if cfg.cursor_enabled:
                            pyautogui.click(button="right")
                        self._right_cooldown = 20
                        click_event = "RIGHT_CLICK"
                elif use_body and results is not None:
                    self._blink_frames = 0
                    self._was_eyes_closed = False

                    x_min = min(cfg.box_margin, fw // 2 - 20)
                    y_min = min(cfg.box_margin, fh // 2 - 20)
                    x_max = fw - x_min
                    y_max = fh - y_min

                    pose_lms = results.pose_landmarks.landmark
                    # Draw full-body skeleton connections
                    for start_idx, end_idx in mp_holistic.POSE_CONNECTIONS:
                        p1 = pose_lms[start_idx]
                        p2 = pose_lms[end_idx]
                        if p1.visibility > 0.45 and p2.visibility > 0.45:
                            pt1 = (int(p1.x * fw), int(p1.y * fh))
                            pt2 = (int(p2.x * fw), int(p2.y * fh))
                            cv2.line(frame, pt1, pt2, (94, 234, 212), 2, cv2.LINE_AA)
                    for lm in pose_lms:
                        if lm.visibility > 0.45:
                            cv2.circle(
                                frame,
                                (int(lm.x * fw), int(lm.y * fh)),
                                4,
                                (255, 255, 255),
                                -1,
                                cv2.LINE_AA,
                            )

                    # Track Right Wrist (16) for cursor control, falling back to Nose (0)
                    r_wrist = pose_lms[16]
                    pointer_lm = r_wrist if r_wrist.visibility > 0.45 else pose_lms[0]
                    bx, by = int(pointer_lm.x * fw), int(pointer_lm.y * fh)
                    cv2.circle(frame, (bx, by), 9, (0, 255, 255), -1, cv2.LINE_AA)

                    sx, sy = self._move_cursor_px(
                        bx, by, x_min, y_min, x_max, y_max, cfg.smoothing, cfg.cursor_enabled
                    )
                    coords = {"landmark_x": bx, "landmark_y": by, "screen_x": sx, "screen_y": sy}

                    # Raise Left Wrist (15) above Left Shoulder (11) -> Left Click
                    l_wrist = pose_lms[15]
                    l_shoulder = pose_lms[11]
                    if (
                        l_wrist.visibility > 0.5
                        and l_shoulder.visibility > 0.5
                        and l_wrist.y < l_shoulder.y - 0.05
                        and self._left_cooldown == 0
                    ):
                        if cfg.cursor_enabled:
                            pyautogui.click(button="left")
                        self._left_cooldown = 18
                        click_event = "LEFT_CLICK"

                    # Mouth Open (13 vs 14) -> Right Click when face is visible
                    if has_face and self._right_cooldown == 0:
                        face_lms = results.face_landmarks.landmark
                        if abs(face_lms[14].y - face_lms[13].y) > cfg.mouth_threshold:
                            if cfg.cursor_enabled:
                                pyautogui.click(button="right")
                            self._right_cooldown = 20
                            click_event = "RIGHT_CLICK"
                else:
                    self._blink_frames = 0
                    self._was_eyes_closed = False

                skel_canvas: np.ndarray | None = None
                with self._record_lock:
                    is_rec = self._is_recording_skeleton
                    if is_rec and self._video_writer is not None:
                        skel_canvas, skel_json = self._render_skeleton_canvas(fw, fh, results, mp_holistic)
                        self._video_writer.write(skel_canvas)
                        self._recorded_frames_json.append(skel_json)
                    rec_frames = len(self._recorded_frames_json)
                    last_rec = self._last_recording

                if cfg.skeleton_only:
                    if skel_canvas is None:
                        skel_canvas, _ = self._render_skeleton_canvas(fw, fh, results, mp_holistic)
                    display_frame = skel_canvas
                else:
                    display_frame = frame

                ok, buffer = cv2.imencode(".jpg", display_frame, [cv2.IMWRITE_JPEG_QUALITY, 75])
                frame_b64 = base64.b64encode(buffer).decode("ascii") if ok else ""

                now = time.perf_counter()
                dt = now - prev_time
                prev_time = now
                fps = round(1.0 / dt, 1) if dt > 0 else 0.0

                with self._state_lock:
                    self._latest_payload = {
                        "fps": fps,
                        "mode": cfg.mode,
                        "active_source": active_source,
                        "cursor_enabled": cfg.cursor_enabled,
                        "camera_available": camera_available,
                        "eyes_closed": eyes_closed,
                        "eye_closed_count": self._eye_closed_count,
                        "extra_person_detected": extra_person_detected,
                        "recording_skeleton": is_rec,
                        "recorded_frames": rec_frames,
                        "last_recording": last_rec,
                        "last_screenshot": self._last_screenshot,
                        "coords": coords,
                        "click_event": click_event,
                        "config": asdict(cfg),
                        "frame": frame_b64,
                        "frame_width": fw,
                        "frame_height": fh,
                    }

        if camera_available:
            cap.release()
