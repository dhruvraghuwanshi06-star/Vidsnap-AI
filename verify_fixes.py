import cv2
import numpy as np
import sys
import os

# Set up path to import processing modules
sys.path.append(os.getcwd())

try:
    print("Testing Face Detection Import...")
    from processing.face_detection import FaceTracker
    
    print("Initializing FaceTracker (MediaPipe Full Range)...")
    with FaceTracker() as tracker:
        print("Success: FaceTracker initialized.")
        
        # Create a dummy black image
        dummy_frame = np.zeros((480, 640, 3), dtype=np.uint8)
        
        # Draw a white rectangle to simulate a "face" (though model likely won't detect it)
        # We just want to ensure .detect_faces() runs without crashing
        cv2.rectangle(dummy_frame, (200, 200), (300, 300), (255, 255, 255), -1)
        
        print("Running detection on dummy frame...")
        result = tracker.detect_faces(dummy_frame)
        print(f"Detection Result (Expected None for black frame): {result}")
        
    print("\n------------------------------")
    print("Testing Pipeline Import...")
    from processing.pipeline import run_processing_pipeline, select_best_clips
    print("Success: Pipeline module imported.")
    
    # Test valid fallback logic in select_best_clips
    print("Testing select_best_clips fallback logic...")
    dummy_scenes = []
    dummy_audio = [(0, 10), (20, 30)]
    clips = select_best_clips(dummy_scenes, dummy_audio)
    print(f"Generated Clips from audio fallback: {len(clips)} (Expected >=1)")
    
    if len(clips) >= 1:
        print("[OK] VERIFICATION PASSED")
    else:
        print("[FAIL] VERIFICATION FAILED: select_best_clips returned empty list")

except Exception as e:
    print("\n[FAIL] VERIFICATION FAILED WITH ERROR:")
    import traceback
    traceback.print_exc()
