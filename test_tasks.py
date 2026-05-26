import mediapipe as mp
try:
    from mediapipe.tasks import python
    from mediapipe.tasks.python import vision
    print("Tasks API imported successfully.")
    print(f"Vision module: {vision}")
except ImportError as e:
    print(f"Tasks API import failed: {e}")
