"""
Vidsnap AI — Modal Cloud Processing Module

This file defines serverless GPU functions that run on Modal's cloud.
Local Flask app calls these functions remotely to offload heavy processing.

Deploy:  modal deploy modal_cloud.py
Test:    modal serve modal_cloud.py  (auto-reloads)
"""

import modal
import io
import os
import time
import tempfile
import traceback

# ════════════════════════════════════════════════════════
#  Modal Image (defines the cloud container environment)
# ════════════════════════════════════════════════════════

image = (
    modal.Image.debian_slim(python_version="3.10")
    .apt_install("ffmpeg", "libsm6", "libxext6", "libgl1-mesa-glx", "libsndfile1-dev", "fonts-liberation")
    .pip_install(
        "librosa",
        "numpy",
        "scenedetect[opencv]",
        "ffmpeg-python",
        "faster-whisper",
        "soundfile",
        "opencv-python-headless",
    )
    # Pre-download Whisper model into the image (avoids cold-start download)
    .run_commands(
        "python -c \"from faster_whisper import WhisperModel; WhisperModel('tiny', device='cpu', compute_type='int8')\""
    )
)

app = modal.App("vidsnap-ai", image=image)


# ════════════════════════════════════════════════════════
#  Helper: Audio Analysis (multi-signal)
# ════════════════════════════════════════════════════════

def _analyze_audio(audio_path, duration_limit=None):
    """Multi-signal audio analysis for diverse clip selection."""
    import librosa
    import numpy as np

    try:
        y, sr = librosa.load(audio_path, sr=16000, mono=True, duration=duration_limit)
        total_duration = len(y) / sr
        hop_length = 512
        frame_length = 2048

        rmse = librosa.feature.rms(y=y, frame_length=frame_length, hop_length=hop_length)[0]
        spec_contrast = librosa.feature.spectral_contrast(y=y, sr=sr, hop_length=hop_length, n_bands=4)
        spec_contrast_mean = np.mean(spec_contrast, axis=0)
        onset_env = librosa.onset.onset_strength(y=y, sr=sr, hop_length=hop_length)

        def normalize(arr):
            mn, mx = arr.min(), arr.max()
            return np.zeros_like(arr) if (mx - mn) < 1e-8 else (arr - mn) / (mx - mn)

        rmse_norm = normalize(rmse)
        min_len = min(len(rmse_norm), len(spec_contrast_mean), len(onset_env))
        rmse_norm = rmse_norm[:min_len]
        spec_norm = normalize(spec_contrast_mean[:min_len])
        onset_norm = normalize(onset_env[:min_len])
        times = librosa.frames_to_time(np.arange(min_len), sr=sr, hop_length=hop_length)
        composite = (rmse_norm * 0.4) + (onset_norm * 0.35) + (spec_norm * 0.25)
        
        # Smooth out micro-dips in rhythm/songs so they don't break continuous segments
        window_len = 30  # ~1 second smoothing window
        composite = np.convolve(composite, np.ones(window_len)/window_len, mode='same')
        
        threshold = np.mean(composite) + 0.1 * np.std(composite)
        high_frames = composite > threshold

        segments = []
        current_start = None
        min_duration = 2.0

        for i, is_high in enumerate(high_frames):
            if is_high:
                if current_start is None:
                    current_start = times[i]
            else:
                if current_start is not None:
                    end_time = times[i]
                    if (end_time - current_start) >= min_duration:
                        sf = np.searchsorted(times, current_start)
                        ef = np.searchsorted(times, end_time)
                        segments.append({
                            'start': float(current_start), 'end': float(end_time),
                            'energy': float(np.mean(rmse_norm[sf:ef])),
                            'onset': float(np.mean(onset_norm[sf:ef])),
                            'spectral': float(np.mean(spec_norm[sf:ef])),
                            'composite': float(np.mean(composite[sf:ef]))
                        })
                    current_start = None

        if current_start is not None and (times[-1] - current_start) >= min_duration:
            sf = np.searchsorted(times, current_start)
            segments.append({
                'start': float(current_start), 'end': float(times[-1]),
                'energy': float(np.mean(rmse_norm[sf:])),
                'onset': float(np.mean(onset_norm[sf:])),
                'spectral': float(np.mean(spec_norm[sf:])),
                'composite': float(np.mean(composite[sf:]))
            })

        print(f"[Cloud Audio] Found {len(segments)} segments")
        return segments, total_duration
    except Exception as e:
        print(f"Audio analysis error: {e}")
        return [], 0.0


