from scenedetect import open_video, SceneManager, ContentDetector

def detect_scenes(video_path, threshold=20.0, min_scene_len_sec=3.0):
    """
    Detects scenes using PySceneDetect (content-aware).
    
    Lower threshold (20.0 vs default 27.5) to detect more scene boundaries,
    with a minimum scene length to filter out flash-frame micro-cuts.
    
    Returns list of (start_seconds, end_seconds).
    """
    scene_list = []
    try:
        video = open_video(video_path)
        fps = video.frame_rate
        min_scene_len_frames = int(min_scene_len_sec * fps)
        
        scene_manager = SceneManager()
        scene_manager.add_detector(
            ContentDetector(
                threshold=threshold,
                min_scene_len=min_scene_len_frames
            )
        )
        
        scene_manager.detect_scenes(video, show_progress=False)
        detected_scenes = scene_manager.get_scene_list()
        
        for scene in detected_scenes:
            start_time = scene[0].get_seconds()
            end_time = scene[1].get_seconds()
            scene_list.append((start_time, end_time))
        
        print(f"[Scenes] Detected {len(scene_list)} scenes (threshold={threshold})")
            
    except Exception as e:
        print(f"Error in scene detection: {e}")
        return []
        
    return scene_list
