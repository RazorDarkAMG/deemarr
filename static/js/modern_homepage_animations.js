// Modern Homepage Animations JavaScript for Deemon Remote
// Updated for modern card-based design

document.addEventListener('DOMContentLoaded', function() {
    
    // === MODERN IMAGE LOADING ANIMATIONS ===
    function handleModernImageLoading() {
        const images = document.querySelectorAll(
            '.modern-artist-avatar, .modern-album-artwork, .featured-card-image, .modern-download-artwork'
        );
        
        images.forEach(img => {
            // Immediately show images, don't wait for load
            img.classList.add('loaded');
            
            // Handle broken images with modern fallback
            img.addEventListener('error', function() {
                console.log('Image failed to load:', this.src);
                this.style.background = 'linear-gradient(135deg, rgba(255,255,255,0.1), rgba(255,255,255,0.05))';
                this.style.position = 'relative';
                this.src = ''; // Clear broken src
                
                // Add modern music note fallback
                if (!this.querySelector('.modern-fallback-icon')) {
                    const icon = document.createElement('div');
                    icon.className = 'modern-fallback-icon';
                    icon.innerHTML = '🎵';
                    icon.style.cssText = `
                        position: absolute;
                        top: 50%;
                        left: 50%;
                        transform: translate(-50%, -50%);
                        font-size: 2rem;
                        opacity: 0.6;
                        filter: drop-shadow(0 2px 4px rgba(0,0,0,0.3));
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
    
    // === MODERN STAGGERED ANIMATIONS ===
    function setupModernStaggeredAnimations() {
        // Add CSS custom properties for stagger delays
        const featuredCards = document.querySelectorAll('.featured-card');
        featuredCards.forEach((card, index) => {
            card.style.setProperty('--i', index);
        });
        
        const artistCards = document.querySelectorAll('.modern-artist-card');
        artistCards.forEach((card, index) => {
            card.style.setProperty('--i', index);
        });
        
        const albumCards = document.querySelectorAll('.modern-album-card');
        albumCards.forEach((card, index) => {
            card.style.setProperty('--i', index);
        });
        
        const downloadCards = document.querySelectorAll('.modern-download-card');
        downloadCards.forEach((card, index) => {
            card.style.setProperty('--i', index);
        });
    }
    
    // === MODERN INTERSECTION OBSERVER FOR SCROLL ANIMATIONS ===
    function setupModernScrollAnimations() {
        const observerOptions = {
            threshold: 0.1,
            rootMargin: '0px 0px -100px 0px'
        };
        
        const observer = new IntersectionObserver((entries) => {
            entries.forEach(entry => {
                if (entry.isIntersecting) {
                    entry.target.classList.add('scroll-reveal');
                    
                    // Add directional classes based on position
                    const rect = entry.boundingClientRect;
                    const centerX = window.innerWidth / 2;
                    
                    if (rect.left < centerX) {
                        entry.target.classList.add('scroll-reveal-left');
                    } else {
                        entry.target.classList.add('scroll-reveal-right');
                    }
                    
                    observer.unobserve(entry.target);
                }
            });
        }, observerOptions);
        
        // Observe modern sections that should animate on scroll
        const sections = document.querySelectorAll(
            '.featured-grid, .modern-artist-grid, .modern-album-grid, .modern-downloads-grid'
        );
        sections.forEach(section => {
            observer.observe(section);
        });
    }
    
    // === MODERN PARALLAX EFFECT ===
    function setupModernParallaxEffect() {
        const container = document.querySelector('.modern-container');
        if (!container) return;
        
        let ticking = false;
        
        function updateModernParallax() {
            const scrolled = window.pageYOffset;
            const speed = 0.3;
            
            // Subtle parallax on the main container
            container.style.transform = `translateY(${scrolled * speed}px)`;
            
            // Parallax on featured cards
            const featuredCards = document.querySelectorAll('.featured-card');
            featuredCards.forEach((card, index) => {
                const cardSpeed = 0.1 + (index * 0.02);
                const cardOffset = scrolled * cardSpeed;
                card.style.transform = `translateY(${cardOffset}px)`;
            });
            
            ticking = false;
        }
        
        function requestModernParallaxUpdate() {
            if (!ticking) {
                requestAnimationFrame(updateModernParallax);
                ticking = true;
            }
        }
        
        window.addEventListener('scroll', requestModernParallaxUpdate, { passive: true });
    }
    
    // === MODERN MOUSE TRACKING FOR CARDS ===
    function setupModernMouseTracking() {
        const cards = document.querySelectorAll(
            '.featured-card, .modern-artist-card, .modern-album-card, .modern-download-card'
        );
        
        cards.forEach(card => {
            card.addEventListener('mousemove', function(e) {
                const rect = this.getBoundingClientRect();
                const x = e.clientX - rect.left;
                const y = e.clientY - rect.top;
                
                const centerX = rect.width / 2;
                const centerY = rect.height / 2;
                
                const rotateX = (y - centerY) / centerY * -8;
                const rotateY = (x - centerX) / centerX * 8;
                
                // Enhanced transform with modern effects
                this.style.transform = `
                    translateY(-12px) 
                    rotateX(${rotateX}deg) 
                    rotateY(${rotateY}deg) 
                    scale(1.03)
                    translateZ(0)
                `;
                
                // Add dynamic lighting effect
                const lightX = (x / rect.width) * 100;
                const lightY = (y / rect.height) * 100;
                this.style.background = this.style.background || '';
                this.style.setProperty('--mouse-x', `${lightX}%`);
                this.style.setProperty('--mouse-y', `${lightY}%`);
            });
            
            card.addEventListener('mouseleave', function() {
                this.style.transform = '';
                this.style.removeProperty('--mouse-x');
                this.style.removeProperty('--mouse-y');
            });
        });
    }
    
    // === MODERN SMOOTH SCROLLING FOR HORIZONTAL CONTAINERS ===
    function setupModernSmoothHorizontalScroll() {
        const scrollContainers = document.querySelectorAll('.modern-artist-grid, .scroll-x');
        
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
            
            // Add scroll indicators
            const hasOverflow = container.scrollWidth > container.clientWidth;
            if (hasOverflow) {
                container.classList.add('has-scroll');
                
                // Add scroll shadows
                container.addEventListener('scroll', function() {
                    const isAtStart = this.scrollLeft <= 0;
                    const isAtEnd = this.scrollLeft >= this.scrollWidth - this.clientWidth;
                    
                    this.classList.toggle('scroll-start', isAtStart);
                    this.classList.toggle('scroll-end', isAtEnd);
                });
            }
        });
    }
    
    // === MODERN RIPPLE EFFECTS ===
    function setupModernRippleEffects() {
        const buttons = document.querySelectorAll(
            '.nav-pill, .modern-control-btn, .modern-play-button, .modern-user-button'
        );
        
        buttons.forEach(button => {
            button.addEventListener('click', function(e) {
                const existingRipple = this.querySelector('.ripple');
                if (existingRipple) {
                    existingRipple.remove();
                }
                
                const ripple = document.createElement('span');
                ripple.className = 'ripple';
                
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
                    animation: modernRipple 0.6s ease-out;
                    pointer-events: none;
                    z-index: 1;
                `;
                
                this.appendChild(ripple);
                
                setTimeout(() => {
                    if (ripple.parentNode) {
                        ripple.remove();
                    }
                }, 600);
            });
        });
        
        // Ensure ripple animation CSS exists
        if (!document.querySelector('#modern-ripple-styles')) {
            const style = document.createElement('style');
            style.id = 'modern-ripple-styles';
            style.textContent = `
                @keyframes modernRipple {
                    to {
                        transform: scale(4);
                        opacity: 0;
                    }
                }
                
                .nav-pill, .modern-control-btn, .modern-play-button, .modern-user-button {
                    position: relative;
                    overflow: hidden;
                }
            `;
            document.head.appendChild(style);
        }
    }
    
    // === MODERN CARD INTERACTIONS ===
    function setupModernCardInteractions() {
        // Enhanced hover effects for featured cards
        const featuredCards = document.querySelectorAll('.featured-card');
        featuredCards.forEach(card => {
            card.addEventListener('mouseenter', function() {
                this.style.zIndex = '10';
                this.classList.add('featured-hover');
            });
            
            card.addEventListener('mouseleave', function() {
                this.style.zIndex = '';
                this.classList.remove('featured-hover');
            });
        });
        
        // Artist card interactions
        const artistCards = document.querySelectorAll('.modern-artist-card');
        artistCards.forEach(card => {
            card.addEventListener('click', function(e) {
                if (e.target.closest('.modern-play-button')) return;
                
                // Add click animation
                this.style.transform = 'scale(0.95)';
                setTimeout(() => {
                    this.style.transform = '';
                }, 150);
            });
        });
        
        // Album card hover tracking
        const albumCards = document.querySelectorAll('.modern-album-card');
        albumCards.forEach(card => {
            let hoverTimeout;
            
            card.addEventListener('mouseenter', function() {
                clearTimeout(hoverTimeout);
                this.style.zIndex = '5';
            });
            
            card.addEventListener('mouseleave', function() {
                hoverTimeout = setTimeout(() => {
                    this.style.zIndex = '';
                }, 300);
            });
        });
    }
    
    // === MODERN PERFORMANCE OPTIMIZATION ===
    function optimizeModernAnimations() {
        // Reduce animations on low-performance devices
        const deviceMemory = navigator.deviceMemory || 4;
        const hardwareConcurrency = navigator.hardwareConcurrency || 4;
        
        if (deviceMemory < 4 || hardwareConcurrency < 4) {
            document.body.classList.add('reduced-animations');
        }
        
        // Pause animations when tab is not visible
        document.addEventListener('visibilitychange', function() {
            const animatedElements = document.querySelectorAll(
                '.modern-skeleton, .featured-card, .modern-artist-card'
            );
            
            animatedElements.forEach(element => {
                if (document.hidden) {
                    element.style.animationPlayState = 'paused';
                } else {
                    element.style.animationPlayState = 'running';
                }
            });
        });
        
        // Throttle expensive operations
        let resizeTimeout;
        window.addEventListener('resize', function() {
            clearTimeout(resizeTimeout);
            resizeTimeout = setTimeout(() => {
                setupModernStaggeredAnimations();
            }, 250);
        });
    }
    
    // === MODERN LOADING ANIMATION CLEANUP ===
    function cleanupModernLoadingAnimations() {
        // Remove skeleton animations once content is loaded
        setTimeout(() => {
            const skeletons = document.querySelectorAll('.modern-skeleton');
            skeletons.forEach(skeleton => {
                const parent = skeleton.closest('[data-skeleton-imgs]');
                if (parent) {
                    const hasRealContent = parent.querySelectorAll(':not(.modern-skeleton)').length > 0;
                    if (hasRealContent) {
                        skeleton.style.display = 'none';
                    }
                }
            });
        }, 3000);
    }
    
    // === MODERN SEARCH ENHANCEMENTS ===
    function setupModernSearchEnhancements() {
        const searchInput = document.querySelector('.modern-search-input');
        const searchMic = document.querySelector('.search-mic');
        
        if (searchInput) {
            let searchTimeout;
            
            // Add modern search animations
            searchInput.addEventListener('focus', function() {
                this.parentElement.classList.add('search-focused');
            });
            
            searchInput.addEventListener('blur', function() {
                this.parentElement.classList.remove('search-focused');
            });
            
            // Enhanced input handling
            searchInput.addEventListener('input', function() {
                clearTimeout(searchTimeout);
                const query = this.value.trim();
                
                if (query.length > 0) {
                    this.parentElement.classList.add('has-content');
                } else {
                    this.parentElement.classList.remove('has-content');
                }
                
                // Debounced search suggestions could go here
                searchTimeout = setTimeout(() => {
                    console.log('Search query:', query);
                }, 300);
            });
        }
        
        // Microphone button enhancement
        if (searchMic) {
            searchMic.addEventListener('click', function() {
                this.classList.add('mic-active');
                
                // Simulate microphone activation
                setTimeout(() => {
                    this.classList.remove('mic-active');
                }, 1000);
                
                console.log('Voice search activated');
            });
        }
    }
    
    // === MODERN QUEUE INDICATOR ===
    function setupModernQueueIndicator() {
        const queueIndicator = document.querySelector('.queue-indicator');
        if (!queueIndicator) return;
        
        // Animate queue count changes
        const queueCount = queueIndicator.querySelector('#queue-count, span:last-child');
        if (queueCount) {
            const observer = new MutationObserver(function(mutations) {
                mutations.forEach(function(mutation) {
                    if (mutation.type === 'childList' || mutation.type === 'characterData') {
                        queueIndicator.classList.add('queue-updated');
                        setTimeout(() => {
                            queueIndicator.classList.remove('queue-updated');
                        }, 500);
                    }
                });
            });
            
            observer.observe(queueCount, {
                childList: true,
                characterData: true,
                subtree: true
            });
        }
    }
    
    // === MODERN THEME TRANSITIONS ===
    function setupModernThemeTransitions() {
        // Add smooth transitions when theme changes
        const themeElements = document.querySelectorAll(
            '.modern-container, .featured-card, .modern-artist-card, .modern-album-card'
        );
        
        themeElements.forEach(element => {
            element.style.transition = 'background-color 0.3s ease, border-color 0.3s ease, color 0.3s ease';
        });
    }
    
    // === INITIALIZE ALL MODERN ANIMATIONS ===
    function initializeModernAnimations() {
        // Check for reduced motion preference
        const prefersReducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
        
        if (prefersReducedMotion) {
            document.body.classList.add('reduced-motion');
            console.log('Reduced motion mode enabled');
            return; // Skip most animations
        }
        
        console.log('Initializing modern animations...');
        
        handleModernImageLoading();
        setupModernStaggeredAnimations();
        setupModernScrollAnimations();
        setupModernParallaxEffect();
        setupModernMouseTracking();
        setupModernSmoothHorizontalScroll();
        setupModernRippleEffects();
        setupModernCardInteractions();
        setupModernSearchEnhancements();
        setupModernQueueIndicator();
        setupModernThemeTransitions();
        optimizeModernAnimations();
        cleanupModernLoadingAnimations();
        
        // Add a class to indicate animations are ready
        document.body.classList.add('modern-animations-ready');
        console.log('Modern animations initialized successfully');
    }
    
    // === ENHANCED TICKER REFRESH (BACKWARD COMPATIBILITY) ===
    function enhanceModernTickerRefresh() {
        const originalRefreshTicker = window.refreshTicker;
        if (typeof originalRefreshTicker === 'function') {
            window.refreshTicker = function() {
                const ticker = document.getElementById('dynamicTicker');
                if (!ticker) return;
                
                const track = ticker.querySelector('.track');
                if (!track) return;
                
                // Modern fade transition
                track.style.opacity = '0';
                track.style.transform = 'translateY(10px)';
                
                setTimeout(() => {
                    // Call original function
                    originalRefreshTicker();
                    
                    // Modern fade in
                    track.style.opacity = '1';
                    track.style.transform = 'translateY(0)';
                }, 400);
            };
        }
    }
    
    // === MODERN UTILITY FUNCTIONS ===
    window.modernAnimations = {
        // Expose utility functions for external use
        refreshStagger: setupModernStaggeredAnimations,
        refreshImages: handleModernImageLoading,
        
        // Modern scroll functions
        scrollToSection: function(selector) {
            const element = document.querySelector(selector);
            if (element) {
                element.scrollIntoView({
                    behavior: 'smooth',
                    block: 'start'
                });
            }
        },
        
        // Animate element entrance
        animateIn: function(element, animationType = 'fadeInUp') {
            if (!element) return;
            
            element.style.opacity = '0';
            element.style.transform = 'translateY(40px)';
            
            requestAnimationFrame(() => {
                element.style.transition = 'opacity 0.6s ease, transform 0.6s ease';
                element.style.opacity = '1';
                element.style.transform = 'translateY(0)';
            });
        }
    };
    
    // Initialize everything
    initializeModernAnimations();
    enhanceModernTickerRefresh();
    
    // Re-initialize on dynamic content updates
    const observer = new MutationObserver((mutations) => {
        let shouldRefresh = false;
        
        mutations.forEach((mutation) => {
            if (mutation.type === 'childList' && mutation.addedNodes.length > 0) {
                // Check if new modern elements were added
                const newElements = Array.from(mutation.addedNodes).filter(node => 
                    node.nodeType === 1 && 
                    (node.matches('.modern-artist-card, .modern-album-card, .featured-card, .modern-download-card') || 
                     node.querySelector('.modern-artist-card, .modern-album-card, .featured-card, .modern-download-card'))
                );
                
                if (newElements.length > 0) {
                    shouldRefresh = true;
                }
            }
        });
        
        if (shouldRefresh) {
            setTimeout(() => {
                handleModernImageLoading();
                setupModernStaggeredAnimations();
                setupModernCardInteractions();
            }, 100);
        }
    });
    
    observer.observe(document.body, {
        childList: true,
        subtree: true
    });
    
    console.log('Modern homepage animations loaded successfully');
});

// === MODERN CSS INJECTION FOR DYNAMIC EFFECTS ===
const modernAnimationStyles = `
.reduced-animations .featured-card,
.reduced-animations .modern-artist-card,
.reduced-animations .modern-album-card {
    animation-duration: 0.1s !important;
    transition-duration: 0.1s !important;
}

.reduced-motion * {
    animation: none !important;
    transition: none !important;
}

.search-focused {
    transform: scale(1.02);
}

.has-content .search-mic {
    color: rgba(255, 255, 255, 0.9);
}

.mic-active {
    animation: modernPulse 0.6s ease-in-out;
}

.queue-updated {
    animation: modernPulse 0.5s ease-in-out;
}

.featured-hover {
    z-index: 10 !important;
}

.has-scroll {
    position: relative;
}

.has-scroll:not(.scroll-start)::before {
    content: '';
    position: absolute;
    left: 0;
    top: 0;
    bottom: 0;
    width: 20px;
    background: linear-gradient(90deg, rgba(42, 42, 42, 1), transparent);
    z-index: 1;
    pointer-events: none;
}

.has-scroll:not(.scroll-end)::after {
    content: '';
    position: absolute;
    right: 0;
    top: 0;
    bottom: 0;
    width: 20px;
    background: linear-gradient(270deg, rgba(42, 42, 42, 1), transparent);
    z-index: 1;
    pointer-events: none;
}
`;

// Inject modern animation styles if needed
if (!document.querySelector('#modern-animation-styles')) {
    const style = document.createElement('style');
    style.id = 'modern-animation-styles';
    style.textContent = modernAnimationStyles;
    document.head.appendChild(style);
}