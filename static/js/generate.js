document.addEventListener('DOMContentLoaded', () => {
    const fileInput = document.getElementById('file');
    const fileZone = document.querySelector('.file-zone');
    const zoneContent = document.querySelector('.zone-content');
    const form = document.querySelector('form');
    const submitBtn = document.querySelector('.btn-generate');

    const MAX_SIZE_MB = 500;
    const ALLOWED_TYPES = ['video/mp4', 'video/quicktime', 'video/x-msvideo', 'video/x-matroska', 'video/webm'];
    const ALLOWED_EXTS = ['.mp4', '.mov', '.avi', '.mkv', '.webm'];

    // ── 1. File Selection Feedback ───────────────────────
    fileInput.addEventListener('change', () => {
        if (fileInput.files.length > 0) {
            handleFileSelected(fileInput.files[0]);
        }
    });

    // ── 2. Drag & Drop ──────────────────────────────────
    fileZone.addEventListener('dragenter', (e) => {
        e.preventDefault();
        fileZone.classList.add('dragover');
    });

    fileZone.addEventListener('dragover', (e) => {
        e.preventDefault();
        fileZone.classList.add('dragover');
    });

    fileZone.addEventListener('dragleave', (e) => {
        e.preventDefault();
        // Only remove class if we're leaving the zone entirely
        if (!fileZone.contains(e.relatedTarget)) {
            fileZone.classList.remove('dragover');
        }
    });

    fileZone.addEventListener('drop', (e) => {
        e.preventDefault();
        fileZone.classList.remove('dragover');

        const files = e.dataTransfer.files;
        if (files.length > 0) {
            const file = files[0];
            if (validateFile(file)) {
                // Manually set the file input (for FormData)
                const dt = new DataTransfer();
                dt.items.add(file);
                fileInput.files = dt.files;
                handleFileSelected(file);
            }
        }
    });

    // ── 3. File Validation ──────────────────────────────
    function validateFile(file) {
        // Check type
        const ext = '.' + file.name.split('.').pop().toLowerCase();
        if (!ALLOWED_TYPES.includes(file.type) && !ALLOWED_EXTS.includes(ext)) {
            showError(`Invalid file type. Allowed: ${ALLOWED_EXTS.join(', ')}`);
            return false;
        }

        // Check size
        const sizeMB = file.size / (1024 * 1024);
        if (sizeMB > MAX_SIZE_MB) {
            showError(`File too large (${sizeMB.toFixed(0)}MB). Maximum: ${MAX_SIZE_MB}MB`);
            return false;
        }

        return true;
    }

    function showError(msg) {
        zoneContent.innerHTML = `
            <i class="fa-solid fa-circle-exclamation" style="color: #ff4d4d; font-size: 2.5rem; margin-bottom: 12px;"></i>
            <p class="zone-title" style="color: #ff4d4d;">${msg}</p>
            <p class="zone-hint">Click to try another file</p>
        `;
        fileZone.style.borderColor = '#ff4d4d';
        fileZone.style.background = 'rgba(255, 77, 77, 0.05)';
    }

    // ── 4. File Selected UI ─────────────────────────────
    function handleFileSelected(file) {
        if (!validateFile(file)) return;

        const sizeMB = (file.size / (1024 * 1024)).toFixed(1);
        zoneContent.innerHTML = `
            <i class="fa-solid fa-file-video" style="color: var(--accent-cyan); font-size: 2.5rem; margin-bottom: 12px;"></i>
            <p class="zone-title">${file.name}</p>
            <p class="zone-hint">${sizeMB} MB — Ready to generate</p>
        `;
        fileZone.style.borderColor = 'var(--accent-cyan)';
        fileZone.style.background = 'rgba(0, 212, 255, 0.06)';
        fileZone.style.boxShadow = '0 0 20px rgba(0, 212, 255, 0.08) inset';
    }

    // ── 5. Form Submission (AJAX with progress) ─────────
    form.addEventListener('submit', async (e) => {
        e.preventDefault();

        const file = fileInput.files[0];
        if (!file) {
            showError('Please select a video file first.');
            return;
        }

        if (!validateFile(file)) return;

        // Loading state
        const originalText = submitBtn.innerHTML;
        submitBtn.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i> Uploading...';
        submitBtn.disabled = true;

        const formData = new FormData(form);

        try {
            const response = await fetch('/upload', {
                method: 'POST',
                body: formData
            });

            const data = await response.json();

            if (response.ok) {
                submitBtn.innerHTML = '<i class="fa-solid fa-check"></i> Redirecting...';
                window.location.href = '/dashboard';
            } else {
                showError(data.error || 'Upload failed');
                submitBtn.innerHTML = originalText;
                submitBtn.disabled = false;
            }
        } catch (error) {
            console.error('Upload error:', error);
            showError('Network error. Please try again.');
            submitBtn.innerHTML = originalText;
            submitBtn.disabled = false;
        }
    });
});
