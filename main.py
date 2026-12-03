"""Real-time AI Virtual Mouse combining finger tracking, head tracking, and facial gestures."""

from __future__ import annotations

import os

# Fix Windows Media Foundation error -1072875772 on USB webcams before importing cv2
os.environ.setdefault("OPENCV_VIDEOIO_MSMF_ENABLE_HW_TRANSFORMS", "0")
# Reduce verbose TensorFlow Lite / MediaPipe C++ startup logs
os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "2")
os.environ.setdefault("GLOG_minloglevel", "2")

import math
import time

import cv2
import mediapipe as mp

import config
from controller import CursorController


def normalized_distance(p1, p2) -> float:
    """Compute 2D Euclidean distance between two MediaPipe normalized landmarks."""
    return math.hypot(p1.x - p2.x, p1.y - p2.y)


def draw_active_box(
    frame,
    box: tuple[float, float, float, float],
    color: tuple[int, int, int],
    label: str,
) -> None:
    """Draw the active normalized bounding box and its label onto the frame."""
    h, w, _ = frame.shape
    x1 = int(box[0] * w)
    y1 = int(box[1] * h)
    x2 = int(box[2] * w)
    y2 = int(box[3] * h)

    cv2.rectangle(frame, (x1, y1), (x2, y2), color, 2)
    cv2.putText(
        frame,
        label,
        (x1 + 8, max(24, y1 - 8)),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.55,
        color,
        2,
        cv2.LINE_AA,
    )


def draw_landmark_dot(
    frame,
    landmark,
    color: tuple[int, int, int],
    radius: int = 7,
) -> tuple[int, int]:
    """Draw a filled circle at a normalized landmark and return its pixel coordinates."""
    h, w, _ = frame.shape
    cx, cy = int(landmark.x * w), int(landmark.y * h)
    cv2.circle(frame, (cx, cy), radius, color, -1, cv2.LINE_AA)
    cv2.circle(frame, (cx, cy), radius + 3, config.COLOR_TEXT, 1, cv2.LINE_AA)
    return cx, cy


