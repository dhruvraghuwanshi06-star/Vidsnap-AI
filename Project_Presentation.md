# Project Title
VIDSNAP AI
(Automated Video Repurposing Tool)

# Team Members
[Add Team Members Here]

# Introduction
* VidSnap AI is a smart, web-based platform designed to automatically convert long videos into engaging, vertical short-form clips (like Reels, TikToks, and Shorts).
* The system helps content creators and marketers save time by automatically finding the most exciting moments, cropping the video to fit mobile screens, and adding eye-catching subtitles.
* It replaces the manual, time-consuming process of video editing with a fast, automated, and easy-to-use solution that can be accessed directly through a web browser.

# Problem Definition
* Editing long videos into multiple short clips manually takes a huge amount of time, effort, and technical skill.
* Finding the most exciting or important parts (highlights) of a long video by watching the whole thing is tedious and inefficient.
* Formatting landscape videos for mobile phones (vertical layout) usually requires manually tracking the subject so they don't go out of frame.
* Adding captions manually is very slow, but necessary because many people watch mobile videos on mute.

# Literature Survey
* Existing video editing software is often too complex for beginners, requires a powerful computer, and needs hours of manual effort.
* While some automated tools exist, they are often expensive, require monthly subscriptions, or lack the ability to intelligently find the best moments.
* Based on the study of modern needs, VidSnap AI is designed as a lightweight, simple, and efficient one-click tool that anyone can use without needing advanced editing skills.

# System Design
* The system architecture is designed to clearly separate the user interface (what the user sees) from the heavy video processing happening behind the scenes.
* **Use Case Summary:** The user (Content Creator) interacts with the system to Upload a Video, View Progress, and Download the Final Reel. The system automatically handles Analyzing the Audio, Cropping the Video, and Generating Subtitles.
* **Database/Entity Structure:** The system manages "Tasks." Each task stores information about the uploaded video, its processing status (Processing, Completed, or Failed), and the final generated clips and subtitles.
* **System Components:** The structure includes the Frontend (User Interface), the Backend (Server), and the AI Processing Pipeline (which handles audio analysis, scene detection, and subtitle generation).

# Data Flow Diagram (DFD) Concept
* The flow of data illustrates how a video moves through the VidSnap AI system:
  1. The user uploads a video file through the dashboard.
  2. The system analyzes the audio to find high-energy moments and detects visual scene changes.
  3. The system automatically generates text subtitles from the spoken words.
  4. The system crops the video into a vertical shape and burns the subtitles onto the screen.
  5. The final short video is saved, and the user is provided with a download link.

# System Requirements

* **Hardware Requirements:**
  The system requires a basic computer or laptop to access the web interface. To run the server and process videos, a standard consumer PC with at least 4 GB to 8 GB of RAM and a modern processor (like Intel i3/i5 or equivalent) is recommended. Sufficient storage space is required to save the uploaded and processed video files.
* **Software Requirements:**
  The frontend of the system is built using simple HTML, CSS, and JavaScript to create a beautiful and responsive daily-use interface. The backend server is powered by Python and Flask, which handle the heavy lifting of video processing. A standard web browser (like Google Chrome, Microsoft Edge, or Safari) is all the user needs to access the application.

# GUI (Graphical User Interface)
* The frontend of VidSnap AI is designed to provide a simple, responsive, and visually appealing interface, featuring a modern "Dark Mode" aesthetic.
* The graphical interface includes a clean dashboard where users can easily drag-and-drop their videos to upload them.
* It features a real-time progress tracker so users know exactly what step of the process their video is in (e.g., Analyzing Audio, Generating Subtitles).
* The design focuses on a "one-click" experience. By removing complicated settings and menus, both beginners and professionals can transform their videos effortlessly.

# Conclusion
THANK YOU
