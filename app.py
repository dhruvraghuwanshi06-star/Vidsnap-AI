import os
import uuid
import time
import threading
import traceback
import functools
from flask import Flask, render_template, request, jsonify, send_from_directory, session, redirect, url_for
from werkzeug.utils import secure_filename
from dotenv import load_dotenv

# Load .env file (gitignored — keeps secrets out of source control)
load_dotenv()

# ═══════════════════════════════════════════════════════
#  Configuration
# ═══════════════════════════════════════════════════════

# Toggle: True = process on Modal cloud GPU, False = process locally
USE_CLOUD = True

# Authentication — set these via environment variables (never hardcode secrets!)
ACCESS_CODE = os.environ.get('VIDSNAP_ACCESS_CODE', 'changeme')
GOOGLE_CLIENT_ID = os.environ.get('GOOGLE_CLIENT_ID', '')
GOOGLE_CLIENT_SECRET = os.environ.get('GOOGLE_CLIENT_SECRET', '')

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

app = Flask(__name__)
app.secret_key = os.environ.get('FLASK_SECRET', 'dev-secret-key-change-in-prod')
app.config['UPLOAD_FOLDER'] = os.path.join(BASE_DIR, 'uploads')
app.config['GENERATED_FOLDER'] = os.path.join(BASE_DIR, 'generated')
app.config['MAX_CONTENT_LENGTH'] = 500 * 1024 * 1024  # 500MB limit

ALLOWED_EXTENSIONS = {'mp4', 'mov', 'avi', 'mkv', 'webm'}

os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)
os.makedirs(app.config['GENERATED_FOLDER'], exist_ok=True)
print(f"[App] Generated folder: {app.config['GENERATED_FOLDER']}")

# FIX: Add ffmpeg to PATH for local processing
ffmpeg_path = r"C:\Users\dhruv\AppData\Local\Microsoft\WinGet\Packages\Gyan.FFmpeg_Microsoft.Winget.Source_8wekyb3d8bbwe\ffmpeg-8.0.1-full_build\bin"
if os.path.exists(ffmpeg_path):
    os.environ["PATH"] += os.pathsep + ffmpeg_path

# Import local processing (always available as fallback)
from processing.pipeline import run_processing_pipeline
from processing.video_editor import apply_brand_kit, get_video_info

# Import Modal cloud functions (only when USE_CLOUD=True)
if USE_CLOUD:
    try:
        import modal
        modal_cloud = modal.Function.from_name("vidsnap-ai", "process_video")
        modal_brand = modal.Function.from_name("vidsnap-ai", "apply_brand_kit_cloud")
        print("[App] Modal cloud mode ENABLED — processing will run on cloud GPU")
    except Exception as e:
        print(f"[App] Modal import failed ({e}), falling back to local processing")
        USE_CLOUD = False

# Google OAuth setup (optional — only if credentials are provided)
oauth = None
if GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET:
    try:
        from authlib.integrations.flask_client import OAuth
        oauth = OAuth(app)
        oauth.register(
            name='google',
            client_id=GOOGLE_CLIENT_ID,
            client_secret=GOOGLE_CLIENT_SECRET,
            server_metadata_url='https://accounts.google.com/.well-known/openid-configuration',
            client_kwargs={'scope': 'openid email profile'}
        )
        print("[App] Google OAuth ENABLED")
    except ImportError:
        print("[App] authlib not installed — Google login disabled. Run: pip install authlib")
        oauth = None
else:
    print("[App] Google OAuth DISABLED (no GOOGLE_CLIENT_ID set). Password gate only.")

tasks = {}


def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS


# ═══════════════════════════════════════════════════════
#  Auth: Login Required Decorator
# ═══════════════════════════════════════════════════════

def login_required(f):
    """Decorator to protect routes — redirects to /login if not authenticated."""
    @functools.wraps(f)
    def decorated(*args, **kwargs):
        if not session.get('authenticated'):
            return redirect(url_for('login'))
        return f(*args, **kwargs)
    return decorated


