"""OS cursor controller wrapping PyAutoGUI with coordinate mapping, smoothing, and cooldowns."""

from __future__ import annotations

import numpy as np
import pyautogui

import config

# Disable PyAutoGUI's corner fail-safe so cursor can reach screen corners smoothly
pyautogui.FAILSAFE = False
pyautogui.PAUSE = 0


class CursorController:
    """Maps normalized tracking coordinates to OS cursor actions with smoothing and cooldowns."""

    def __init__(self) -> None:
        self.screen_width, self.screen_height = pyautogui.size()
        self.prev_x: float | None = None
        self.prev_y: float | None = None

        self.left_cooldown: int = 0
        self.right_cooldown: int = 0
        self.scroll_cooldown: int = 0
        self.is_dragging: bool = False

    def reset_smoothing(self) -> None:
        """Reset previous cursor position (e.g., when switching modes or losing tracking)."""
        self.prev_x = None
        self.prev_y = None
        if self.is_dragging:
            self.end_drag()

    def step_cooldowns(self) -> None:
        """Decrement active frame cooldown counters once per frame."""
        if self.left_cooldown > 0:
            self.left_cooldown -= 1
        if self.right_cooldown > 0:
            self.right_cooldown -= 1
        if self.scroll_cooldown > 0:
            self.scroll_cooldown -= 1

    def map_to_screen(
        self,
        norm_x: float,
        norm_y: float,
        box: tuple[float, float, float, float],
    ) -> tuple[float, float]:
        """Map normalized [0, 1] coordinates inside `box` (xmin, ymin, xmax, ymax) to screen pixels."""
        x_min, y_min, x_max, y_max = box
        target_x = float(np.interp(norm_x, [x_min, x_max], [0, self.screen_width - 1]))
        target_y = float(np.interp(norm_y, [y_min, y_max], [0, self.screen_height - 1]))
        return target_x, target_y

    def move_cursor(
        self,
        norm_x: float,
        norm_y: float,
        box: tuple[float, float, float, float],
        smoothing: float = config.SMOOTHING_FACTOR,
    ) -> tuple[int, int]:
        """Smoothly move the OS cursor to the mapped screen position."""
        target_x, target_y = self.map_to_screen(norm_x, norm_y, box)

        if self.prev_x is None or self.prev_y is None:
            smooth_x, smooth_y = target_x, target_y
        else:
            alpha = float(np.clip(smoothing, 0.01, 1.0))
            smooth_x = self.prev_x + alpha * (target_x - self.prev_x)
            smooth_y = self.prev_y + alpha * (target_y - self.prev_y)

        smooth_x = float(np.clip(smooth_x, 0, self.screen_width - 1))
        smooth_y = float(np.clip(smooth_y, 0, self.screen_height - 1))

        self.prev_x = smooth_x
        self.prev_y = smooth_y

        ix, iy = int(round(smooth_x)), int(round(smooth_y))
        pyautogui.moveTo(ix, iy)
        return ix, iy

    def left_click(self) -> bool:
        """Trigger a left click if cooldown has elapsed. Returns True if triggered."""
        if self.left_cooldown > 0:
            return False
        pyautogui.click(button="left")
        self.left_cooldown = config.CLICK_COOLDOWN_FRAMES
        return True

    def right_click(self) -> bool:
        """Trigger a right click if cooldown has elapsed. Returns True if triggered."""
        if self.right_cooldown > 0:
            return False
        pyautogui.click(button="right")
        self.right_cooldown = config.RIGHT_CLICK_COOLDOWN_FRAMES
        return True

    def start_drag(self) -> bool:
        """Press and hold the left mouse button to begin drag-and-drop."""
        if self.is_dragging:
            return False
        pyautogui.mouseDown(button="left")
        self.is_dragging = True
        return True

    def end_drag(self) -> bool:
        """Release the left mouse button to finish drag-and-drop."""
        if not self.is_dragging:
            return False
        pyautogui.mouseUp(button="left")
        self.is_dragging = False
        self.left_cooldown = config.CLICK_COOLDOWN_FRAMES
        return True

    def scroll(self, direction: int) -> bool:
        """Scroll vertically (`direction > 0` up, `direction < 0` down) with cooldown."""
        if self.scroll_cooldown > 0 or direction == 0:
            return False
        amount = config.SCROLL_SENSITIVITY if direction > 0 else -config.SCROLL_SENSITIVITY
        pyautogui.scroll(amount)
        self.scroll_cooldown = config.SCROLL_COOLDOWN_FRAMES
        return True
