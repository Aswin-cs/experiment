"""Tunable configuration constants for the AI Virtual Mouse application."""

# Camera settings
CAMERA_INDEX = 0
FRAME_WIDTH = 1280
FRAME_HEIGHT = 720

# MediaPipe Holistic settings
MIN_DETECTION_CONFIDENCE = 0.6
MIN_TRACKING_CONFIDENCE = 0.6
MODEL_COMPLEXITY = 1
REFINE_FACE_LANDMARKS = True

# Cursor smoothing (Exponential Moving Average: 0.0 = frozen, 1.0 = raw/no smoothing)
SMOOTHING_FACTOR = 0.25

# Active control bounding boxes (normalized frame coordinates: 0.0 to 1.0)
# Finger tracking uses a comfortable inner box so edges of the screen are easy to reach
FINGER_BOX_X_MIN = 0.15
FINGER_BOX_X_MAX = 0.85
FINGER_BOX_Y_MIN = 0.15
FINGER_BOX_Y_MAX = 0.80

# Head tracking uses a tighter central box for comfortable neck movement
HEAD_BOX_X_MIN = 0.35
HEAD_BOX_X_MAX = 0.65
HEAD_BOX_Y_MIN = 0.35
HEAD_BOX_Y_MAX = 0.65

# Gesture thresholds (normalized landmark distances)
PINCH_THRESHOLD = 0.045          # Distance between Index Tip (8) and Thumb Tip (4)
MOUTH_OPEN_THRESHOLD = 0.035     # Vertical distance between Upper Lip (13) and Lower Lip (14)
BLINK_THRESHOLD = 0.015          # Vertical eyelid distance for optional blink triggers

# Drag-and-drop & scroll tuning
DRAG_HOLD_FRAMES = 10            # Frames a pinch must be held to engage drag-and-drop
SCROLL_SENSITIVITY = 120         # PyAutoGUI scroll units per scroll step

# Cooldowns (in frames) and visual feedback duration
CLICK_COOLDOWN_FRAMES = 15
RIGHT_CLICK_COOLDOWN_FRAMES = 20
SCROLL_COOLDOWN_FRAMES = 6
FEEDBACK_FLASH_FRAMES = 18

# Operating modes
MODES = ("AUTO", "FINGER_ONLY", "HEAD_ONLY", "PAUSED")
DEFAULT_MODE = "AUTO"

# HUD & Visual styling (BGR colors)
COLOR_FINGER_BOX = (0, 255, 128)     # Green
COLOR_HEAD_BOX = (255, 191, 0)       # Deep Sky Blue
COLOR_PAUSED_BOX = (128, 128, 128)   # Gray
COLOR_KEYPOINT_PRIMARY = (0, 255, 255)   # Yellow
COLOR_KEYPOINT_SECONDARY = (255, 0, 255) # Magenta
COLOR_CLICK_FLASH = (0, 165, 255)    # Orange
COLOR_TEXT = (255, 255, 255)         # White
COLOR_HUD_BG = (20, 20, 20)          # Dark gray