# ═══════════════════════════════════════════════════════
#  Auth Routes
# ═══════════════════════════════════════════════════════

@app.route('/login')
def login():
    if session.get('authenticated'):
        return redirect(url_for('generate'))
    return render_template('login.html', google_enabled=(oauth is not None))

@app.route('/auth/password', methods=['POST'])
def auth_password():
    data = request.json
    password = data.get('password', '')
    if password == ACCESS_CODE:
        session['authenticated'] = True
        session['auth_method'] = 'password'
        session['user_name'] = 'Studio User'
        return jsonify({'success': True, 'redirect': '/generate'})
    return jsonify({'success': False, 'error': 'Invalid access code'}), 401

@app.route('/auth/google')
def auth_google():
    if not oauth:
        return redirect(url_for('login', error='Google login not configured'))
    redirect_uri = url_for('auth_google_callback', _external=True)
    return oauth.google.authorize_redirect(redirect_uri)

@app.route('/auth/google/callback')
def auth_google_callback():
    if not oauth:
        return redirect(url_for('login', error='Google login not configured'))
    try:
        token = oauth.google.authorize_access_token()
        user_info = token.get('userinfo', {})
        session['authenticated'] = True
        session['auth_method'] = 'google'
        session['user_name'] = user_info.get('name', 'Google User')
        session['user_email'] = user_info.get('email', '')
        session['user_picture'] = user_info.get('picture', '')
        return redirect(url_for('generate'))
    except Exception as e:
        print(f"[Auth] Google OAuth error: {e}")
        return redirect(url_for('login', error='Google login failed. Try again.'))

@app.route('/logout')
def logout():
    session.clear()
    return redirect(url_for('landing'))


# ═══════════════════════════════════════════════════════
#  Page Routes (protected)
# ═══════════════════════════════════════════════════════

@app.route('/')
def landing():
    return render_template('landing.html')

@app.route('/generate')
@login_required
def generate():
    return render_template('generate.html')

@app.route('/dashboard')
@login_required
def dashboard():
    return render_template('dashboard.html')


@app.route('/upload', methods=['POST'])
def upload_video():
    if 'file' not in request.files:
        return jsonify({'error': 'No file part'}), 400

    file = request.files['file']
    captions_flag = request.form.get('captions') in ['on', 'true', '1', True]
    brand_kit = {
        'style': request.form.get('captionStyle', 'standard'),
        'position': request.form.get('captionPosition', 'center'),
        'font': request.form.get('font', 'Arial'),
        'color': request.form.get('color', '#FFFFFF').replace('#', ''),
        'watermark': request.form.get('watermark', '')
    }

    if file.filename == '':
        return jsonify({'error': 'No selected file'}), 400

    if not allowed_file(file.filename):
        return jsonify({
            'error': f'Invalid file type. Allowed: {", ".join(ALLOWED_EXTENSIONS)}'
        }), 400

    if file:
        filename = secure_filename(file.filename)
        task_id = str(uuid.uuid4())
        save_path = os.path.join(app.config['UPLOAD_FOLDER'], f"{task_id}_{filename}")
        file.save(save_path)

        # Validate video duration
        video_info = get_video_info(save_path)
        if video_info:
            duration = video_info.get('duration', 0)
            if duration < 5:
                os.remove(save_path)
                return jsonify({'error': 'Video is too short (minimum 5 seconds)'}), 400
            if duration > 1800:
                os.remove(save_path)
                return jsonify({'error': 'Video is too long (maximum 30 minutes)'}), 400

        tasks[task_id] = {
            'status': 'processing',
            'progress': 0,
            'message': 'Upload complete. Starting pipeline...',
            'results': [],
            'cloud': USE_CLOUD
        }

        thread = threading.Thread(
            target=background_process,
            args=(task_id, save_path, captions_flag, brand_kit),
            daemon=True
        )
        thread.start()

        return jsonify({'task_id': task_id})


