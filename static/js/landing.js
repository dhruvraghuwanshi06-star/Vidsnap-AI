// IMAGE SEQUENCE SCROLLYTELLING
console.log("Initializing Image Sequence Engine...");

const canvas = document.getElementById("hero-canvas");
const context = canvas.getContext("2d");
const loader = document.getElementById("loader");
const loaderPercent = document.getElementById("load-percent");

// CONFIG
const frameCount = 192;
const fps = 30; // Not used for scroll, but for math if needed
const currentFrame = index =>
    `/static/assets/sequence/${(index + 1).toString().padStart(5, '0')}.jpg`;

const images = [];
const sequenceState = {
    frame: 0
};

// 1. PRELOADER
let loadedCount = 0;

function updateLoader() {
    loadedCount++;
    const percent = Math.round((loadedCount / frameCount) * 100);
    if (loaderPercent) loaderPercent.innerText = percent + "%";

    if (loadedCount === frameCount) {
        // All loaded
        gsap.to(loader, {
            opacity: 0, duration: 0.5, onComplete: () => {
                loader.style.display = 'none';
            }
        });
        initScrollTrigger();
    }
}

// Start Loading
for (let i = 0; i < frameCount; i++) {
    const img = new Image();
    img.src = currentFrame(i);
    img.onload = updateLoader;
    // Handle error just in case, count it anyway to avoid hang
    img.onerror = updateLoader;
    images.push(img);
}


// 2. RENDER LOGIC
// 2. RENDER LOGIC
// We render the image to 'cover' the canvas while maintaining aspect ratio
function render() {
    const img = images[sequenceState.frame];
    if (!img) return;

    // HIGH DPI SUPPORT: Fixes "Low Quality" Blur
    // Limit to 2x (common max) to prevent excessive memory/GPU usage on very high density screens
    const dpr = Math.min(window.devicePixelRatio || 1, 2);

    // Set actual canvas size (pixels)
    canvas.width = window.innerWidth * dpr;
    canvas.height = window.innerHeight * dpr;

    // Set CSS size (screen coordinates)
    canvas.style.width = window.innerWidth + 'px';
    canvas.style.height = window.innerHeight + 'px';

    const ctx = context;
    // Clearing needs to account for previous transforms, but setting width/height resets context state automatically
    // So we don't strictly need setTransform here if we just resized, but good practice if animation loop changes
    ctx.scale(dpr, dpr);

    // Note: No need to clearRect if we draw over everything, but safer if aspect ratio leaves gaps
    ctx.clearRect(0, 0, window.innerWidth, window.innerHeight);

    // Calculate Aspect Ratio "Cover" Logic
    const hRatio = window.innerWidth / img.width;
    const vRatio = window.innerHeight / img.height;
    const ratio = Math.max(hRatio, vRatio); // Max = Cover, Min = Contain

    const centerShift_x = (window.innerWidth - img.width * ratio) / 2;
    const centerShift_y = (window.innerHeight - img.height * ratio) / 2;

    ctx.drawImage(
        img,
        0, 0, img.width, img.height,
        centerShift_x, centerShift_y, img.width * ratio, img.height * ratio
    );
}


// 3. SCROLL INTEGRATION
function initScrollTrigger() {
    if (typeof gsap !== 'undefined' && typeof ScrollTrigger !== 'undefined') {
        gsap.registerPlugin(ScrollTrigger);

        ScrollTrigger.create({
            trigger: ".scroll-container",
            start: "top top",
            end: "bottom bottom",
            scrub: 0.5, // Slight smoothing for frame jumping
            onUpdate: self => {
                // Map scroll 0-1 to frame 0-191
                // Clamp to avoid index out of bounds
                const frameIndex = Math.min(
                    frameCount - 1,
                    Math.ceil(self.progress * (frameCount - 1))
                );

                // Only render if changed
                if (sequenceState.frame !== frameIndex) {
                    sequenceState.frame = frameIndex;
                    requestAnimationFrame(render);
                }
            }
        });

        // Initial Draw
        render();
    }
}

// 4. RESPONSIVENESS
window.addEventListener('resize', () => {
    requestAnimationFrame(render);
});

// Force check in case of fast load (though logic handles it)
if (images.length === frameCount && loadedCount === frameCount) {
    initScrollTrigger();
}
// 4. NAVBAR SCROLL EFFECT
const navbar = document.getElementById('main-nav');
if (navbar) {
    window.addEventListener('scroll', () => {
        if (window.scrollY > 80) {
            navbar.classList.add('scrolled');
        } else {
            navbar.classList.remove('scrolled');
        }
    });
}

// 5. SCROLL REVEAL — Features Section
const featureCards = document.querySelectorAll('.feature-card');
if (featureCards.length > 0) {
    const observer = new IntersectionObserver((entries) => {
        entries.forEach((entry, i) => {
            if (entry.isIntersecting) {
                entry.target.style.animationDelay = `${i * 0.15}s`;
                entry.target.classList.add('animate-fade-up');
                observer.unobserve(entry.target);
            }
        });
    }, { threshold: 0.15 });

    featureCards.forEach(card => observer.observe(card));
}
