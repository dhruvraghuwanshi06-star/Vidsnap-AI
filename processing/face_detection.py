import cv2
import mediapipe as mp
import numpy as np
import os
import urllib.request
from mediapipe.tasks import python
from mediapipe.tasks.python import vision

# Full Range Model (Sparse) - Better for faces at distance/various angles
MODEL_URL = "https://storage.googleapis.com/mediapipe-models/face_detector/blaze_face_short_range/float16/1/blaze_face_short_range.tflite" 
# NOTE: MediaPipe Tasks API recommends specific models. 
# The "Short Range" model is actually the standard general-purpose one for the Tasks API. 
# There isn't a direct "Full Range" tflite for Tasks API easily publicly indexed like the legacy one.
# However, we can improve detection by lowering the confidence threshold.
MODEL_PATH = "blaze_face_short_range.tflite"

class FaceTracker:
    def __init__(self, buffer_size=30):
        # Download model if missing
        if not os.path.exists(MODEL_PATH):
            print(f"Downloading face detection model to {MODEL_PATH}...")
            try:
                urllib.request.urlretrieve(MODEL_URL, MODEL_PATH)
                print("Download complete.")
            except Exception as e:
                print(f"Failed to download model: {e}")
                raise e

        # Initialize MediaPipe Face Detector (Tasks API)
        base_options = python.BaseOptions(model_asset_path=MODEL_PATH)
        # LOWER CONFIDENCE THRESHOLD to detect more faces (partial fix for "Full Range" need)
        options = vision.FaceDetectorOptions(base_options=base_options, min_detection_confidence=0.3)
        self.detector = vision.FaceDetector.create_from_options(options)
        
        self.buffer_size = buffer_size
        self.center_buffer = []

    def close(self):
        self.detector.close()

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.close()

    def detect_faces(self, frame):
        """
        Detects faces in a frame using MediaPipe Tasks API.
        Returns the largest face's bounding box (x, y, w, h).
        Returns None if no face found.
        """
        # MediaPipe Tasks API requires mp.Image
        rgb_frame = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        mp_image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb_frame)
        
        detection_result = self.detector.detect(mp_image)
        
        if not detection_result.detections:
            return None
            
        faces = []
        for detection in detection_result.detections:
            bbox = detection.bounding_box
            # Attributes: origin_x, origin_y, width, height
            x = bbox.origin_x
            y = bbox.origin_y
            w = bbox.width
            h = bbox.height
            faces.append((x, y, w, h))
        
        if not faces:
            return None
        
        # Return the largest face
        largest_face = max(faces, key=lambda f: f[2] * f[3])
        return largest_face

    def get_smooth_center(self, frame_width, face_rect):
        """
        Returns a smoothed x-coordinate for the crop center.
        """
        if face_rect is None:
            # Default to center of frame if no face, but maintain inertia if we had a previous center
            if self.center_buffer:
                target_center = self.center_buffer[-1]
            else:
                target_center = frame_width // 2
        else:
            x, y, w, h = face_rect
            target_center = x + (w // 2)

        self.center_buffer.append(target_center)
        if len(self.center_buffer) > self.buffer_size:
            self.center_buffer.pop(0)
            
        # Weighted average or simple moving average
        smooth_center = int(sum(self.center_buffer) / len(self.center_buffer))
        return smooth_center

def calculate_crop_window(frame_width, frame_height, center_x, target_ratio=9/16):
    """
    Calculates the (x, y, w, h) crop window centered around center_x.
    """
    # Max capability
    target_width = int(frame_height * target_ratio)
    target_height = frame_height
    
    # Ensure width doesn't exceed source
    if target_width > frame_width:
        target_width = frame_width
        target_height = int(frame_width / target_ratio) # Inverted for letterboxing case
    
    # Calculate x position
    x = center_x - (target_width // 2)
    
    # Clamping
    if x < 0: x = 0
    if (x + target_width) > frame_width:
        x = frame_width - target_width

    # Force even dimensions for FFmpeg (yuv420p requires even width/height & offsets)
    x = (x // 2) * 2
    # y is 0, so already even
    target_width = (target_width // 2) * 2
    target_height = (target_height // 2) * 2
        
    return (x, 0, target_width, target_height)