def draw_hud(
    frame,
    mode: str,
    active_source: str,
    fps: float,
    flash_text: str,
    flash_timer: int,
) -> None:
    """Render the top HUD bar (mode, active source, FPS, controls) and click flash text."""
    h, w, _ = frame.shape

    # Semi-transparent top status bar
    overlay = frame.copy()
    cv2.rectangle(overlay, (0, 0), (w, 48), config.COLOR_HUD_BG, -1)
    cv2.addWeighted(overlay, 0.72, frame, 0.28, 0, frame)

    mode_display = f"MODE: {mode}"
    if mode == "AUTO":
        mode_display += f" [{active_source}]"

    cv2.putText(
        frame,
        mode_display,
        (16, 31),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.7,
        config.COLOR_TEXT,
        2,
        cv2.LINE_AA,
    )

    cv2.putText(
        frame,
        f"FPS: {fps:04.1f}",
        (w - 140, 31),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.7,
        config.COLOR_FINGER_BOX,
        2,
        cv2.LINE_AA,
    )

    cv2.putText(
        frame,
        "M: Cycle Mode  |  Q: Quit",
        (w // 2 - 140, 31),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.55,
        (200, 200, 200),
        1,
        cv2.LINE_AA,
    )

    if flash_timer > 0 and flash_text:
        text_size, _ = cv2.getTextSize(flash_text, cv2.FONT_HERSHEY_SIMPLEX, 1.1, 3)
        tx = (w - text_size[0]) // 2
        ty = h - 40
        cv2.putText(
            frame,
            flash_text,
            (tx, ty),
            cv2.FONT_HERSHEY_SIMPLEX,
            1.1,
            config.COLOR_CLICK_FLASH,
            3,
            cv2.LINE_AA,
        )


def main() -> None:
    """Run the real-time AI Virtual Mouse webcam loop."""
    cap = cv2.VideoCapture(config.CAMERA_INDEX)
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, config.FRAME_WIDTH)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, config.FRAME_HEIGHT)

    if not cap.isOpened():
        raise RuntimeError(f"Could not open camera at index {config.CAMERA_INDEX}.")

    controller = CursorController()
    mp_holistic = mp.solutions.holistic

    finger_box = (
        config.FINGER_BOX_X_MIN,
        config.FINGER_BOX_Y_MIN,
        config.FINGER_BOX_X_MAX,
        config.FINGER_BOX_Y_MAX,
    )
    head_box = (
        config.HEAD_BOX_X_MIN,
        config.HEAD_BOX_Y_MIN,
        config.HEAD_BOX_X_MAX,
        config.HEAD_BOX_Y_MAX,
    )

    mode_idx = config.MODES.index(config.DEFAULT_MODE)
    pinch_frames = 0
    flash_text = ""
    flash_timer = 0
    prev_time = time.perf_counter()

    with mp_holistic.Holistic(
        min_detection_confidence=config.MIN_DETECTION_CONFIDENCE,
        min_tracking_confidence=config.MIN_TRACKING_CONFIDENCE,
        model_complexity=config.MODEL_COMPLEXITY,
        refine_face_landmarks=config.REFINE_FACE_LANDMARKS,
    ) as holistic:
        while True:
            ret, frame = cap.read()
            if not ret:
                break

            # Mirror frame for intuitive cursor control
            frame = cv2.flip(frame, 1)
            rgb_frame = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            rgb_frame.flags.writeable = False
            results = holistic.process(rgb_frame)
            rgb_frame.flags.writeable = True

            controller.step_cooldowns()
            if flash_timer > 0:
                flash_timer -= 1

            mode = config.MODES[mode_idx]
            active_source = "IDLE"

            has_right_hand = results.right_hand_landmarks is not None
            has_face = results.face_landmarks is not None

            use_finger = False
            use_head = False

            if mode == "AUTO":
                if has_right_hand:
                    use_finger = True
                    active_source = "FINGER"
                elif has_face:
                    use_head = True
                    active_source = "HEAD"
            elif mode == "FINGER_ONLY":
                if has_right_hand:
                    use_finger = True
                    active_source = "FINGER"
            elif mode == "HEAD_ONLY":
                if has_face:
                    use_head = True
                    active_source = "HEAD"
            elif mode == "PAUSED":
                active_source = "PAUSED"
                draw_active_box(frame, finger_box, config.COLOR_PAUSED_BOX, "PAUSED")

            if use_finger:
                draw_active_box(frame, finger_box, config.COLOR_FINGER_BOX, "FINGER CONTROL")
                hand_lms = results.right_hand_landmarks.landmark
                index_tip = hand_lms[8]
                thumb_tip = hand_lms[4]

                ix_px, iy_px = draw_landmark_dot(frame, index_tip, config.COLOR_KEYPOINT_PRIMARY)
                tx_px, ty_px = draw_landmark_dot(frame, thumb_tip, config.COLOR_KEYPOINT_SECONDARY)
                cv2.line(frame, (ix_px, iy_px), (tx_px, ty_px), config.COLOR_KEYPOINT_PRIMARY, 2)

                controller.move_cursor(index_tip.x, index_tip.y, finger_box)

                pinch_dist = normalized_distance(index_tip, thumb_tip)
                if pinch_dist < config.PINCH_THRESHOLD:
                    pinch_frames += 1
                    if pinch_frames == 1:
                        if controller.left_click():
                            flash_text = "LEFT CLICK!"
                            flash_timer = config.FEEDBACK_FLASH_FRAMES
                    elif pinch_frames >= config.DRAG_HOLD_FRAMES and not controller.is_dragging:
                        if controller.start_drag():
                            flash_text = "DRAG START"
                            flash_timer = config.FEEDBACK_FLASH_FRAMES
                else:
                    if controller.is_dragging:
                        controller.end_drag()
                        flash_text = "DRAG END"
                        flash_timer = config.FEEDBACK_FLASH_FRAMES
                    pinch_frames = 0

            elif use_head:
                pinch_frames = 0
                draw_active_box(frame, head_box, config.COLOR_HEAD_BOX, "HEAD CONTROL")
                face_lms = results.face_landmarks.landmark
                nose_tip = face_lms[1]
                upper_lip = face_lms[13]
                lower_lip = face_lms[14]

                draw_landmark_dot(frame, nose_tip, config.COLOR_KEYPOINT_PRIMARY, radius=8)
                ux_px, uy_px = draw_landmark_dot(
                    frame, upper_lip, config.COLOR_KEYPOINT_SECONDARY, radius=4
                )
                lx_px, ly_px = draw_landmark_dot(
                    frame, lower_lip, config.COLOR_KEYPOINT_SECONDARY, radius=4
                )
                cv2.line(frame, (ux_px, uy_px), (lx_px, ly_px), config.COLOR_KEYPOINT_SECONDARY, 2)

                controller.move_cursor(nose_tip.x, nose_tip.y, head_box)

                mouth_open_dist = abs(lower_lip.y - upper_lip.y)
                if mouth_open_dist > config.MOUTH_OPEN_THRESHOLD:
                    if controller.right_click():
                        flash_text = "RIGHT CLICK!"
                        flash_timer = config.FEEDBACK_FLASH_FRAMES

            else:
                pinch_frames = 0
                if mode == "FINGER_ONLY":
                    draw_active_box(frame, finger_box, config.COLOR_FINGER_BOX, "FINGER (NO HAND)")
                elif mode == "HEAD_ONLY":
                    draw_active_box(frame, head_box, config.COLOR_HEAD_BOX, "HEAD (NO FACE)")

            now = time.perf_counter()
            dt = now - prev_time
            prev_time = now
            fps = 1.0 / dt if dt > 0 else 0.0

            draw_hud(frame, mode, active_source, fps, flash_text, flash_timer)
            cv2.imshow("AI Virtual Mouse", frame)

            key = cv2.waitKey(1) & 0xFF
            if key == ord("q") or key == ord("Q"):
                break
            if key == ord("m") or key == ord("M"):
                mode_idx = (mode_idx + 1) % len(config.MODES)
                controller.reset_smoothing()
                pinch_frames = 0
                flash_text = f"MODE: {config.MODES[mode_idx]}"
                flash_timer = config.FEEDBACK_FLASH_FRAMES

    controller.reset_smoothing()
    cap.release()
    cv2.destroyAllWindows()


if __name__ == "__main__":
    main()
