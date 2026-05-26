// dashboard.js — Video Grid + Caption Editor + Brand Kit

document.addEventListener('DOMContentLoaded', () => {
    const grid = document.querySelector('.project-grid');
    if (!grid) return;

    grid.innerHTML = '';

    function fetchTasks() {
        fetch('/api/tasks')
            .then(response => response.json())
            .then(tasks => {
                const taskIds = Object.keys(tasks).reverse();

                if (taskIds.length === 0) {
                    if (grid.innerHTML.trim() === '' || grid.querySelector('.empty-state')) {
                        grid.innerHTML = `
                            <div class="empty-state">
                                <i class="fa-solid fa-cloud-arrow-up"></i>
                                <p>No projects yet. Create one!</p>
                                <a href="/generate" class="empty-state-cta">
                                    <i class="fa-solid fa-plus"></i> Create Your First Reel
                                </a>
                            </div>
                        `;
                    }
                    return;
                }

                const emptyState = grid.querySelector('.empty-state');
                if (emptyState) emptyState.remove();

                taskIds.forEach(id => {
                    const task = tasks[id];

                    if (task.status === 'completed' && task.results && task.results.length > 0) {
                        let processingCard = document.getElementById(`card-${id}`);
                        if (processingCard) processingCard.remove();

                        for (let idx = task.results.length - 1; idx >= 0; idx--) {
                            const res = task.results[idx];
                            const resultCardId = `card-${id}-${idx}`;
                            if (!document.getElementById(resultCardId)) {
                                grid.prepend(createCompletedCard(resultCardId, res, idx + 1));
                            }
                        }
                    } else {
                        let card = document.getElementById(`card-${id}`);
                        if (!card) {
                            card = createCard(id, task);
                            grid.prepend(card);
                        } else {
                            updateCard(card, id, task);
                        }
                    }
                });
            })
            .catch(err => console.error("Error polling tasks:", err));
    }

    // ── Completed Card: always shows a <video> element ──
    function createCompletedCard(cardId, result, reelNumber) {
        const { video: videoFilename, subtitle: srtFilename, duration } = result;
        const durationStr = duration ? `${duration}s` : '';
        const videoId = `vid-${cardId}`;

        const div = document.createElement('div');
        div.className = 'video-card';
        div.id = cardId;
        div.dataset.status = 'completed';
        div.dataset.videoFile = videoFilename;
        div.dataset.srtFile = srtFilename || '';

        div.innerHTML = `
            <div class="thumbnail-container">
                <video id="${videoId}" src="/download/${videoFilename}" controls preload="metadata"
                       style="width:100%;height:100%;object-fit:contain;background:#000;"></video>
                <span class="status-badge" style="color: #00ff88;">● Ready</span>
            </div>
            <div class="card-info">
                <div class="card-info-header">
                    <div>
                        <h3>Viral Reel #${reelNumber}</h3>
                        <p class="card-subtitle">AI Cut${durationStr ? ' · ' + durationStr : ''}</p>
                    </div>
                    <a href="/download/${videoFilename}" download class="download-btn" title="Download">
                        <i class="fa-solid fa-download"></i>
                    </a>
                </div>
                <div class="card-actions">
                    ${srtFilename
                ? `<button onclick="openCaptionEditor('${videoFilename}', '${srtFilename}', '${videoId}')" class="btn-card-action">
                                <i class="fa-solid fa-closed-captioning"></i> Captions
                           </button>`
                : ''}
                    <button onclick="openBrandModal('${videoFilename}', '${srtFilename || ''}', '${videoId}')" class="btn-card-brand">
                        <i class="fa-solid fa-wand-magic-sparkles"></i> Brand Kit
                    </button>
                </div>
            </div>
        `;
        return div;
    }

    function createCard(id, task) {
        const div = document.createElement('div');
        div.className = 'video-card';
        div.id = `card-${id}`;
        div.dataset.status = task.status;
        div.innerHTML = getCardContent(id, task);
        return div;
    }

    function updateCard(card, id, task) {
        if (card.dataset.status !== task.status ||
            (task.status === 'processing' && card.dataset.progress !== String(task.progress))) {
            card.innerHTML = getCardContent(id, task);
            card.dataset.status = task.status;
            card.dataset.progress = task.progress;
        }
    }

    function getCardContent(id, task) {
        if (task.status === 'processing') {
            return `
                <div class="thumbnail-container processing-visual">
                    <div class="loader-spinner"></div>
                    <p class="processing-label">Processing...</p>
                    <div class="progress-bar-container">
                        <div class="progress-bar-fill" style="width: ${task.progress || 0}%"></div>
                    </div>
                    <span class="progress-pct">${task.progress || 0}%</span>
                </div>
                <div class="card-info">
                   <h3>PROCESSING</h3>
                   <p>${task.message || 'Initializing...'}</p>
                </div>
            `;
        } else {
            return `
                <div class="thumbnail-container error-visual">
                    <i class="fa-solid fa-circle-exclamation"></i>
                    <p>Failed</p>
                </div>
                <div class="card-info">
                    <h3 style="color: #ff4d4d;">Error</h3>
                    <p style="font-size: 0.72rem;">${task.message}</p>
                </div>
            `;
        }
    }

    fetchTasks();
    setInterval(fetchTasks, 3000);
});


