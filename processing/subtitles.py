import os
import math
from faster_whisper import WhisperModel

# Module-level model cache — loaded once, reused across all clips
_whisper_model = None

def get_whisper_model():
    """Get or create the shared Whisper model instance."""
    global _whisper_model
    if _whisper_model is None:
        print("[Subtitles] Loading Whisper model (tiny, INT8)... this is a one-time cost")
        _whisper_model = WhisperModel("tiny", device="cpu", compute_type="int8")
        print("[Subtitles] Model loaded.")
    return _whisper_model

def transcribe_audio_to_phrases(audio_path, model=None):
    """
    Transcribes audio and returns a list of viral-style phrases.
    """
    try:
        if model is None:
            model = get_whisper_model()

        segments, info = model.transcribe(
            audio_path,
            beam_size=5,
            word_timestamps=True,
            vad_filter=True,
            vad_parameters=dict(min_silence_duration_ms=300)
        )

        all_words = []
        for segment in segments:
            if segment.words:
                for word in segment.words:
                    text = word.word.strip()
                    if text:
                        all_words.append({
                            'text': text,
                            'start': word.start,
                            'end': word.end
                        })

        if not all_words:
            print(f"[Subtitles] No words detected in {audio_path}")
            return []

        phrases = _group_words_into_phrases(all_words, max_words=4)
        return phrases

    except Exception as e:
        print(f"Error transcribing audio: {e}")
        import traceback
        traceback.print_exc()
        return []

def generate_subtitles(audio_path, output_srt_path, model=None, precomputed_phrases=None):
    """
    Generates an SRT file. Uses precomputed phrases if provided, to save time.
    """
    try:
        phrases = precomputed_phrases
        if phrases is None:
            phrases = transcribe_audio_to_phrases(audio_path, model)
        
        if not phrases:
            return False

        with open(output_srt_path, 'w', encoding='utf-8') as f:
            for i, phrase in enumerate(phrases, 1):
                start = format_timestamp(phrase['start'])
                end = format_timestamp(phrase['end'])
                text = phrase['text'].upper()
                
                f.write(f"{i}\n")
                f.write(f"{start} --> {end}\n")
                f.write(f"{text}\n\n")
        
        print(f"[Subtitles] Generated {len(phrases)} caption phrases → {output_srt_path}")
        return True

    except Exception as e:
        print(f"Error generating SRT: {e}")
        import traceback
        traceback.print_exc()
        return False


def _group_words_into_phrases(words, max_words=4, max_duration=2.5):
    if not words:
        return []
    
    phrases = []
    current_words = []
    current_start = words[0]['start']
    
    for i, word in enumerate(words):
        current_words.append(word)
        
        should_break = False
        if len(current_words) >= max_words:
            should_break = True
        elif (word['end'] - current_start) >= max_duration:
            should_break = True
        elif i + 1 < len(words):
            gap = words[i + 1]['start'] - word['end']
            if gap > 0.4 and len(current_words) >= 2:
                should_break = True
        elif i == len(words) - 1:
            should_break = True
        
        if should_break and current_words:
            phrases.append({
                'text': ' '.join(w['text'] for w in current_words),
                'start': current_start,
                'end': word['end'],
                'words': current_words
            })
            current_words = []
            if i + 1 < len(words):
                current_start = words[i + 1]['start']
    
    return phrases

def generate_ass_subtitles(phrases, output_ass_path, style_name="volt", position="center"):
    """
    Generates Advanced SubStation Alpha (.ass) animated subtitles.
    Styles: volt, velocity, impact, hormozi, mrbeast
    Position: top, center, bottom
    """
    if not phrases:
        return False
        
    width, height = 1080, 1920
    
    font_name, font_size = "Arial", 75
    primary_color = "&H00FFFFFF" 
    outline_color = "&H00000000"
    bold, italic = 1, 0
    outline, shadow = 4, 2
    alignment = 2
    
    if position == "bottom": margin_v = 420
    elif position == "top": margin_v = 1500
    else: margin_v = 960  # center
        
    if style_name == "volt":
        primary_color = "&H00DFFFFF" # light yellow base
    elif style_name == "velocity":
        italic, font_size, outline = 1, 80, 2
    elif style_name == "impact":
        font_name, font_size, outline = "Arial Black", 90, 5
    elif style_name == "hormozi":
        font_size, outline, shadow = 85, 6, 3
    elif style_name == "mrbeast":
        font_size, outline, shadow = 95, 8, 4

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


def format_timestamp(seconds):
    """Converts seconds to HH:MM:SS,mmm format for SRT."""
    hours = math.floor(seconds / 3600)
    seconds %= 3600
    minutes = math.floor(seconds / 60)
    seconds %= 60
    milliseconds = round((seconds - math.floor(seconds)) * 1000)
    seconds = math.floor(seconds)
    return f"{hours:02}:{minutes:02}:{seconds:02},{milliseconds:03}"
