FROM python:3.9-slim

# Install system dependencies including FFmpeg and OpenGL libs for OpenCV
RUN apt-get update && apt-get install -y \
    ffmpeg \
    libsm6 \
    libxext6 \
    libgl1-mesa-glx \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Copy requirement files and install Python dependencies
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy application source code
COPY . .

# Create writable upload/generate directories for Hugging Face environment
RUN mkdir -p uploads generated && chmod -R 777 uploads generated

# Expose port required by Hugging Face Spaces
EXPOSE 7860

# Run the app with gunicorn
CMD ["gunicorn", "-b", "0.0.0.0:7860", "--timeout", "120", "--workers", "2", "app:app"]
