# Software Requirement Specification (SRS) for Vidsnap AI

## 1. Introduction

### 1.1 Purpose
The purpose of this document is to define the functional and non-functional requirements for **Vidsnap AI**, an automated video processing tool designed to convert long-form video content into engagement-optimized, vertical (9:16) short-form reels.

### 1.2 Scope
Vidsnap AI is a web-based application that allows users to upload video files, automatically identifies high-impact moments using audio and scene analysis, provides automated editing (cropping, resizing, subtitling), and exports the final output for social media platforms.

### 1.3 Definitions, Acronyms, and Abbreviations
- **SRS**: Software Requirement Specification
- **ROI**: Region of Interest (used in cropping)
- **RMSE**: Root Mean Square Energy (audio analysis metric)
- **FFmpeg**: Multimedia framework for handling video/audio processing
- **SRT**: SubRiprocoT (subtitle file format)

---

## 2. System Description

### 2.1 Product Perspective
Vidsnap AI operates as a standalone local web application tailored for content creators, social media managers, and editors who need to repurpose content quickly.

### 2.2 User Characteristics
- **Content Creators**: Looking for fast conversion of YouTube videos to TikTok/Reels.
- **Marketers**: Need to generate snippets from webinars or long interviews.
- **Video Editors**: Use the tool to automate the rough cut capability of vertical conversion.

---

## 3. Functional Requirements

### 3.1 Video Ingestion
- **FR-01**: The system shall allow users to upload video files via a drag-and-drop interface.
- **FR-02**: The system shall support common video formats, specifically MP4 and MOV.
- **FR-03**: The system shall validate file inputs to prevent unsupported file types or corrupted data.
- **FR-04**: The system shall generate a unique Task ID for each upload to track processing status.

### 3.2 Intelligent Analysis
- **FR-05**: The system shall analyze the audio track using `Librosa` to calculate Energy (RMSE) and detect "high energy" segments (hooks) suitable for viral content.
- **FR-06**: The system shall detect scene changes to ensuring cuts happen at logical visual transitions (using `PySceneDetect`).
- **FR-07**: The system must filter segments based on a minimum duration (default: 5 seconds) to avoid jarring cuts.

### 3.3 Video Processing & Editing
- **FR-08**: The system shall automatically crop landscape (16:9) videos to vertical (9:16) format, centered on the action or ROI.
- **FR-09**: The system shall resize videos to a resolution of 1080x1920 pixels.
- **FR-10**: The system shall generate subtitles using the `Faster-Whisper` model (Quantized INT8) for high performance on CPU.
- **FR-11**: Subtitles shall be burned into the video or provided as sidecar files, stylized for "viral" appeal (e.g., uppercase, bold).

### 3.4 Dashboard & Feedback
- **FR-12**: The system shall provide a dashboard to view the status of active tasks (Processing, Completed, Failed).
- **FR-13**: The system shall display real-time progress updates (percentage and status messages) to the user via the frontend.
- **FR-14**: The system shall allow users to download the final processed video files.

---

## 4. Non-Functional Requirements

### 4.1 Performance
- **NFR-01**: The application should be able to process a 5-minute video in under 10 minutes on a standard consumer PC.
- **NFR-02**: Audio analysis should rely on optimized libraries (NumPy) to minimize overhead.

### 4.2 Usability
- **NFR-03**: The user interface shall use a "Dark Mode" aesthetic with high-contrast elements for modern appeal.
- **NFR-04**: The system requires minimal user configuration; mostly "one-click" operation.

### 4.3 Reliability
- **NFR-05**: The system must handle exceptions gracefully (e.g., corrupt video frames) and report errors to the user without crashing the server.

### 4.4 Portability & Installation
- **NFR-06**: The system shall run on Windows, requiring Python 3.8+ and FFmpeg.
- **NFR-07**: All dependencies must be installable via `pip` (requirements.txt).

---

## 5. Technology Specifications

This section details the specific technologies, libraries, and frameworks chosen for the development of Vidsnap AI, ensuring performance, compatibility, and ease of deployment.

### 5.1 Backend Technologies
- **Language**: Python 3.8+ (Chosen for its rich ecosystem of AI and multimedia libraries).
- **Web Framework**: **Flask** (Micro-framework, lightweight, easy to integrate with background threads).
- **WSGI Server**: **Gunicorn** (For production-grade request handling, though Flask dev server is used for local testing).
- **Utilities**: **Werkzeug** (WSGI utilities).

### 5.2 AI & Machine Learning Libraries
- **Speech-to-Text**: **Faster-Whisper**
    - Implementation: CTranslate2-based implementation of OpenAI's Whisper.
    - Optimization: configured to use `int8` quantization for efficient CPU inference.
- **Scene Detection**: **PySceneDetect** (with `opencv` backend)
    - Function: Detecting visual cuts to align video transitions.
- **Computer Vision**: **OpenCV-Python** (Used by PySceneDetect and for potential future frame analysis).
- **Numerical Processing**: **NumPy** (Efficient array handling for audio analysis).

### 5.3 Audio & Video Processing
- **Video Engine**: **FFmpeg** (System-level binary).
    - Interfaced via: `subprocess` or `ffmpeg-python` wrapper.
    - Role: Core engine for cropping, resizing, re-encoding, and burning subtitles.
- **Audio Analysis**: **Librosa**
    - Role: Analyzing audio energy levels (RMSE) to detect high-impact segments.
- **Audio IO**: **SoundFile** (Library for reading/writing audio files).

### 5.4 Frontend Technologies
- **Markup**: **HTML5** (Semantic structure).
- **Styling**: **CSS3** (Custom implementation for Dark Mode, Glassmorphism effects).
- **Scripting**: **Vanilla JavaScript** (ES6+)
    - Logic: Handling file uploads, polling for status updates via `fetch`, and dynamic UI updates.

### 5.5 Development & Environment
- **Package Management**: `pip` (standard Python package manager).
- **Dependency Tracking**: `requirements.txt`.
- **Version Control**: Git.

---

## 6. System Architecture

### 6.1 Architecture Overview
The system follows a **producer-consumer** pattern within a monolithic Flask application.
1.  **Web Server (Producer)**: Handles HTTP requests, file uploads, and initiates tasks.
2.  **Task Manager**: A simple in-memory dictionary-based state manager (can be upgraded to Redis).
3.  **Background Worker (Consumer)**: A threaded worker that runs the compute-intensive processing pipeline without blocking the web server.

### 6.2 Data Flow
1.  **User Client** -> **POST /upload** -> **Server** (Save File, Init Task)
2.  **Server** -> **Background Thread** -> **Pipeline**:
    *   Audio Analysis (Librosa) -> Timestamps
    *   Whisper AI -> SRT Generation
    *   FFmpeg -> Crop, Resize, Burn Subtitles
3.  **User Client** -> **(Polls) /status/<id>** -> **Server** (JSON Status)
4.  **User Client** -> **GET /download/<file>** -> **Server** (File Stream)

---

## 7. Future Enhancements (Out of Scope for v1)
- Facial tracking to keep the speaker centered in the 9:16 frame.
- User-selectable templates for subtitle styles.
- Direct integration with YouTube/TikTok APIs for auto-posting.