// ═══════════════════════════════════════════════════════
//  Global State
// ═══════════════════════════════════════════════════════
let currentVideoFilename = null;
let currentSrtFilename = null;
let currentVideoPlayerId = null;


// ═══════════════════════════════════════════════════════
//  Caption Editor (Transcript + Burn into Video)
// ═══════════════════════════════════════════════════════

window.openCaptionEditor = function (videoFilename, srtFilename, videoPlayerId) {
    currentVideoFilename = videoFilename;
    currentSrtFilename = srtFilename;
    currentVideoPlayerId = videoPlayerId;

    const editor = document.getElementById('srt-editor');
    editor.value = 'Loading captions...';
    document.getElementById('transcript-modal').style.display = 'flex';

    fetch(`/api/transcript/${srtFilename}`)
        .then(res => res.json())
        .then(data => {
            editor.value = data.content || 'No captions found.';
        })
        .catch(() => {
            editor.value = 'Failed to load captions.';
        });
};

// Save SRT changes
document.getElementById('save-srt').addEventListener('click', () => {
    const content = document.getElementById('srt-editor').value;
    const btn = document.getElementById('save-srt');
    btn.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i> Saving...';
    btn.disabled = true;

    fetch(`/api/transcript/${currentSrtFilename}`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ content })
    })
        .then(res => res.json())
        .then(data => {
            if (data.success) {
                btn.innerHTML = '<i class="fa-solid fa-check"></i> Saved!';
                setTimeout(() => {
                    btn.innerHTML = '<i class="fa-solid fa-floppy-disk"></i> Save Changes';
                    btn.disabled = false;
                }, 1500);
            } else {
                alert('Failed to save');
                btn.innerHTML = '<i class="fa-solid fa-floppy-disk"></i> Save Changes';
                btn.disabled = false;
            }
        })
        .catch(() => {
            alert('Network error while saving');
            btn.innerHTML = '<i class="fa-solid fa-floppy-disk"></i> Save Changes';
            btn.disabled = false;
        });
});

// Burn Captions into Video (uses brand kit API with default styling)
document.getElementById('burn-captions').addEventListener('click', () => {
    // First save any edits
    const content = document.getElementById('srt-editor').value;
    const btn = document.getElementById('burn-captions');
    const originalText = btn.innerHTML;
    btn.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i> Rendering with captions...';
    btn.disabled = true;

    // Save first, then render
    fetch(`/api/transcript/${currentSrtFilename}`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ content })
    })
        .then(() => {
            // Now render with captions burned in (default white Arial)
            return fetch(`/api/apply_brand_kit/${currentVideoFilename}`, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({
                    srt_filename: currentSrtFilename,
                    font: 'Arial',
                    color: 'FFFFFF',
                    watermark: ''
                })
            });
        })
        .then(res => res.json())
        .then(data => {
            if (data.success && data.branded_video) {
                updateVideoPlayer(data.branded_video, 'Captioned');
                document.getElementById('transcript-modal').style.display = 'none';
            } else {
                alert('Error: ' + (data.error || 'Rendering failed'));
            }
        })
        .catch(err => {
            console.error(err);
            alert('Server error while rendering.');
        })
        .finally(() => {
            btn.innerHTML = originalText;
            btn.disabled = false;
        });
});


