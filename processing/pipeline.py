import os
import time
import tempfile
import traceback
import json
from concurrent.futures import ThreadPoolExecutor, as_completed
from .audio import analyze_audio_energy
from .scenes import detect_scenes
from .video_editor import create_reel, generate_thumbnail, extract_audio_clip, get_video_info
from .subtitles import generate_subtitles, get_whisper_model, transcribe_audio_to_phrases


def run_processing_pipeline(video_path, output_folder, progress_callback, apply_captions=True, brand_kit=None):
    """
    Orchestrates the conversion from long video to diverse, high-quality reels.
    Uses parallel processing for video rendering (GPU) while captions run sequentially (CPU).
    """
    # ── Pre-load Whisper model once (if captions needed) ──
    whisper_model = None
    global_phrases = []
    if apply_captions:
        progress_callback(3, "Loading AI caption model...")
        whisper_model = get_whisper_model()
        
        progress_callback(5, "Extracting full audio for text analysis (ClipAnything)...")
        vinfo = get_video_info(video_path)
        full_duration = vinfo['duration'] if vinfo else 300
        
        fd, temp_full_audio = tempfile.mkstemp(suffix='.wav')
        os.close(fd)
        if extract_audio_clip(video_path, 0, full_duration, temp_full_audio):
            progress_callback(10, "Transcribing full video to find viral hooks...")
            global_phrases = transcribe_audio_to_phrases(temp_full_audio, whisper_model)
        _safe_remove(temp_full_audio)
    
    # ── Step 1: Multi-signal audio analysis ───────────────
    progress_callback(8, "Analyzing audio (energy, rhythm, speech)...")
    audio_segments, video_duration = analyze_audio_energy(video_path)
    
    # ── Step 2: Scene detection ───────────────────────────
    progress_callback(25, "Detecting visual scene changes...")
    scenes = detect_scenes(video_path)
    
    # ── Step 3: Diversity-aware clip selection ─────────────
    progress_callback(40, "Selecting best diverse clips...")
    clips_to_process = select_best_clips(scenes, audio_segments, video_duration, global_phrases=global_phrases)
    
    if not clips_to_process:
        progress_callback(100, "No suitable clips found in this video.")
        return []
    
    total_clips = min(len(clips_to_process), 5)
    selected_clips = clips_to_process[:total_clips]
    
    # ── Step 4a: Generate all captions first (from precomputed global phrases) ──
    caption_results = {}
    if apply_captions and whisper_model:
        progress_callback(45, "Generating captions for all clips...")
        for i, clip in enumerate(selected_clips):
            start, end = clip['start'], clip['end']
            base_name = f"reel_{int(time.time())}_{i}"
            srt_filename = f"{base_name}.srt"
            srt_path = os.path.join(output_folder, srt_filename)
            
            try:
                progress_callback(
                    45 + int((i / total_clips) * 15),
                    f"Captioning clip {i+1}/{total_clips}..."
                )
                
                clip_phrases = []
                for p in global_phrases:
                    if p['end'] > start and p['start'] < end:
                        clip_phrases.append({
                            'text': p['text'],
                            'start': max(0.0, p['start'] - start),
                            'end': min(end - start, p['end'] - start)
                        })
                if generate_subtitles(None, srt_path, precomputed_phrases=clip_phrases):
                    caption_results[i] = (base_name, srt_filename, clip_phrases)
                    # Save word-level phrases for later ASS generation (Brand Kit)
                    json_path = os.path.join(output_folder, f"{base_name}_subs.json")
                    with open(json_path, 'w', encoding='utf-8') as jf:
                        json.dump(clip_phrases, jf)
            except Exception as e:
                print(f"Subtitle error for clip {i}: {e}")
                traceback.print_exc()
    
    # ── Step 4b: Render all videos in parallel (GPU NVENC handles this well) ──
    progress_callback(62, f"Rendering {total_clips} reels in parallel (GPU)...")
    
    def render_single_reel(i, clip):
        """Renders a single reel — runs in thread pool."""
        start, end = clip['start'], clip['end']
        
        final_subtitle_path = None
        if i in caption_results:
            base_name = caption_results[i][0]
            srt_filename = caption_results[i][1]
            clip_phrases = caption_results[i][2]
            
            style = brand_kit.get('style', 'standard') if brand_kit else 'standard'
            if style != 'standard':
                ass_filename = f"{base_name}_{style}.ass"
                ass_path = os.path.join(output_folder, ass_filename)
                position = brand_kit.get('position', 'center') if brand_kit else 'center'
                from .subtitles import generate_ass_subtitles
                if generate_ass_subtitles(clip_phrases, ass_path, style, position):
                    final_subtitle_path = ass_path
            else:
                final_subtitle_path = os.path.join(output_folder, srt_filename)
        else:
            base_name = f"reel_{int(time.time())}_{i}"
            srt_filename = None
        
        output_filename = f"{base_name}.mp4"
        output_path = os.path.join(output_folder, output_filename)
        thumb_filename = f"{base_name}.jpg"
        thumb_path = os.path.join(output_folder, thumb_filename)
        
        # Render video (face detection + FFmpeg NVENC + immediate brand kit injection)
        create_reel(video_path, start, end, output_path, subtitle_path=final_subtitle_path, brand_kit=brand_kit)
        
        # Generate thumbnail
        thumb_success = False
        if os.path.exists(output_path):
            thumb_success = generate_thumbnail(output_path, thumb_path)
        
        return {
            'video': output_filename,
            'subtitle': srt_filename,
            'thumbnail': thumb_filename if thumb_success else None,
            'id': base_name,
            'start': round(start, 1),
            'end': round(end, 1),
            'duration': round(end - start, 1),
            'index': i
        }
    
    generated_files = [None] * total_clips
    completed = 0
    
    # Use 2 workers — NVENC can handle 2 parallel encodes, more would bottleneck GPU
    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = {
            executor.submit(render_single_reel, i, clip): i
            for i, clip in enumerate(selected_clips)
        }
        
        for future in as_completed(futures):
            completed += 1
            progress_callback(
                62 + int((completed / total_clips) * 30),
                f"Rendered {completed}/{total_clips} reels..."
            )
            try:
                result = future.result()
                generated_files[result['index']] = result
            except Exception as e:
                print(f"Error rendering reel: {e}")
                traceback.print_exc()
    
    # Remove any None entries (failed reels)
    generated_files = [f for f in generated_files if f is not None]
    
    progress_callback(95, "Cleaning up...")
    
    # ── Cleanup: remove source upload to save disk space ──
    try:
        if os.path.exists(video_path):
            os.remove(video_path)
            print(f"[Pipeline] Cleaned up source file: {video_path}")
    except Exception as e:
        print(f"[Pipeline] Could not remove source: {e}")
    
    progress_callback(100, f"Done! Generated {len(generated_files)} reels.")
    return generated_files