# ════════════════════════════════════════════════════════
#  Helper: Scene Detection
# ════════════════════════════════════════════════════════

def _detect_scenes(video_path):
    """Detect scene changes using PySceneDetect."""
    from scenedetect import open_video, SceneManager
    from scenedetect.detectors import ContentDetector

    try:
        video = open_video(video_path)
        sm = SceneManager()
        # [AGGRESSIVE OPTIMIZATION] Downscale video severely to bypass slow vCPUs
        sm.downscale = 8
        sm.add_detector(ContentDetector(threshold=20.0, min_scene_len=30))
        sm.detect_scenes(video)
        scene_list = sm.get_scene_list()
        scenes = [(s[0].get_seconds(), s[1].get_seconds()) for s in scene_list]
        print(f"[Cloud Scenes] Detected {len(scenes)} scenes")
        return scenes
    except Exception as e:
        print(f"Scene detection error: {e}")
        return []


# ════════════════════════════════════════════════════════
#  Helper: Clip Selection (diversity-aware)
# ════════════════════════════════════════════════════════

def _select_clips(scenes, audio_segments, video_duration, max_clips=5, global_phrases=None):
    """Select diverse, high-scoring clips w/ textual analysis."""
    if not scenes and not audio_segments:
        return [{'start': 0.0, 'end': min(60.0, video_duration if video_duration > 0 else 60.0), 'score': 1.0, 'type': 'fallback'}]

    if not scenes:
        chunk_size = 20
        actual_dur = video_duration if video_duration > 0 else 120
        scenes = [(i, min(i + chunk_size, actual_dur)) for i in range(0, int(actual_dur), chunk_size)]

    candidates = []
    for s_start, s_end in scenes:
        dur = s_end - s_start
        if dur < 5:
            continue
        base_score = 1.0 if 30 <= dur <= 60 else (dur / 30.0 if dur < 30 else max(0.3, 1.0 - (dur - 60) / 60.0))

        audio_score, best_energy, best_onset = 0.0, 0.0, 0.0
        for seg in audio_segments:
            overlap = max(0, min(s_end, seg['end']) - max(s_start, seg['start']))
            if overlap > 0:
                w = overlap / max(dur, 1)
                audio_score += seg['composite'] * w * 2.0
                best_energy = max(best_energy, seg['energy'])
                best_onset = max(best_onset, seg['onset'])

        text_score = 0.0
        word_count = 0
        if global_phrases:
            viral_keywords = {
                'crazy', 'insane', 'best', 'worst', 'secret', 'reveal', 'why', 'how', 
                'what', 'today', 'never', 'always', 'wait', 'pov', 'imagine', 'listen',
                'literally', 'bro', 'look', 'chat'
            }
            import re
            for p in global_phrases:
                if p['end'] > s_start and p['start'] < s_end:
                    # Count words for density calculation
                    if 'words' in p:
                        word_count += sum(1 for w in p['words'] if s_start < w['start'] < s_end)
                    else:
                        word_count += len(p['text'].split())
                        
                    text_lower = p['text'].lower()
                    
                    # Reward Whisper emotion tags (e.g., [laughs], (gasp), *boom*)
                    if re.search(r'\[.*?\]|\(.*?\)', text_lower):
                        text_score += 1.0
                        
                    if '?' in text_lower or '!' in text_lower:
                        # Temporal Grounding: Huge bonus if question/hook is in first 5 secs
                        if p['start'] - s_start < 5.0:
                            text_score += 1.5 
                        else:
                            text_score += 0.5
                            
                    for kw in viral_keywords:
                        if re.search(r'\b' + re.escape(kw) + r'\b', text_lower):
                            text_score += 0.3
                            
        # NLP Pacing (Words Per Minute bonus)
        if dur > 0:
            wpm = (word_count / dur) * 60
            if wpm > 150:
                text_score += 1.5 # Huge bonus for fast-paced, dense dialogue
            elif wpm > 100:
                text_score += 0.5

        candidates.append({
            'start': s_start, 'end': s_end, 'score': base_score + audio_score + min(text_score, 6.0),
            'energy': best_energy, 'onset': best_onset, 'midpoint': (s_start + s_end) / 2
        })

    candidates.sort(key=lambda x: x['score'], reverse=True)

    selected = []
    for c in candidates:
        if len(selected) >= max_clips:
            break
        if any(max(c['start'], s['start']) < min(c['end'], s['end']) - 2 for s in selected):
            continue
        if selected:
            min_dist = min(abs(c['midpoint'] - s['midpoint']) for s in selected)
            if min_dist < 20:
                c['score'] *= (min_dist / 20.0)
                if c['score'] < 0.3:
                    continue

        start, end = c['start'], c['end']
        if (end - start) > 60:
            end = start + 60
        elif (end - start) < 30:
            end = start + 30

        selected.append({'start': start, 'end': end, 'score': c['score'],
                         'energy': c['energy'], 'onset': c['onset'], 'midpoint': (start + end) / 2})

    # Fallback
    if len(selected) < max_clips and video_duration > 0:
        used = [(s['start'], s['end']) for s in selected]
        ps = 0
        while len(selected) < max_clips and ps < video_duration - 30:
            e = min(ps + 35, video_duration)
            if all(max(ps, us) >= min(e, ue) - 2 for us, ue in used) and (e - ps) >= 10:
                selected.append({'start': ps, 'end': e, 'score': 0.1, 'energy': 0, 'onset': 0, 'midpoint': (ps + e) / 2})
                used.append((ps, e))
            ps += 25

    if not selected:
        print("[Cloud] All filters failed. Creating raw fallback clip.")
        actual_dur = video_duration if video_duration > 0 else 60.0
        selected.append({'start': 0.0, 'end': min(60.0, actual_dur), 'score': 1.0, 'energy': 0, 'onset': 0, 'midpoint': actual_dur / 2})

    print(f"[Cloud] Selected {len(selected)} clips")
    return selected