# ═══════════════════════════════════════════════════════
#  Background Processing (Cloud or Local)
# ═══════════════════════════════════════════════════════

def background_process(task_id, file_path, apply_captions=True, brand_kit=None):
    """Route to cloud or local processing based on USE_CLOUD flag."""
    try:
        if USE_CLOUD:
            _process_cloud(task_id, file_path, apply_captions, brand_kit)
        else:
            _process_local(task_id, file_path, apply_captions, brand_kit)
    except Exception as e:
        traceback.print_exc()
        tasks[task_id]['status'] = 'failed'
        tasks[task_id]['message'] = str(e)


def _process_cloud(task_id, file_path, apply_captions, brand_kit=None):
    """Send video to Modal cloud for processing with live progress updates."""
    import time as _time

    # Read video bytes
    tasks[task_id]['message'] = 'Reading video file...'
    tasks[task_id]['progress'] = 5

    with open(file_path, 'rb') as f:
        video_bytes = f.read()

    file_size_mb = len(video_bytes) / (1024 * 1024)
    tasks[task_id]['message'] = f'Preparing {file_size_mb:.0f}MB for cloud upload...'
    tasks[task_id]['progress'] = 8

    # Start a timer thread that updates progress messages during the cloud call
    upload_done = threading.Event()
    cloud_phase = {'phase': 'upload'}  # mutable to track phase changes

    def progress_ticker():
        start = _time.time()
        while not upload_done.is_set():
            elapsed = int(_time.time() - start)
            phase = cloud_phase['phase']
            if phase == 'upload':
                tasks[task_id]['message'] = (
                    f'☁️ Uploading {file_size_mb:.0f}MB to cloud GPU... '
                    f'({elapsed}s elapsed)'
                )
                # Simulate progress 10-45% during upload (estimated for slow connections)
                est_progress = min(45, 10 + int(elapsed * 0.5))
                tasks[task_id]['progress'] = est_progress
            elif phase == 'processing':
                tasks[task_id]['message'] = (
                    f'⚡ Processing on cloud GPU... ({elapsed}s elapsed)'
                )
                est_progress = min(80, 50 + int((elapsed - 30) * 0.3))
                tasks[task_id]['progress'] = max(50, est_progress)

            upload_done.wait(timeout=2)  # Update every 2 seconds

    ticker = threading.Thread(target=progress_ticker, daemon=True)
    ticker.start()

    # Call Modal cloud function (this blocks until complete)
    try:
        results = modal_cloud.remote(video_bytes, apply_captions, brand_kit)
    finally:
        upload_done.set()  # Stop the progress ticker

    # Diagnostic logging for cloud results
    print(f"[Cloud] Received results: type={type(results)}, length={len(results) if results else 0}")
    if results:
        for idx, r in enumerate(results):
            vb = r.get('video_bytes')
            print(f"[Cloud] Result {idx}: type={type(r)}, "
                  f"video_bytes type={type(vb)}, "
                  f"video_bytes len={len(vb) if vb else 0}, "
                  f"keys={list(r.keys())}")

    if not results:
        tasks[task_id]['status'] = 'failed'
        tasks[task_id]['message'] = 'Cloud processing returned no results.'
        return

    # Save returned files to generated/ folder
    tasks[task_id]['message'] = 'Downloading results from cloud...'
    tasks[task_id]['progress'] = 85
    gen_folder = app.config['GENERATED_FOLDER']
    print(f"[Cloud] Saving {len(results)} results to {gen_folder}")

    generated_files = []
    for i, result in enumerate(results):
        base_name = f"reel_{int(time.time())}_{i}"
        meta = result.get('metadata', {})

        # Save video
        video_data = result.get('video_bytes')
        if not video_data:
            print(f"[Cloud] ⚠️ Clip {i} has no video_bytes, skipping")
            continue

        video_filename = f"{base_name}.mp4"
        video_path = os.path.join(gen_folder, video_filename)
        try:
            with open(video_path, 'wb') as vf:
                vf.write(video_data)
            file_size = os.path.getsize(video_path)
            print(f"[Cloud] ✅ Saved {video_filename} ({file_size} bytes) to {video_path}")
            if file_size == 0:
                print(f"[Cloud] ⚠️ {video_filename} is 0 bytes!")
                continue
        except Exception as e:
            print(f"[Cloud] ❌ Failed to save {video_filename}: {e}")
            traceback.print_exc()
            continue

        # Save SRT
        srt_filename = None
        if result.get('srt_content'):
            srt_filename = f"{base_name}.srt"
            srt_path = os.path.join(gen_folder, srt_filename)
            try:
                with open(srt_path, 'w', encoding='utf-8') as sf:
                    sf.write(result['srt_content'])
            except Exception as e:
                print(f"[Cloud] ⚠️ Failed to save SRT: {e}")
                srt_filename = None
                
        # Save JSON phrases
        if result.get('subs_json_bytes'):
            subs_json_path = os.path.join(gen_folder, f"{base_name}_subs.json")
            try:
                with open(subs_json_path, 'wb') as jf:
                    jf.write(result['subs_json_bytes'])
            except Exception as e:
                print(f"[Cloud] ⚠️ Failed to save subs JSON: {e}")

        # Save thumbnail
        thumb_filename = None
        if result.get('thumbnail_bytes'):
            thumb_filename = f"{base_name}.jpg"
            thumb_path = os.path.join(gen_folder, thumb_filename)
            try:
                with open(thumb_path, 'wb') as tf:
                    tf.write(result['thumbnail_bytes'])
            except Exception as e:
                print(f"[Cloud] ⚠️ Failed to save thumbnail: {e}")
                thumb_filename = None

        generated_files.append({
            'video': video_filename,
            'subtitle': srt_filename,
            'thumbnail': thumb_filename,
            'id': base_name,
            'start': meta.get('start', 0),
            'end': meta.get('end', 0),
            'duration': meta.get('duration', 0)
        })

        tasks[task_id]['progress'] = 85 + int((i + 1) / len(results) * 10)

    # Cleanup source file
    try:
        os.remove(file_path)
    except:
        pass

    tasks[task_id]['status'] = 'completed'
    tasks[task_id]['progress'] = 100
    tasks[task_id]['message'] = f'Done! Generated {len(generated_files)} reels on cloud GPU.'
    tasks[task_id]['results'] = generated_files


