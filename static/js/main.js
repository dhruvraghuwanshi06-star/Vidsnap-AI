document.addEventListener('DOMContentLoaded', () => {
    const dropZone = document.querySelector('.upload-box');
    const fileInput = document.getElementById('file-input');
    const uploadSection = document.getElementById('upload-zone');
    const progressSection = document.getElementById('progress-section');
    const resultsSection = document.getElementById('results-section');
    const progressFill = document.getElementById('progress-fill');
    const statusMessage = document.getElementById('status-message');
    const reelsGrid = document.getElementById('reels-grid');

    // Drag and Drop
    dropZone.addEventListener('dragover', (e) => {
        e.preventDefault();
        dropZone.classList.add('dragover');
    });

    dropZone.addEventListener('dragleave', () => {
        dropZone.classList.remove('dragover');
    });

    dropZone.addEventListener('drop', (e) => {
        e.preventDefault();
        dropZone.classList.remove('dragover');
        if (e.dataTransfer.files.length) {
            handleFile(e.dataTransfer.files[0]);
        }
    });

    fileInput.addEventListener('change', (e) => {
        if (e.target.files.length) {
            handleFile(e.target.files[0]);
        }
    });

    function handleFile(file) {
        // Validate
        if (!file.type.startsWith('video/')) {
            alert('Please upload a video file.');
            return;
        }

        // Show Progress
        uploadSection.classList.add('hidden');
        progressSection.classList.remove('hidden');

        // Upload
        const formData = new FormData();
        formData.append('video', file);

        statusMessage.textContent = 'Uploading ' + file.name + '...';

        fetch('/upload', {
            method: 'POST',
            body: formData
        })
        .then(response => response.json())
        .then(data => {
            if (data.error) {
                alert(data.error);
                location.reload();
            } else {
                pollStatus(data.task_id);
            }
        })
        .catch(err => {
            console.error(err);
            alert('Upload failed.');
            location.reload();
        });
    }

    function pollStatus(taskId) {
        const intervalId = setInterval(() => {
            fetch(`/status/${taskId}`)
            .then(res => res.json())
            .then(data => {
                if (data.status === 'processing') {
                    progressFill.style.width = data.progress + '%';
                    statusMessage.textContent = data.message;
                } else if (data.status === 'completed') {
                    clearInterval(intervalId);
                    showResults(data.results);
                } else if (data.status === 'failed') {
                    clearInterval(intervalId);
                    alert('Processing failed: ' + data.message);
                    location.reload();
                }
            })
            .catch(err => console.error(err));
        }, 1000); // Poll every 1s
    }

    function showResults(filenames) {
        progressSection.classList.add('hidden');
        resultsSection.classList.remove('hidden');
        reelsGrid.innerHTML = '';

        if (filenames.length === 0) {
            reelsGrid.innerHTML = '<p>No suitable reels found :(</p>';
            return;
        }

        filenames.forEach(filename => {
            const div = document.createElement('div');
            div.className = 'reel-item';
            
            const videoUrl = `/download/${filename}`;
            
            div.innerHTML = `
                <video class="reel-video" controls src="${videoUrl}"></video>
                <a href="${videoUrl}" download class="download-btn"><i class="fa-solid fa-download"></i> Download</a>
            `;
            
            reelsGrid.appendChild(div);
        });
    }
});

function resetApp() {
    location.reload();
}
