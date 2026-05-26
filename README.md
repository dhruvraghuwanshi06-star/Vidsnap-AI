# Vidsnap AI 🚀

Vidsnap AI is a powerful tool that automatically converts long-form videos into viral-ready, vertical (9:16) reels using audio analysis and scene detection.

## Prerequisites

1.  **Python 3.8+**
2.  **FFmpeg**: Must be installed and added to your system PATH.
    - Windows: `winget install ffmpeg` or download from [ffmpeg.org](https://ffmpeg.org/download.html).

## Installation

1.  Clone/Download this repository.
2.  Install dependencies:
    ```bash
    pip install -r requirements.txt
    ```

## Running the App

1.  Start the Flask server:
    ```bash
    python app.py
    ```
2.  Open your browser and navigate to:
    `http://127.0.0.1:5000`

## How it Works

1.  **Upload**: Drag & drop your MP4/MOV file.
2.  **Analyze**: The AI scans for high energy (loud) moments and detects scene cuts to ensure smooth transitions.
3.  **Edit**: It automatically crops the video to 9:16 vertical format and resizes it to 1080x1920.
4.  **Download**: Get your reels instantly.

## Tech Stack

- **Backend**: Flask, Librosa (Audio), PySceneDetect (Scenes), FFmpeg (Video).
- **Frontend**: Vanilla HTML/CSS/JS (Dark Mode).

## Troubleshooting

- **FFmpeg not found**: Ensure `ffmpeg` command works in your terminal.
- **Processing slow**: Audio analysis and video rendering are CPU intensive.