def _process_local(task_id, file_path, apply_captions, brand_kit=None):
    """Process locally (fallback when Modal is unavailable)."""
    tasks[task_id]['status'] = 'processing'

    def update_progress(percent, message):
        tasks[task_id]['progress'] = percent
        tasks[task_id]['message'] = message

    generated_files = run_processing_pipeline(
        file_path,
        app.config['GENERATED_FOLDER'],
        update_progress,
        apply_captions,
        brand_kit
    )

    tasks[task_id]['status'] = 'completed'
    tasks[task_id]['progress'] = 100
    tasks[task_id]['message'] = 'Processing complete!'
    tasks[task_id]['results'] = generated_files


# ═══════════════════════════════════════════════════════
#  API Routes
# ═══════════════════════════════════════════════════════

@app.route('/api/tasks')
def list_tasks():
    return jsonify(tasks)

@app.route('/status/<task_id>')
def get_status(task_id):
    task = tasks.get(task_id)
    if not task:
        return jsonify({'error': 'Task not found'}), 404
    return jsonify(task)

@app.route('/download/<filename>')
def download_file(filename):
    gen_folder = app.config['GENERATED_FOLDER']
    file_path = os.path.join(gen_folder, filename)
    if not os.path.exists(file_path):
        print(f"[Download] File not found: {file_path}")
        # List what IS in the generated folder for debugging
        existing = os.listdir(gen_folder) if os.path.isdir(gen_folder) else []
        print(f"[Download] Available files: {existing[:20]}")
        return f"File not found: {filename}", 404
    return send_from_directory(gen_folder, filename)