def _safe_remove(path):
    """Safely remove a file, ignoring errors."""
    try:
        if path and os.path.exists(path):
            os.remove(path)
    except:
        pass


def select_best_clips(scenes, audio_segments, video_duration, max_clips=5, global_phrases=None):
    """
    Diversity-aware clip selection.
    
    Scores clips using audio features AND penalizes clips that are
    temporally close to already-selected ones, ensuring variety.
    """
    # ── Build candidate list from scenes ──────────────────
    if not scenes:
        chunk_size = 20
        actual_dur = video_duration if video_duration > 0 else 120
        scenes = [
            (i, min(i + chunk_size, actual_dur))
            for i in range(0, int(actual_dur), chunk_size)
        ]
    
    candidates = []
    
    for scene_start, scene_end in scenes:
        duration = scene_end - scene_start
        
        if duration < 3:
            continue
        
        # Duration sweet-spot scoring (prefer 15-45s)
        if 15 <= duration <= 45:
            base_score = 1.0
        elif duration < 15:
            base_score = duration / 15.0
        else:
            base_score = max(0.3, 1.0 - (duration - 45) / 60.0)
        
        # ── Audio overlap scoring ─────────────────────────
        audio_score = 0.0
        best_energy = 0.0
        best_onset = 0.0
        best_spectral = 0.0
        
        for seg in audio_segments:
            overlap_start = max(scene_start, seg['start'])
            overlap_end = min(scene_end, seg['end'])
            overlap_dur = max(0, overlap_end - overlap_start)
            
            if overlap_dur > 0:
                weight = overlap_dur / max(duration, 1)
                audio_score += seg['composite'] * weight * 2.0
                best_energy = max(best_energy, seg['energy'])
                best_onset = max(best_onset, seg['onset'])
                best_spectral = max(best_spectral, seg['spectral'])
        
        # ── Textual Hook Scoring (ClipAnything) ───────────
        text_score = 0.0
        if global_phrases:
            viral_keywords = {'crazy', 'insane', 'best', 'worst', 'secret', 'reveal', 'why', 'how', 'what', 'today', 'never', 'always', 'epic', 'huge'}
            for p in global_phrases:
                if p['end'] > scene_start and p['start'] < scene_end:
                    text_lower = p['text'].lower()
                    if '?' in text_lower or '!' in text_lower:
                        text_score += 0.5
                    for kw in viral_keywords:
                        if kw in text_lower:
                            text_score += 0.3
                            
        total_score = base_score + audio_score + min(text_score, 2.0)
        
        candidates.append({
            'start': scene_start,
            'end': scene_end,
            'score': total_score,
            'duration': duration,
            'energy': best_energy,
            'onset': best_onset,
            'spectral': best_spectral,
            'midpoint': (scene_start + scene_end) / 2
        })
    
    candidates.sort(key=lambda x: x['score'], reverse=True)
    
    # ── Greedy selection with diversity penalty ───────────
    selected = []
    
    for c in candidates:
        if len(selected) >= max_clips:
            break
        
        # Check temporal overlap
        is_overlapping = False
        for sel in selected:
            overlap_s = max(c['start'], sel['start'])
            overlap_e = min(c['end'], sel['end'])
            if (overlap_e - overlap_s) > 2:
                is_overlapping = True
                break
        
        if is_overlapping:
            continue
        
        # Temporal diversity penalty
        if selected:
            min_distance = min(
                abs(c['midpoint'] - sel['midpoint']) for sel in selected
            )
            if min_distance < 20:
                c['score'] *= (min_distance / 20.0)
                if c['score'] < 0.3 and len(candidates) > len(selected) + 2:
                    continue
        
        # Feature diversity bonus
        if selected:
            avg_energy = sum(s.get('energy', 0) for s in selected) / len(selected)
            avg_onset = sum(s.get('onset', 0) for s in selected) / len(selected)
            feature_diversity = (
                abs(c['energy'] - avg_energy) +
                abs(c['onset'] - avg_onset)
            ) * 0.5
            c['score'] += feature_diversity
        
        # Enforce duration constraints
        # Enforce duration constraints (15-60 seconds)
        start = c['start']
        end = c['end']
        duration = end - start
        
        if duration > 60:
            end = start + 60
        elif duration < 15:
            end = start + 15
        
        selected.append({
            'start': start,
            'end': end,
            'score': c['score'],
            'energy': c.get('energy', 0),
            'onset': c.get('onset', 0),
            'spectral': c.get('spectral', 0),
            'midpoint': (start + end) / 2
        })
    
    # ── Fallback: fill with spaced-out clips ──────────────
    if len(selected) < max_clips and video_duration > 0:
        used_ranges = [(s['start'], s['end']) for s in selected]
        potential_start = 0
        
        while len(selected) < max_clips and potential_start < video_duration - 15:
            end = min(potential_start + 20, video_duration)
            
            is_free = True
            for us, ue in used_ranges:
                if max(potential_start, us) < min(end, ue) - 2:
                    is_free = False
                    break
            
            if is_free and (end - potential_start) >= 10:
                selected.append({
                    'start': potential_start,
                    'end': end,
                    'score': 0.1,
                    'energy': 0,
                    'onset': 0,
                    'spectral': 0,
                    'midpoint': (potential_start + end) / 2
                })
                used_ranges.append((potential_start, end))
            
            potential_start += 25
    
    print(f"[Pipeline] Selected {len(selected)} diverse clips")
    for i, s in enumerate(selected):
        print(f"  Clip {i+1}: {s['start']:.1f}s — {s['end']:.1f}s "
              f"(score={s['score']:.2f}, energy={s['energy']:.2f}, onset={s['onset']:.2f})")
    
    return selected
