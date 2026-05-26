import mediapipe as mp
print(f"MediaPipe Version: {getattr(mp, '__version__', 'unknown')}")
print(f"MediaPipe File: {mp.__file__}")
print(f"Dir(mp): {dir(mp)}")
try:
    import mediapipe.python.solutions as solutions
    print("Direct import of solutions worked.")
except ImportError as e:
    print(f"Direct import failed: {e}")