@app.route('/api/transcript/<filename>', methods=['GET', 'POST'])
def manage_transcript(filename):
    file_path = os.path.join(app.config['GENERATED_FOLDER'], secure_filename(filename))

    if request.method == 'GET':
        if not os.path.exists(file_path):
            return jsonify({'error': 'Transcript not found'}), 404
        with open(file_path, 'r', encoding='utf-8') as f:
            content = f.read()
        return jsonify({'content': content})

    elif request.method == 'POST':
        data = request.json
        content = data.get('content')
        if content is None:
            return jsonify({'error': 'No content provided'}), 400
        with open(file_path, 'w', encoding='utf-8') as f:
            f.write(content)
        return jsonify({'success': True})


@app.route('/api/apply_brand_kit/<video_filename>', methods=['POST'])
def apply_brand(video_filename):
    data = request.json
    srt_filename = data.get('srt_filename')
    font = data.get('font', 'Arial')
    color = data.get('color', 'FFFFFF').replace('#', '')
    watermark = data.get('watermark', '')
    caption_style = data.get('captionStyle', 'standard').lower()
    caption_position = data.get('captionPosition', 'center').lower()

    video_path = os.path.join(app.config['GENERATED_FOLDER'], secure_filename(video_filename))
    srt_path = os.path.join(app.config['GENERATED_FOLDER'], secure_filename(srt_filename)) if srt_filename else None

    # Dynamically generate .ass file before application if an animated style is chosen
    if srt_path and caption_style != 'standard':
        base_name = srt_filename.replace('.srt', '')
        subs_json_path = os.path.join(app.config['GENERATED_FOLDER'], f"{base_name}_subs.json")
        ass_path = os.path.join(app.config['GENERATED_FOLDER'], f"{base_name}_{caption_style}.ass")
        
        if os.path.exists(subs_json_path):
            import json
            from processing.subtitles import generate_ass_subtitles
            try:
                with open(subs_json_path, 'r', encoding='utf-8') as f:
                    phrases = json.load(f)
                if generate_ass_subtitles(phrases, ass_path, caption_style, caption_position):
                    srt_path = ass_path
            except Exception as e:
                print(f"Error generating ASS file: {e}")
                traceback.print_exc()

    if not os.path.exists(video_path):
        return jsonify({'error': 'Video not found'}), 404

    branded_filename = f"branded_{video_filename}"
    branded_path = os.path.join(app.config['GENERATED_FOLDER'], branded_filename)

    if USE_CLOUD:
        # ── Cloud brand kit ──
        try:
            with open(video_path, 'rb') as vf:
                video_bytes = vf.read()

            srt_content = ""
            if srt_path and os.path.exists(srt_path):
                with open(srt_path, 'r', encoding='utf-8') as sf:
                    srt_content = sf.read()

            branded_bytes = modal_brand.remote(video_bytes, srt_content, font, color, watermark)

            if branded_bytes and len(branded_bytes) > 0:
                with open(branded_path, 'wb') as bf:
                    bf.write(branded_bytes)
                return jsonify({'success': True, 'branded_video': branded_filename})
            else:
                return jsonify({'error': 'Cloud rendering returned empty result'}), 500

        except Exception as e:
            print(f"Cloud brand kit error: {e}")
            traceback.print_exc()
            return jsonify({'error': f'Cloud error: {str(e)}'}), 500
    else:
        # ── Local brand kit ──
        success = apply_brand_kit(
            input_mp4=video_path,
            srt_path=srt_path,
            output_mp4=branded_path,
            font_name=font,
            hex_color=color,
            watermark=watermark
        )

        if success:
            return jsonify({'success': True, 'branded_video': branded_filename})
        else:
            return jsonify({'error': 'Failed to apply brand kit'}), 500


if __name__ == '__main__':
    app.run(debug=True, port=5000)