// ═══════════════════════════════════════════════════════
//  Brand Kit Modal
// ═══════════════════════════════════════════════════════

window.openBrandModal = function (videoFilename, srtFilename, videoPlayerId) {
    currentVideoFilename = videoFilename;
    currentSrtFilename = srtFilename;
    currentVideoPlayerId = videoPlayerId;
    document.getElementById('brand-kit-modal').style.display = 'flex';

    // Sync color picker ↔ text
    const picker = document.getElementById('brand-color-picker');
    const text = document.getElementById('brand-color-text');

    // Remove old listeners to prevent stacking
    const newPicker = picker.cloneNode(true);
    picker.parentNode.replaceChild(newPicker, picker);
    const newText = text.cloneNode(true);
    text.parentNode.replaceChild(newText, text);

    document.getElementById('brand-color-picker').addEventListener('input', e => {
        document.getElementById('brand-color-text').value = e.target.value.toUpperCase();
    });
    document.getElementById('brand-color-text').addEventListener('input', e => {
        if (e.target.value.match(/^#[0-9A-Fa-f]{6}$/)) {
            document.getElementById('brand-color-picker').value = e.target.value;
        }
    });
};

document.getElementById('apply-brand').addEventListener('click', () => {
    const font = document.getElementById('brand-font').value;
    const color = document.getElementById('brand-color-picker').value;
    const watermark = document.getElementById('brand-watermark').value;
    const captionStyle = document.getElementById('brand-caption-style').value;
    const captionPosition = document.getElementById('brand-caption-pos').value;

    const btn = document.getElementById('apply-brand');
    const originalText = btn.innerHTML;
    btn.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i> Rendering... (may take ~15s)';
    btn.disabled = true;

    fetch(`/api/apply_brand_kit/${currentVideoFilename}`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
            srt_filename: currentSrtFilename,
            font,
            color,
            watermark,
            captionStyle,
            captionPosition
        })
    })
        .then(res => res.json())
        .then(data => {
            if (data.success && data.branded_video) {
                updateVideoPlayer(data.branded_video, 'Branded');
                document.getElementById('brand-kit-modal').style.display = 'none';
            } else {
                alert('Error: ' + (data.error || 'Rendering failed'));
            }
        })
        .catch(err => {
            console.error(err);
            alert('Server error while rendering.');
        })
        .finally(() => {
            btn.innerHTML = originalText;
            btn.disabled = false;
        });
});


// ═══════════════════════════════════════════════════════
//  Shared Helpers
// ═══════════════════════════════════════════════════════

function updateVideoPlayer(newVideoFilename, label) {
    /**
     * Updates the video player and download link on the card
     * after brand kit / caption burn-in renders a new file.
     */
    const player = document.getElementById(currentVideoPlayerId);
    if (player) {
        // Update video source
        player.src = `/download/${newVideoFilename}`;
        player.load();
        player.play().catch(() => { }); // autoplay may be blocked

        // Update download link
        const card = player.closest('.video-card');
        if (card) {
            const downloadBtn = card.querySelector('.download-btn');
            if (downloadBtn) {
                downloadBtn.href = `/download/${newVideoFilename}`;
                downloadBtn.title = `Download ${label} Video`;
            }

            // Update subtitle text
            const subtitle = card.querySelector('.card-subtitle');
            if (subtitle) {
                subtitle.innerHTML = `<span style="color:#00ff88;"><i class="fa-solid fa-check-circle"></i> ${label}</span>`;
            }

            // Update data attributes for future operations
            card.dataset.videoFile = newVideoFilename;
        }
    }
}


// ── Close modals ─────────────────────────────────────
document.querySelectorAll('.close-modal, #cancel-srt, #cancel-brand').forEach(btn => {
    btn.addEventListener('click', () => {
        document.getElementById('transcript-modal').style.display = 'none';
        document.getElementById('brand-kit-modal').style.display = 'none';
    });
});

// Close modals on backdrop click
document.querySelectorAll('.modal-overlay').forEach(overlay => {
    overlay.addEventListener('click', e => {
        if (e.target === overlay) {
            overlay.style.display = 'none';
        }
    });
});
