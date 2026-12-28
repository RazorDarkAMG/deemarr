// Homepage Animations JavaScript for Deemon Remote

document.addEventListener('DOMContentLoaded', function() {
    
    // === IMAGE LOADING ANIMATIONS ===
    function handleImageLoading() {
        const images = document.querySelectorAll('.avatar, .thumb');
        
        images.forEach(img => {
            // Immediately show images, don't wait for load
            img.classList.add('loaded');
            
            // Handle broken images
            img.addEventListener('error', function() {
                console.log('Image failed to load:', this.src);
                this.style.background = 'linear-gradient(135deg, #333, #555)';
                this.style.position = 'relative';
                this.src = ''; // Clear broken src
                
                // Add music note fallback
                if (!this.querySelector('.fallback-icon')) {
                    const icon = document.createElement('div');
                    icon.className = 'fallback-icon';
                    icon.innerHTML = '🎵';
                    icon.style.cssText = `
                        position: absolute;
                        top: 50%;
                        left: 50%;
                        transform: translate(-50%, -50%);
                        font-size: 2rem;
                        opacity: 0.5;
                    `;
                    this.parentElement.appendChild(icon);
                }
            });
            
            // Debug logging
            if (!img.src || img.src === '') {
                console.log('Image has no src:', img);
            }
        });
    }
    
    // === STAGGERED ANIMATIONS ===
    function setupStaggeredAnimations() {
        // Add CSS custom properties for stagger delays
        const gridItems = document.querySelectorAll('.grid .tile');
        gridItems.forEach((item, index) => {
            item.style.setProperty('--i', index);
        });
        
        const albumCards = document.querySelectorAll('.album-row .album-card');
        albumCards.forEach((card, index) => {
            card.style.setProperty('--i', index);
        });
        
        const avatarCards = document.querySelectorAll('.avatar-row .avatar-card');
        avatarCards.forEach((card, index) => {
            card.style.setProperty('--i', index);
        });
    }
    
    // === INTERSECTION OBSERVER FOR SCROLL ANIMATIONS ===
    function setupScrollAnimations() {
        const observerOptions = {
            threshold: 0.1,
            rootMargin: '0px 0px -50px 0px'
        };
        
        const observer = new IntersectionObserver((entries) => {
            entries.forEach(entry => {
                if (entry.isIntersecting) {
                    entry.target.classList.add('scroll-reveal');
                    observer.unobserve(entry.target);
                }
            });
        }, observerOptions);
        
        // Observe sections that should animate on scroll
        const sections = document.querySelectorAll('.section');
        sections.forEach(section => {
            observer.observe(section);
        });
    }
    
    // === PARALLAX EFFECT FOR HERO ===
    function setupParallaxEffect() {
        const hero = document.querySelector('.hero[data-parallax]');
        if (!hero) return;
        
        let ticking = false;
        
        function updateParallax() {
            const scrolled = window.pageYOffset;
            const parallaxElement = hero.querySelector('.hero-bg');
            
            if (parallaxElement) {
                const speed = 0.5;
                parallaxElement.style.transform = `translateY(${scrolled * speed}px)`;
            }
            
            ticking = false;
        }
        
        function requestParallaxUpdate() {
            if (!ticking) {
                requestAnimationFrame(updateParallax);
                ticking = true;
            }
        }
        
        window.addEventListener('scroll', requestParallaxUpdate, { passive: true });
    }
    
    // === MOUSE TRACKING FOR CARDS ===
    function setupMouseTracking() {
        const cards = document.querySelectorAll('.avatar-card, .album-card, .playlist-card, .tile');
        
        cards.forEach(card => {
            card.addEventListener('mousemove', function(e) {
                const rect = this.getBoundingClientRect();
                const x = e.clientX - rect.left;
                const y = e.clientY - rect.top;
                
                const centerX = rect.width / 2;
                const centerY = rect.height / 2;
                
                const rotateX = (y - centerY) / centerY * -10;
                const rotateY = (x - centerX) / centerX * 10;
                
                this.style.transform = `
                    translateY(-8px) 
                    rotateX(${rotateX}deg) 
                    rotateY(${rotateY}deg) 
                    scale(1.02)
                `;
            });
            
            card.addEventListener('mouseleave', function() {
                this.style.transform = '';
            });
        });
    }
    
    // === TICKER PAUSE ON HOVER ===
    function setupTickerInteraction() {
        const ticker = document.querySelector('.ticker');
        if (!ticker) return;
        
        const track = ticker.querySelector('.track');
        
        ticker.addEventListener('mouseenter', () => {
            track.style.animationPlayState = 'paused';
        });
        
        ticker.addEventListener('mouseleave', () => {
            track.style.animationPlayState = 'running';
        });
    }
    
    // === BUTTON RIPPLE EFFECTS ===
    function setupRippleEffects() {
        const buttons = document.querySelectorAll('.btn, .pill-btn, .mini');
        
        buttons.forEach(button => {
            button.addEventListener('click', function(e) {
                const ripple = document.createElement('span');
                const rect = this.getBoundingClientRect();
                const size = Math.max(rect.width, rect.height);
                const x = e.clientX - rect.left - size / 2;
                const y = e.clientY - rect.top - size / 2;
                
                ripple.style.cssText = `
                    position: absolute;
                    width: ${size}px;
                    height: ${size}px;
                    left: ${x}px;
                    top: ${y}px;
                    background: rgba(255, 255, 255, 0.3);
                    border-radius: 50%;
                    transform: scale(0);
                    animation: ripple-animation 0.6s ease-out;
                    pointer-events: none;
                `;
                
                this.appendChild(ripple);
                
                setTimeout(() => {
                    ripple.remove();
                }, 600);
            });
        });
        
        // Add ripple animation CSS
        if (!document.querySelector('#ripple-styles')) {
            const style = document.createElement('style');
            style.id = 'ripple-styles';
            style.textContent = `
                @keyframes ripple-animation {
                    to {
                        transform: scale(4);
                        opacity: 0;
                    }
                }
            `;
            document.head.appendChild(style);
        }
    }
    
    // === SMOOTH SCROLLING FOR HORIZONTAL CONTAINERS ===
    function setupSmoothHorizontalScroll() {
        const scrollContainers = document.querySelectorAll('.scroll-x');
        
        scrollContainers.forEach(container => {
            let isScrolling = false;
            
            container.addEventListener('wheel', function(e) {
                if (Math.abs(e.deltaX) > Math.abs(e.deltaY)) return; // Already horizontal
                
                e.preventDefault();
                
                if (!isScrolling) {
                    isScrolling = true;
                    
                    const scrollAmount = e.deltaY * 2;
                    this.scrollBy({
                        left: scrollAmount,
                        behavior: 'smooth'
                    });
                    
                    setTimeout(() => {
                        isScrolling = false;
                    }, 100);
                }
            }, { passive: false });
        });
    }
    
    // === PERFORMANCE OPTIMIZATION ===
    function optimizeAnimations() {
        // Reduce animations on low-performance devices
        if (navigator.hardwareConcurrency && navigator.hardwareConcurrency < 4) {
            document.body.classList.add('reduced-animations');
        }
        
        // Pause animations when tab is not visible
        document.addEventListener('visibilitychange', function() {
            const animations = document.querySelectorAll('.ticker .track');
            animations.forEach(anim => {
                if (document.hidden) {
                    anim.style.animationPlayState = 'paused';
                } else {
                    anim.style.animationPlayState = 'running';
                }
            });
        });
    }
    
    // === LOADING ANIMATION CLEANUP ===
    function cleanupLoadingAnimations() {
        // Remove skeleton animations once content is loaded
        setTimeout(() => {
            const skeletons = document.querySelectorAll('.skeleton');
            skeletons.forEach(skeleton => {
                if (skeleton.closest('[data-skeleton-imgs]')) {
                    const hasRealContent = skeleton.parentElement.querySelectorAll(':not(.skeleton)').length > 0;
                    if (hasRealContent) {
                        skeleton.style.display = 'none';
                    }
                }
            });
        }, 2000);
    }
    
    // === INITIALIZE ALL ANIMATIONS ===
    function initializeAnimations() {
        // Check for reduced motion preference
        const prefersReducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
        
        if (prefersReducedMotion) {
            document.body.classList.add('reduced-motion');
            return; // Skip most animations
        }
        
        handleImageLoading();
        setupStaggeredAnimations();
        setupScrollAnimations();
        setupParallaxEffect();
        setupMouseTracking();
        setupTickerInteraction();
        setupRippleEffects();
        setupSmoothHorizontalScroll();
        optimizeAnimations();
        cleanupLoadingAnimations();
        
        // Add a class to indicate animations are ready
        document.body.classList.add('animations-ready');
    }
    
    // === AUTO-REFRESH TICKER WITH ANIMATION ===
    function enhanceTickerRefresh() {
        const originalRefreshTicker = window.refreshTicker;
        if (typeof originalRefreshTicker === 'function') {
            window.refreshTicker = function() {
                const ticker = document.getElementById('dynamicTicker');
                if (!ticker) return;
                
                const track = ticker.querySelector('.track');
                
                // Fade out
                track.style.opacity = '0';
                track.style.transform = 'translateY(10px)';
                
                setTimeout(() => {
                    // Call original function
                    originalRefreshTicker();
                    
                    // Fade in
                    track.style.opacity = '1';
                    track.style.transform = 'translateY(0)';
                }, 300);
            };
        }
    }
    
    // Initialize everything
    initializeAnimations();
    enhanceTickerRefresh();
    
    // Re-initialize on dynamic content updates
    const observer = new MutationObserver((mutations) => {
        mutations.forEach((mutation) => {
            if (mutation.type === 'childList' && mutation.addedNodes.length > 0) {
                // Check if new images were added
                const newImages = Array.from(mutation.addedNodes).filter(node => 
                    node.nodeType === 1 && 
                    (node.matches('.avatar, .thumb') || node.querySelector('.avatar, .thumb'))
                );
                
                if (newImages.length > 0) {
                    setTimeout(handleImageLoading, 100);
                }
            }
        });
    });
    
    observer.observe(document.body, {
        childList: true,
        subtree: true
    });
});

// === ADDITIONAL CSS FOR REDUCED ANIMATIONS ===
const reducedAnimationStyles = `
.reduced-animations * {
    animation-duration: 0.1s !important;
    transition-duration: 0.1s !important;
}

.reduced-animations .ticker .track {
    animation: none !important;
}

.reduced-motion * {
    animation: none !important;
    transition: none !important;
}
`;

// Inject reduced animation styles if needed
if (!document.querySelector('#reduced-animations-styles')) {
    const style = document.createElement('style');
    style.id = 'reduced-animations-styles';
    style.textContent = reducedAnimationStyles;
    document.head.appendChild(style);
}