# ════════════════════════════════════════════════════════
#  Helper: Face Detection + Smart Crop
# ════════════════════════════════════════════════════════

def _detect_face_center(video_path, start_time, end_time):
    """Detect primary face X-center using OpenCV Haar Cascade, returns center_x or None.
    
    Uses OpenCV's built-in face detector — no external dependencies needed.
    """
    import cv2

    try:
        # Load OpenCV's built-in Haar Cascade (bundled with opencv-python)
        cascade_path = cv2.data.haarcascades + 'haarcascade_frontalface_default.xml'
        face_cascade = cv2.CascadeClassifier(cascade_path)
        if face_cascade.empty():
            print("[Face] WARNING: Could not load Haar cascade")
            return None

        cap = cv2.VideoCapture(video_path)
        fps = cap.get(cv2.CAP_PROP_FPS) or 30
        width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))

        cap.set(cv2.CAP_PROP_POS_FRAMES, int(start_time * fps))
        sample_interval = max(5, int(fps / 3))
        max_frames = int((end_time - start_time) * fps)
        target_h = 480

        face_positions = []
        frame_count = 0

        while frame_count < max_frames:
            ret, frame = cap.read()
            if not ret:
                break
            frame_count += 1
            if frame_count % sample_interval != 0:
                continue

            h, w = frame.shape[:2]
            scale = target_h / h
            small = cv2.resize(frame, (int(w * scale), target_h))
            gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)

            faces = face_cascade.detectMultiScale(
                gray, scaleFactor=1.1, minNeighbors=5, minSize=(30, 30)
            )

            if len(faces) > 0:
                # Pick the largest face
                largest = max(faces, key=lambda f: f[2] * f[3])
                fx, fy, fw, fh = largest
                # Convert back to original resolution
                cx = (fx + fw / 2.0) / scale
                face_positions.append(int(cx))

            # Early termination — enough samples and face is stable
            if len(face_positions) >= 8:
                spread = max(face_positions) - min(face_positions)
                if spread < width * 0.05:
                    break

        cap.release()

        if face_positions:
            face_positions.sort()
            center = face_positions[len(face_positions) // 2]
            print(f"[Face] Detected face center at x={center}/{width} from {len(face_positions)} samples")
            return center
        print(f"[Face] No face found after {frame_count} frames")
        return None
    except Exception as e:
        print(f"Face detection error: {e}")
        return None


def _calculate_crop(width, height, center_x):
    """Calculate 9:16 crop window centered on face."""
    target_ratio = 9 / 16
    crop_w = int(height * target_ratio)
    crop_h = height

    if crop_w > width:
        crop_w = width
        crop_h = int(width / target_ratio)

    crop_x = max(0, min(center_x - crop_w // 2, width - crop_w))
    crop_y = max(0, (height - crop_h) // 2)
    return crop_x, crop_y, crop_w, crop_h


# ════════════════════════════════════════════════════════
#  Helper: Whisper Captions
# ════════════════════════════════════════════════════════

def _generate_captions(audio_path):
    """Generate word-level phrase dictionary using Whisper."""
    from faster_whisper import WhisperModel
    all_words = []

    model = WhisperModel("tiny", device="cpu", compute_type="int8")
    # Removed VAD filter so it can pick up singing and lyrics in music videos
    segments, _ = model.transcribe(
        audio_path, beam_size=3, word_timestamps=True
    )

    for segment in segments:
        if not segment.words:
            continue
        for word in segment.words:
            text = word.word.strip()
            if text:
                all_words.append({'text': text, 'start': word.start, 'end': word.end})
                
    if not all_words: return []
    
    phrases = []
    current_words_text = []
    current_words_details = []
    current_start = all_words[0]['start']
    
    for i, word in enumerate(all_words):
        current_words_text.append(word['text'])
        current_words_details.append(word)
        should_break = False
        if len(current_words_text) >= 4:
            should_break = True
        elif (word['end'] - current_start) >= 2.5:
            should_break = True
        elif i + 1 < len(all_words):
            if all_words[i + 1]['start'] - word['end'] > 0.4 and len(current_words_text) >= 2:
                should_break = True
        elif i == len(all_words) - 1:
            should_break = True
            
        if should_break and current_words_text:
            phrases.append({
                'text': ' '.join(current_words_text), 
                'start': current_start, 
                'end': word['end'],
                'words': current_words_details
            })
            current_words_text = []
            current_words_details = []
            if i + 1 < len(all_words):
                current_start = all_words[i + 1]['start']
                
    return phrases

def _format_srt(phrases):
    srt_entries = []
    for i, p in enumerate(phrases, 1):
        text = p['text'].upper()
        if text.strip():
            srt_entries.append(f"{i}\n{_fmt_time(p['start'])} --> {_fmt_time(p['end'])}\n{text}\n")
    return "\n".join(srt_entries)


def _fmt_time(seconds):
    """Format seconds as SRT timestamp."""
    h = int(seconds // 3600)
    m = int((seconds % 3600) // 60)
    s = int(seconds % 60)
    ms = int((seconds % 1) * 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


# ════════════════════════════════════════════════════════
#  Helper: FFmpeg Rendering
# ════════════════════════════════════════════════════════

def _generate_ass_subtitles(phrases, output_ass_path, style_name="volt", position="center"):
    if not phrases: return False
    width, height = 1080, 1920
    font_name, font_size = "Arial", 75
    primary_color = "&H00FFFFFF" 
    outline_color = "&H00000000"
    bold, italic = 1, 0
    outline, shadow = 4, 2
    alignment = 2
    if position == "bottom": margin_v = 420
    elif position == "top": margin_v = 1500
    else: margin_v = 960  
    if style_name == "volt": primary_color = "&H00DFFFFF" 
    elif style_name == "velocity": italic, font_size, outline = 1, 80, 2
    elif style_name == "impact": font_name, font_size, outline = "Arial Black", 90, 5
    elif style_name == "hormozi": font_size, outline, shadow = 85, 6, 3
    elif style_name == "mrbeast": font_size, outline, shadow = 95, 8, 4

    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {width}
PlayResY: {height}

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,{font_name},{font_size},{primary_color},&H000000FF,{outline_color},&H00000000,{bold},{italic},0,0,100,100,0,0,1,{outline},{shadow},{alignment},20,20,{margin_v},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    def _ass_time(seconds):
        h, m = int(seconds // 3600), int((seconds % 3600) // 60)
        s, cs = int(seconds % 60), int(round((seconds % 1) * 100))
        return f"{h}:{m:02d}:{s:02d}.{cs:02d}"

    events = []
    beast_colors = ["&H0000FFFF", "&H00FF00FF", "&H0000FF00", "&H0000A5FF"] 
    for phrase in phrases:
        words = phrase.get('words', [])
        if not words:
            events.append(f"Dialogue: 0,{_ass_time(phrase['start'])},{_ass_time(phrase['end'])},Default,,0,0,0,,{phrase['text']}")
            continue
        for i, aw in enumerate(words):
            start_t, end_t = _ass_time(aw['start']), _ass_time(aw['end'])
            line_parts = []
            for j, w in enumerate(words):
                text_clean = w['text'].upper()
                if j == i:
                    if style_name == "volt": tag = r"{\c&H0000FF00&}"
                    elif style_name == "velocity": tag = r"{\fscx50\fscy50\t(0,50,\fscx100\fscy100)\c&H0000FFFF&}"
                    elif style_name == "impact": tag = r"{\fscx150\fscy150\t(0,100,\fscx100\fscy100)\c&H0000A5FF&}"
                    elif style_name == "hormozi": tag = r"{\fscx120\fscy120\t(0,50,\fscx100\fscy100)\c&H0000FF00&}"
                    elif style_name == "mrbeast": tag = f"{{\\fscx130\\fscy130\\t(0,80,\\fscx100\\fscy100)\\c{beast_colors[i % 4]}}}"
                    else: tag = r"{\c&H0000FFFF&}"
                    line_parts.append(f"{tag}{text_clean}" + r"{\r}")
                else:
                    if style_name in ["velocity", "mrbeast"]:
                        if j < i: line_parts.append(text_clean)
                    else: line_parts.append(text_clean)
            if line_parts:
                events.append(f"Dialogue: 0,{start_t},{end_t},Default,,0,0,0,,{' '.join(line_parts)}")
                
    with open(output_ass_path, 'w', encoding='utf-8') as f:
        f.write(header)
        f.write("\n".join(events))
    return True

def _render_reel(input_path, start_time, end_time, output_path, subtitle_path=None, brand_kit=None):
    """Render a single 9:16 reel clip using FFmpeg crop+scale filters (memory-efficient).
    
    Uses lightweight face detection sampling to find the optimal crop center,
    then applies a single FFmpeg command with native crop/scale filters.
    This uses ~100MB of memory regardless of video size (vs ~10GB+ with raw pipe).
    """
    import cv2
    import subprocess

    try:
        # Get video dimensions
        cap = cv2.VideoCapture(input_path)
        width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        cap.release()

        if width == 0 or height == 0:
            print(f"[Render] ERROR: Could not read video dimensions from {input_path}")
            return False

        # Detect face center using lightweight sampling (already memory-efficient)
        center_x = _detect_face_center(input_path, start_time, end_time)
        if center_x is None:
            center_x = width // 2
            print(f"[Render] No face detected, using center crop (x={center_x})")
        else:
            print(f"[Render] Face detected at x={center_x}/{width}")

        # Calculate 9:16 crop window
        crop_x, crop_y, crop_w, crop_h = _calculate_crop(width, height, center_x)
        print(f"[Render] Crop: {crop_w}x{crop_h}+{crop_x}+{crop_y} → 1080x1920")

        # Build FFmpeg filter chain (all native, no Python memory needed)
        vf_parts = [
            f"crop={crop_w}:{crop_h}:{crop_x}:{crop_y}",
            "scale=1080:1920:flags=lanczos"
        ]

        # Add subtitle burn-in filter
        if subtitle_path and os.path.exists(subtitle_path):
            is_ass = subtitle_path.endswith('.ass')
            escaped_path = subtitle_path.replace('\\', '/').replace(':', '\\\\:')
            if is_ass:
                vf_parts.append(f"subtitles='{escaped_path}'")
            else:
                font_name = brand_kit.get('font', 'Arial') if brand_kit else 'Arial'
                hex_color = brand_kit.get('color', 'FFFFFF') if brand_kit else 'FFFFFF'
                if len(hex_color) == 6:
                    r, g, b = hex_color[0:2], hex_color[2:4], hex_color[4:6]
                    ass_color = f"&H00{b}{g}{r}"
                else:
                    ass_color = "&H00FFFFFF"
                style = (
                    f"Fontname={font_name.split('-')[0]},FontSize=46,"
                    f"PrimaryColour={ass_color},OutlineColour=&H00000000,"
                    f"BorderStyle=3,Outline=3,Shadow=1,Bold=1,Alignment=2,MarginV=420"
                )
                vf_parts.append(f"subtitles='{escaped_path}':force_style='{style}'")

        # Add watermark
        if brand_kit and brand_kit.get('watermark'):
            wm = brand_kit['watermark']
            vf_parts.append(
                f"drawtext=fontfile=/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf:"
                f"text='{wm}':x='(w-text_w)/2':y='h-th-20':"
                f"fontsize=50:fontcolor=white@0.8:borderw=2:bordercolor=black@0.5"
            )

        vf_string = ",".join(vf_parts)
        duration = end_time - start_time

        # Single FFmpeg command — no raw frame piping, fully memory-efficient
        cmd = [
            'ffmpeg', '-y',
            '-ss', str(start_time),
            '-t', str(duration),
            '-i', input_path,
            '-map', '0:v:0', '-map', '0:a?',  # Ensure video and audio are correctly mapped
            '-vf', vf_string,
            '-c:v', 'libx264', '-preset', 'fast', '-crf', '23',
            '-c:a', 'aac', '-b:a', '128k',
            '-movflags', '+faststart',
            output_path
        ]

        print(f"[Render] FFmpeg cmd: {' '.join(cmd[:6])}... -vf {vf_string[:80]}...")
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=300)

        if result.returncode != 0:
            stderr_tail = result.stderr[-800:] if result.stderr else "no stderr"
            print(f"[Render] FFmpeg FAILED (exit {result.returncode}):\n{stderr_tail}")
            return False

        exists = os.path.exists(output_path)
        size = os.path.getsize(output_path) if exists else 0
        print(f"[Render] Output: exists={exists}, size={size} bytes")
        return exists and size > 0

    except subprocess.TimeoutExpired:
        print(f"[Render] TIMEOUT: FFmpeg exceeded 300s for clip {start_time:.1f}-{end_time:.1f}")
        return False
    except Exception as e:
        print(f"[Render] ERROR: {e}")
        traceback.print_exc()
        return False


def _extract_audio(video_path, start, duration, output_path):
    """Extract audio clip as WAV for Whisper."""
    import subprocess
    try:
        cmd = ['ffmpeg', '-y']
        if start is not None and duration is not None:
            cmd.extend(['-ss', str(start), '-t', str(duration)])
        cmd.extend(['-i', video_path, '-vn', '-acodec', 'pcm_s16le', '-ar', '16000', '-ac', '1', output_path])
        
        result = subprocess.run(
            cmd,
            capture_output=True, text=True, timeout=600
        )
        return result.returncode == 0 and os.path.exists(output_path)
    except Exception as e:
        print(f"Audio extraction error: {e}")
        return False


def _generate_thumbnail(video_path, output_jpg):
    """Generate a thumbnail from the first second of a video."""
    import subprocess
    try:
        subprocess.run(
            ['ffmpeg', '-y', '-i', video_path, '-ss', '1', '-vframes', '1',
             '-q:v', '3', output_jpg],
            capture_output=True, timeout=30
        )
        return os.path.exists(output_jpg)
    except:
        return False


# ════════════════════════════════════════════════════════
#  Main Cloud Function: Process Video → Reels
# ════════════════════════════════════════════════════════

@app.function(
    timeout=1800,       # 30 min max for massive videos
    memory=8192,        # 8 GB RAM
    cpu=8.0,            # 8 vCPUs
)
def process_video(video_bytes: bytes, apply_captions: bool = True, brand_kit: dict = None) -> list:
    """
    Full pipeline on cloud. Receives raw video bytes, returns list of result dicts:
    [
        {
            "video_bytes": bytes,
            "srt_content": str | None,
            "thumbnail_bytes": bytes | None,
            "metadata": { "start", "end", "duration", "index" }
        },
        ...
    ]
    """
    start_total = time.time()

    # Write video bytes to temp file
    with tempfile.NamedTemporaryFile(suffix='.mp4', delete=False) as f:
        f.write(video_bytes)
        video_path = f.name

    try:
        # Pre-extract audio once for both analysis and Whisper
        print("[Cloud] Extracting audio for analysis and captions...")
        full_audio_path = tempfile.mktemp(suffix='.wav')
        
        # We now have 8GB RAM, no need to cap at 180s. Process the FULL video
        audio_ok = _extract_audio(video_path, None, None, full_audio_path)
        
        # Step 1: Audio analysis
        print("[Cloud] Step 1: Audio analysis...")
        try:
            if audio_ok:
                audio_segments, video_duration = _analyze_audio(full_audio_path)
            else:
                raise Exception("Audio extraction failed prior to analysis")
        except Exception as e:
            print(f"[Cloud] ⚠️ Audio analysis failed ({e}), using fallback")
            traceback.print_exc()
            audio_segments, video_duration = [], 180.0

        # Step 2: Scene detection
        print("[Cloud] Step 2: Scene detection...")
        try:
            scenes = _detect_scenes(video_path)
        except Exception as e:
            print(f"[Cloud] ⚠️ Scene detection failed ({e}), using fallback")
            scenes = []

        # Step 1.5: Global Text Extraction
        print("[Cloud] Step 1.5: Extracting global text hooks...")
        global_phrases = []
        
        try:
            if apply_captions:
                print(f"[Cloud] Audio extraction: ok={audio_ok}, file_exists={os.path.exists(full_audio_path)}, size={os.path.getsize(full_audio_path) if os.path.exists(full_audio_path) else 0}")
                if audio_ok:
                    global_phrases = _generate_captions(full_audio_path)
                    print(f"[Cloud] Captions: found {len(global_phrases)} phrases")
                    if global_phrases:
                        print(f"[Cloud] First phrase: '{global_phrases[0]['text']}' ({global_phrases[0]['start']:.1f}s-{global_phrases[0]['end']:.1f}s)")
        except Exception as e:
            print(f"[Cloud] ⚠️ Caption generation failed ({e}), continuing without captions")
            traceback.print_exc()
            global_phrases = []
        try: os.remove(full_audio_path)
        except: pass

        # Step 3: Clip selection
        print("[Cloud] Step 3: Selecting clips...")
        clips = _select_clips(scenes, audio_segments, video_duration, global_phrases=global_phrases)
        if not clips:
            # Ultimate fallback: just use the first 60 seconds
            actual_dur = video_duration if video_duration > 0 else 60.0
            clips = [{'start': 0.0, 'end': min(60.0, actual_dur), 'score': 1.0}]
            print("[Cloud] Using fallback clip (first 60s)")

        total_clips = min(len(clips), 3)  # Cap at 3 reels for reliability
        results = []

        for i, clip in enumerate(clips[:total_clips]):
            clip_start, clip_end = clip['start'], clip['end']
            clip_duration = clip_end - clip_start
            print(f"[Cloud] Processing clip {i+1}/{total_clips}: {clip_start:.1f}s — {clip_end:.1f}s")
            
            # 1. Pre-generate Captions and Subtitle Path for Single-Pass Render
            srt_content = None
            subs_json = None
            subtitle_path = None
            
            if apply_captions and global_phrases:
                clip_phrases = []
                for p in global_phrases:
                    if p['end'] > clip_start and p['start'] < clip_end:
                        aw = []
                        for w in p.get('words', []):
                            w_start = w['start'] - clip_start
                            w_end = w['end'] - clip_start
                            if w_end > 0 and w_start < clip_duration:
                                aw.append({'text': w['text'], 'start': max(0.0, w_start), 'end': min(clip_duration, w_end)})
                        if aw:
                            clip_phrases.append({
                                'text': p['text'],
                                'start': max(0.0, p['start'] - clip_start),
                                'end': min(clip_duration, p['end'] - clip_start),
                                'words': aw
                            })
                
                subs_json = clip_phrases
                style = brand_kit.get('style', 'standard') if brand_kit else 'standard'
                
                if style != 'standard':
                    subtitle_path = tempfile.mktemp(suffix='.ass')
                    position = brand_kit.get('position', 'center') if brand_kit else 'center'
                    ass_ok = _generate_ass_subtitles(clip_phrases, subtitle_path, style, position)
                    if ass_ok and os.path.exists(subtitle_path):
                        with open(subtitle_path, 'r', encoding='utf-8') as f:
                            srt_content = f.read()
                    else:
                        print(f"[Cloud] ASS subtitle generation failed for clip {i+1}, skipping subtitles")
                        subtitle_path = None
                else:
                    subtitle_path = tempfile.mktemp(suffix='.srt')
                    srt_content = _format_srt(clip_phrases)
                    with open(subtitle_path, 'w', encoding='utf-8') as sf:
                        sf.write(srt_content)
                    if not srt_content:
                        srt_content = None

            # Temp files for this clip
            reel_path = tempfile.mktemp(suffix='.mp4')
            thumb_path = tempfile.mktemp(suffix='.jpg')

            try:
                # 2. Render Video (Face-aware crop + optional subtitle burn in single FFmpeg pass)
                print(f"[Cloud] Rendering clip {i+1}...")
                render_ok = _render_reel(video_path, clip_start, clip_end, reel_path, subtitle_path=subtitle_path, brand_kit=brand_kit)

                if not render_ok:
                    print(f"[Cloud] ⚠️ Clip {i+1} render FAILED (start={clip_start:.1f}, end={clip_end:.1f})")
                    continue

                video_bytes_out = None
                if os.path.exists(reel_path):
                    with open(reel_path, 'rb') as rf:
                        video_bytes_out = rf.read()
                    print(f"[Cloud] Clip {i+1} rendered: {len(video_bytes_out)} bytes")

                # 3. Generate Thumbnail
                thumb_bytes = None
                if _generate_thumbnail(reel_path, thumb_path):
                    with open(thumb_path, 'rb') as tf:
                        thumb_bytes = tf.read()

                if video_bytes_out and len(video_bytes_out) > 0:
                    import json
                    results.append({
                        "video_bytes": video_bytes_out,
                        "srt_content": srt_content,
                        "subs_json_bytes": json.dumps(subs_json).encode('utf-8') if subs_json else None,
                        "thumbnail_bytes": thumb_bytes,
                        "metadata": {
                            "start": round(clip_start, 1),
                            "end": round(clip_end, 1),
                            "duration": round(clip_duration, 1),
                            "index": i
                        }
                    })
                    print(f"[Cloud] ✅ Clip {i+1} added to results")
                else:
                    print(f"[Cloud] ⚠️ Clip {i+1} produced empty video bytes")

            except Exception as clip_err:
                print(f"[Cloud] ❌ Clip {i+1} exception: {clip_err}")
                traceback.print_exc()

            finally:
                for p in [reel_path, thumb_path]:
                    try:
                        if os.path.exists(p):
                            os.remove(p)
                    except:
                        pass

        elapsed = time.time() - start_total
        print(f"[Cloud] Done! {len(results)}/{total_clips} reels succeeded in {elapsed:.1f}s")
        if not results:
            print(f"[Cloud] ❌ ALL clips failed! Video size: {len(video_bytes)}B, duration: {video_duration:.1f}s, clips attempted: {total_clips}")
        return results

    finally:
        try:
            os.remove(video_path)
        except:
            pass


# ════════════════════════════════════════════════════════
#  Cloud Function: Apply Brand Kit / Burn Captions
# ════════════════════════════════════════════════════════

@app.function(
    timeout=300,
    memory=2048,
    cpu=1.0,
)
def apply_brand_kit_cloud(
    video_bytes: bytes,
    srt_content: str = "",
    font_name: str = "Arial",
    hex_color: str = "FFFFFF",
    watermark: str = ""
) -> bytes:
    """
    Burns captions/watermark onto a reel. Returns branded MP4 bytes.
    """
    import ffmpeg
    import shutil
    import uuid

    uid = str(uuid.uuid4())[:8]

    with tempfile.NamedTemporaryFile(suffix='.mp4', delete=False) as vf:
        vf.write(video_bytes)
        input_path = vf.name

    output_path = tempfile.mktemp(suffix='.mp4')
    srt_path = None

    try:
        stream = ffmpeg.input(input_path)
        video = stream.video

        # Burn subtitles if provided
        if srt_content and srt_content.strip():
            is_ass = srt_content.startswith("[Script Info]")
            ext = '.ass' if is_ass else '.srt'
            srt_path = tempfile.mktemp(suffix=ext)
            with open(srt_path, 'w', encoding='utf-8') as sf:
                sf.write(srt_content)

            if is_ass:
                video = video.filter('subtitles', srt_path)
            else:
                # Convert hex color to ASS format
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
                    f"BorderStyle=3,"
                    f"Outline=3,"
                    f"Shadow=1,"
                    f"Alignment=2,"
                    f"MarginV=420"
                )

                video = video.filter(
                    'subtitles', srt_path,
                    force_style=style
                )

        # Add watermark text
        if watermark and watermark.strip():
            video = video.drawtext(
                fontfile='/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf',
                text=watermark,
                fontsize=20,
                fontcolor='white@0.6',
                x='(w-text_w)/2',
                y='h-th-20',
                borderw=1,
                bordercolor='black@0.3'
            )

        out = ffmpeg.output(
            video, stream.audio, output_path,
            vcodec='libx264',
            acodec='aac',
            pix_fmt='yuv420p',
            crf=23, preset='fast',
            movflags='+faststart',
            **{'b:a': '128k'}
        )
        ffmpeg.run(out, overwrite_output=True, quiet=True)

        if os.path.exists(output_path):
            with open(output_path, 'rb') as f:
                return f.read()
        return b""

    except Exception as e:
        print(f"Brand kit error: {e}")
        traceback.print_exc()
        return b""

    finally:
        for p in [input_path, output_path, srt_path]:
            try:
                if p and os.path.exists(p):
                    os.remove(p)
            except:
                pass
