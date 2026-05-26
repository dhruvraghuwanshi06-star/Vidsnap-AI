import librosa
import numpy as np

def analyze_audio_energy(video_path, duration_limit=300):
    """
    Multi-signal audio analysis for diverse clip selection.
    
    Uses three complementary signals:
    1. RMS Energy — find loud/energetic parts
    2. Spectral Contrast — differentiate music vs speech vs silence
    3. Onset Strength — detect action moments (cuts, claps, beats)
    
    Returns a list of segment dicts with timestamps and per-signal scores.
    """
    try:
        y, sr = librosa.load(video_path, sr=16000, mono=True, duration=duration_limit)
        total_duration = len(y) / sr
        
        hop_length = 512
        frame_length = 2048
        
        # ── Signal 1: RMS Energy ──────────────────────────
        rmse = librosa.feature.rms(y=y, frame_length=frame_length, hop_length=hop_length)[0]
        
        # ── Signal 2: Spectral Contrast (mean across bands) ─
        spec_contrast = librosa.feature.spectral_contrast(
            y=y, sr=sr, hop_length=hop_length, n_bands=4
        )
        spec_contrast_mean = np.mean(spec_contrast, axis=0)
        
        # ── Signal 3: Onset Strength ─────────────────────
        onset_env = librosa.onset.onset_strength(y=y, sr=sr, hop_length=hop_length)
        
        # Normalize all signals to [0, 1]
        def normalize(arr):
            mn, mx = arr.min(), arr.max()
            if mx - mn < 1e-8:
                return np.zeros_like(arr)
            return (arr - mn) / (mx - mn)
        
        rmse_norm = normalize(rmse)
        # Ensure all arrays same length (spectral contrast can differ by 1 frame)
        min_len = min(len(rmse_norm), len(spec_contrast_mean), len(onset_env))
        rmse_norm = rmse_norm[:min_len]
        spec_norm = normalize(spec_contrast_mean[:min_len])
        onset_norm = normalize(onset_env[:min_len])
        
        times = librosa.frames_to_time(np.arange(min_len), sr=sr, hop_length=hop_length)
        
        # ── Composite score (weighted combination) ────────
        # RMS for loudness, onset for action, spectral for variety
        composite = (rmse_norm * 0.4) + (onset_norm * 0.35) + (spec_norm * 0.25)
        
        # ── Segment extraction ────────────────────────────
        # Use adaptive threshold: mean + 0.3 * std (catches top ~30% of content)
        threshold = np.mean(composite) + 0.3 * np.std(composite)
        high_frames = composite > threshold
        
        segments = []
        current_start = None
        min_duration = 4.0  # seconds
        
        for i, is_high in enumerate(high_frames):
            if is_high:
                if current_start is None:
                    current_start = times[i]
            else:
                if current_start is not None:
                    end_time = times[i]
                    duration = end_time - current_start
                    if duration >= min_duration:
                        # Compute per-segment signal averages for diversity scoring
                        seg_start_frame = np.searchsorted(times, current_start)
                        seg_end_frame = np.searchsorted(times, end_time)
                        
                        seg_energy = float(np.mean(rmse_norm[seg_start_frame:seg_end_frame]))
                        seg_onset = float(np.mean(onset_norm[seg_start_frame:seg_end_frame]))
                        seg_spectral = float(np.mean(spec_norm[seg_start_frame:seg_end_frame]))
                        
                        segments.append({
                            'start': float(current_start),
                            'end': float(end_time),
                            'energy': seg_energy,
                            'onset': seg_onset,
                            'spectral': seg_spectral,
                            'composite': float(np.mean(composite[seg_start_frame:seg_end_frame]))
                        })
                    current_start = None
        
        # Catch trailing segment
        if current_start is not None and (times[-1] - current_start) >= min_duration:
            seg_start_frame = np.searchsorted(times, current_start)
            segments.append({
                'start': float(current_start),
                'end': float(times[-1]),
                'energy': float(np.mean(rmse_norm[seg_start_frame:])),
                'onset': float(np.mean(onset_norm[seg_start_frame:])),
                'spectral': float(np.mean(spec_norm[seg_start_frame:])),
                'composite': float(np.mean(composite[seg_start_frame:]))
            })
        
        print(f"[Audio] Found {len(segments)} interesting segments using multi-signal analysis")
        return segments, total_duration

    except Exception as e:
        print(f"Error in audio analysis: {e}")
        return [], 0.0
