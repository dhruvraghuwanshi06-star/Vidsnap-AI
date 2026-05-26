import sys
import numpy as np

def verify():
    print("1. Testing Imports...")
    try:
        import mediapipe as mp
        print("   [OK] MediaPipe imported.")
    except ImportError as e:
        print(f"   [FAIL] Could not import mediapipe: {e}")
        return

    try:
        import cv2
        print("   [OK] OpenCV imported.")
    except ImportError as e:
        print(f"   [FAIL] Could not import cv2: {e}")
        return

    print("\n2. Testing FaceTracker Class...")
    try:
        from processing.face_detection import FaceTracker
        
        # specific context manager test
        with FaceTracker() as tracker:
            print("   [OK] FaceTracker instantiated.")
            
            # Create a dummy black image (should find nothing)
            dummy_frame = np.zeros((720, 1280, 3), dtype=np.uint8)
            result = tracker.detect_faces(dummy_frame)
            if result is None:
                 print("   [OK] Detect faces ran (found nothing in black image, as expected).")
            else:
                 print(f"   [?] Found something in black image? {result}")

            # Test smoothing buffer
            center = tracker.get_smooth_center(1280, None)
            print(f"   [OK] Smooth center calculated: {center}")

    except Exception as e:
        print(f"   [FAIL] FaceTracker test failed: {e}")
        import traceback
        traceback.print_exc()

if __name__ == "__main__":
    verify()
