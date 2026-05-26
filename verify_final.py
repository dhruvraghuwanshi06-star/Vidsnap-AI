import sys
import os
import cv2
import numpy as np

def verify():
    print("1. Initializing FaceTracker (should download model if missing)...")
    try:
        from processing.face_detection import FaceTracker
        
        with FaceTracker() as tracker:
            print("   [OK] FaceTracker instantiated.")
            
            # Check if model file exists
            if os.path.exists("blaze_face_short_range.tflite"):
                print("   [OK] Model file 'blaze_face_short_range.tflite' exists.")
            else:
                print("   [FAIL] Model file missing after initialization.")

            # Create a dummy image (black)
            dummy_frame = np.zeros((720, 1280, 3), dtype=np.uint8)
            result = tracker.detect_faces(dummy_frame)
            if result is None:
                 print("   [OK] Detect faces ran (found nothing in black image, as expected).")
            else:
                 print(f"   [?] Found something in black image? {result}")

    except Exception as e:
        print(f"   [FAIL] Verification failed: {e}")
        import traceback
        traceback.print_exc()

if __name__ == "__main__":
    verify()
