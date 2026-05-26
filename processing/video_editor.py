import shutil
import os
import subprocess
import ffmpeg
import cv2
from .face_detection import FaceTracker, calculate_crop_window


def create_reel(input_path, start_time, end_time, output_path, subtitle_path=None, brand_kit=None):
    """
    Crops video to 9:16 aspect ratio using Dynamic Smart Face Tracking (ReframeAnything).
    Generates a CLEAN raw reel by smoothly panning the camera, and directly burns subtitles via FFmpeg.
    """
    import numpy as np
    try:
        # 1. Analyze the clip to find crop positions over time
        cap = cv2.VideoCapture(input_path)
        cap.set(cv2.CAP_PROP_POS_MSEC, start_time * 1000)
        
        width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        fps = cap.get(cv2.CAP_PROP_FPS) or 30
        frame_count = int(fps * (end_time - start_time))
        
        # [AGGRESSIVE OPTIMIZATION] Sample every 3 frames/sec, downscale by 75%
        sample_interval = max(8, int(fps / 3))
        detect_scale = 0.25 if width > 1280 else 0.5
        
        raw_centers = {}
        
        with FaceTracker() as tracker:
            for i in range(frame_count):
                ret, frame = cap.read()
                if not ret:
                    break
                
                if i % sample_interval == 0:
                    if detect_scale < 1.0:
                        small = cv2.resize(frame, (int(width * detect_scale), int(height * detect_scale)))
                        face = tracker.detect_faces(small)
                        if face is not None:
                            fx, fy, fw, fh = face
                            face = (
                                int(fx / detect_scale),
                                int(fy / detect_scale),
                                int(fw / detect_scale),
                                int(fh / detect_scale)
                            )
                    else:
                        face = tracker.detect_faces(frame)
                    
                    center = tracker.get_smooth_center(width, face)
                    raw_centers[i] = center
                    
        cap.release()
        
        if not raw_centers:
            raw_centers[0] = width // 2
            
        # Interpolate centers for all frames
        smoothed_centers = []
        keys = sorted(raw_centers.keys())
        for i in range(frame_count):
            if i in raw_centers:
                smoothed_centers.append(raw_centers[i])
            else:
                left_k = max([k for k in keys if k < i], default=keys[0])
                right_k = min([k for k in keys if k > i], default=keys[-1])
                
                if left_k == right_k:
                    smoothed_centers.append(raw_centers[left_k])
                else:
                    ratio = (i - left_k) / (right_k - left_k)
                    interp = int(raw_centers[left_k] + ratio * (raw_centers[right_k] - raw_centers[left_k]))
                    smoothed_centers.append(interp)
                    
        # Apply a Gaussian-like smoothing window to make the camera pan look cinematic
        if len(smoothed_centers) > 15:
            window_size = 15
            window = np.ones(window_size) / window_size
            padded = np.pad(smoothed_centers, (window_size//2, window_size//2), mode='edge')
            smoothed_centers = np.convolve(padded, window, mode='valid').astype(int).tolist()
            
        # 2. Compile Subtitle and Watermark Filters
        filters = []
        if subtitle_path and os.path.exists(subtitle_path):
            is_ass = subtitle_path.endswith('.ass')
            escaped_path = subtitle_path.replace('\\', '/').replace(':', '\\:')
            
            if is_ass:
                filters.append(f"subtitles='{escaped_path}'")
            else:
                font_name = brand_kit.get('font', 'Arial') if brand_kit else 'Arial'
                hex_color = brand_kit.get('color', 'FFFFFF') if brand_kit else 'FFFFFF'
                if len(hex_color) == 6:
                    r, g, b = hex_color[0:2], hex_color[2:4], hex_color[4:6]
                    ass_color = f"&H00{b}{g}{r}"
                else:
                    ass_color = "&H00FFFFFF"
                    
                style = (
                    f"Fontname={font_name.split('-')[0]},"
                    f"FontSize=46,"
                    f"PrimaryColour={ass_color},"
                    f"OutlineColour=&H00000000,"
                    f"BorderStyle=3,Outline=3,Shadow=1,"
                    f"Bold=1,Alignment=2,MarginV=420"
                )
                filters.append(f"subtitles='{escaped_path}':force_style='{style}'")
                
        if brand_kit and brand_kit.get('watermark'):
            wm = brand_kit['watermark']
            filters.append(f"drawtext=text='{wm}':x='(w-text_w)/2':y='h-th-20':fontsize=30:fontcolor=white@0.6:borderw=1:bordercolor=black@0.3")

        # 3. Render dynamically using subprocess FFmpeg pipe
        command = [
            'ffmpeg', '-y',
            '-f', 'rawvideo',
            '-vcodec', 'rawvideo',
            '-s', '1080x1920',
            '-pix_fmt', 'bgr24',
            '-r', str(fps),
            '-i', '-',
            '-ss', str(start_time),
            '-t', str(end_time - start_time),
            '-i', input_path
        ]
        
        if filters:
            vf_string = ",".join(filters)
            command.extend(['-filter_complex', f"[0:v:0]{vf_string}[v_out]", '-map', '[v_out]', '-map', '1:a:0?'])
        else:
            command.extend(['-map', '0:v:0', '-map', '1:a:0?'])
            
        command.extend([
            '-c:v', 'h264_nvenc',
            '-preset', 'p4',
            '-cq', '23',
            '-c:a', 'aac',
            '-b:a', '128k',
            '-b:v', '8M',
            '-movflags', '+faststart',
            '-shortest',
            output_path
        ])
        
        proc = subprocess.Popen(command, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
        
        cap = cv2.VideoCapture(input_path)
        cap.set(cv2.CAP_PROP_POS_MSEC, start_time * 1000)
        
        for i in range(frame_count):
            ret, frame = cap.read()
            if not ret: break
            
            center = smoothed_centers[i] if i < len(smoothed_centers) else smoothed_centers[-1]
            cx, cy, cw, ch = calculate_crop_window(width, height, center)
            
            # Strict boundary checks
            if cx < 0: cx = 0
            if cx + cw > width: cx = width - cw
            
            cropped = frame[cy:cy+ch, cx:cx+cw]
            resized = cv2.resize(cropped, (1080, 1920))
            
            try:
                proc.stdin.write(resized.tobytes())
            except Exception as e:
                break
                
        cap.release()
        proc.stdin.close()
        proc.wait()
        
        return os.path.exists(output_path)
        
    except Exception as e:
        print(f"Error processing video reel: {e}")
        return False


def generate_thumbnail(video_path, thumbnail_path, timestamp_percent=0.25):
    """
    Extracts a single frame from the video as a JPEG thumbnail.
    
    Args:
        video_path: Path to the video file
        thumbnail_path: Output path for the JPEG
        timestamp_percent: Where to grab the frame (0.25 = 25% into the video)
    """
    try:
        # Get video duration via ffprobe
        probe = ffmpeg.probe(video_path)
        duration = float(probe['format']['duration'])
        timestamp = duration * timestamp_percent
        
        (
            ffmpeg
            .input(video_path, ss=timestamp)
            .output(thumbnail_path, vframes=1, q=2)  # q:v=2 is high quality JPEG
            .overwrite_output()
            .run(quiet=True)
        )
        return os.path.exists(thumbnail_path)
        
    except Exception as e:
        print(f"Thumbnail generation error: {e}")
        return False


def get_video_info(video_path):
    """
    Get video metadata using ffprobe.
    Returns dict with duration, width, height, fps.
    """
    try:
        probe = ffmpeg.probe(video_path)
        video_stream = next(
            (s for s in probe['streams'] if s['codec_type'] == 'video'),
            None
        )
        
        info = {
            'duration': float(probe['format'].get('duration', 0)),
            'size_mb': round(int(probe['format'].get('size', 0)) / (1024 * 1024), 1),
        }
        
        if video_stream:
            info['width'] = int(video_stream.get('width', 0))
            info['height'] = int(video_stream.get('height', 0))
            # FPS can be in r_frame_rate or avg_frame_rate
            fps_str = video_stream.get('r_frame_rate', '30/1')
            if '/' in fps_str:
                num, den = fps_str.split('/')
                info['fps'] = round(int(num) / max(int(den), 1), 1)
            else:
                info['fps'] = float(fps_str)
        
        return info
        
    except Exception as e:
        print(f"Error probing video: {e}")
        return None


def extract_audio_clip(video_path, start_time, duration, output_wav_path):
    """
    Extract audio from a video clip using subprocess (replaces os.system).
    Returns True on success, False on failure.
    """
    try:
        result = subprocess.run(
            [
                'ffmpeg', '-y',
                '-ss', str(start_time),
                '-t', str(duration),
                '-i', video_path,
                '-vn',
                '-acodec', 'pcm_s16le',
                '-ar', '16000',
                '-ac', '1',
                output_wav_path
            ],
            capture_output=True,
            text=True,
            timeout=120  # 2 min timeout
        )
        
        if result.returncode != 0:
            print(f"Audio extraction error: {result.stderr[:500]}")
            return False
        
        return os.path.exists(output_wav_path)
        
    except subprocess.TimeoutExpired:
        print("Audio extraction timed out")
        return False
    except Exception as e:
        print(f"Audio extraction error: {e}")
        return False


def apply_brand_kit(input_mp4, srt_path, output_mp4, font_name="Arial", hex_color="FFFFFF", watermark=None):
    """
    Takes a raw reel and burns subtitles/watermarks onto it based on brand settings.
    hex_color should be standard HTML hex without the # (e.g. FFFFFF).
    """
    import uuid
    unique_id = str(uuid.uuid4())[:8]
    local_sub_file = f"temp_subs_{unique_id}.srt"
    local_font_file = f"temp_font_{unique_id}.ttf"
    
    try:
        stream = ffmpeg.input(input_mp4)
        video = stream.video
        
        if srt_path and os.path.exists(srt_path):
            is_ass = srt_path.endswith('.ass')
            shutil.copy(srt_path, local_sub_file if not is_ass else local_sub_file.replace('.srt', '.ass'))
            if is_ass: local_sub_file = local_sub_file.replace('.srt', '.ass')
            
            if is_ass:
                if os.path.getsize(local_sub_file) > 0:
                    video = video.filter('subtitles', local_sub_file)
            else:
                # Map common fonts to bundled files
                font_filename = "Arial.ttf"
                if font_name.lower() == "roboto":
                    font_filename = "Roboto-Bold.ttf"
                
                font_src = os.path.abspath(
                    os.path.join(os.path.dirname(__file__), '..', 'assets', 'fonts', font_filename)
                )
                
                if os.path.exists(font_src):
                    shutil.copy(font_src, local_font_file)
                
                # Convert HTML Hex (RRGGBB) to ASS subtitle format (&HBBGGRR)
                if len(hex_color) == 6:
                    r, g, b = hex_color[0:2], hex_color[2:4], hex_color[4:6]
                    ass_color = f"&H00{b}{g}{r}"
                else:
                    ass_color = "&H00FFFFFF"
                    
                style = (
                    f"Fontname={font_name.split('-')[0]},"
                    f"FontSize=46,"
                    f"PrimaryColour={ass_color},"
                    f"OutlineColour=&H00000000,"
                    f"BorderStyle=3,Outline=3,Shadow=1,"
                    f"Bold=1,Alignment=2,MarginV=420"
                )
                
                if os.path.getsize(local_sub_file) > 0:
                    video = video.filter('subtitles', local_sub_file, force_style=style)
                 
        if watermark:
            video = video.filter(
                'drawtext',
                text=watermark,
                x='(w-tw)-20',
                y='(h-th)-20',
                fontsize=30,
                fontcolor='white@0.5'
            )
        
        out = ffmpeg.output(
            video, stream.audio, output_mp4,
            vcodec='h264_nvenc',         # NVIDIA GPU encoder
            acodec='aac',
            pix_fmt='yuv420p',
            rc='vbr',
            cq=23,
            preset='p4',
            movflags='+faststart',
            **{'b:a': '128k', 'b:v': '8M'}
        )
        ffmpeg.run(out, overwrite_output=True, quiet=True)
        return True
        
    except ffmpeg.Error as e:
        print(f"FFmpeg Error (Brand Kit): {e.stderr.decode() if e.stderr else 'Unknown'}")
        return False
    finally:
        try:
            if os.path.exists(local_sub_file):
                os.remove(local_sub_file)
            if os.path.exists(local_font_file):
                os.remove(local_font_file)
        except:
            pass
