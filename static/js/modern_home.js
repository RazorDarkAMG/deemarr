// Modern Home Interactions for Deemon Remote
// Updated for modern card-based design with enhanced functionality

(function() {
    'use strict';
    
    // === MODERN PARALLAX EFFECTS ===
    function initModernParallax() {
        // Updated selector for modern container instead of hero
        const modernContainer = document.querySelector('.modern-container');
        const featuredCards = document.querySelectorAll('.featured-card');
        
        if (modernContainer || featuredCards.length > 0) {
            let ticking = false;
            
            function updateParallax() {
                const scrollY = window.scrollY || window.pageYOffset || 0;
                
                // Subtle parallax on main container
                if (modernContainer) {
                    const containerOffset = Math.min(15, scrollY * 0.03);
                    modernContainer.style.transform = `translateY(${containerOffset}px)`;
                }
                
                // Individual parallax for featured cards
                featuredCards.forEach((card, index) => {
                    const cardSpeed = 0.02 + (index * 0.01);
                    const cardOffset = Math.min(10, scrollY * cardSpeed);
                    card.style.transform = `translateY(${cardOffset}px)`;
                });
                
                ticking = false;
            }
            
            function requestParallaxUpdate() {
                if (!ticking) {
                    requestAnimationFrame(updateParallax);
                    ticking = true;
                }
            }
            
            // Use passive scrolling for better performance
            document.addEventListener('scroll', requestParallaxUpdate, { passive: true });
        }
    }
    
    // === ENHANCED HORIZONTAL SCROLLING ===
    function initModernHorizontalScroll() {
        // Updated selectors for modern grids
        const scrollContainers = document.querySelectorAll('.modern-artist-grid, .scroll-x');
        
        scrollContainers.forEach(function(container) {
            let isScrolling = false;
            let scrollTimeout;
            
            // Enhanced wheel handling with momentum
            container.addEventListener('wheel', function(e) {
                // Skip if already scrolling horizontally
                if (Math.abs(e.deltaX) > Math.abs(e.deltaY)) return;
                
                e.preventDefault();
                
                if (!isScrolling) {
                    isScrolling = true;
                    
                    // Enhanced scroll amount with easing
                    const scrollAmount = e.deltaY * 2.5;
                    const maxScroll = this.scrollWidth - this.clientWidth;
                    const newScrollLeft = Math.max(0, Math.min(maxScroll, this.scrollLeft + scrollAmount));
                    
                    // Smooth scrolling with custom easing
                    this.scrollTo({
                        left: newScrollLeft,
                        behavior: 'smooth'
                    });
                    
                    // Reset scrolling flag after animation
                    clearTimeout(scrollTimeout);
                    scrollTimeout = setTimeout(() => {
                        isScrolling = false;
                    }, 150);
                }
            }, { passive: false });
            
            // Add scroll indicators for better UX
            addScrollIndicators(container);
            
            // Add touch/swipe support for mobile
            addTouchScrolling(container);
        });
    }
    
    // === SCROLL INDICATORS ===
    function addScrollIndicators(container) {
        if (container.scrollWidth <= container.clientWidth) return;
        
        container.classList.add('has-horizontal-scroll');
        
        let scrollIndicatorTimeout;
        
        function updateScrollIndicators() {
            const isAtStart = container.scrollLeft <= 5;
            const isAtEnd = container.scrollLeft >= container.scrollWidth - container.clientWidth - 5;
            
            container.classList.toggle('scroll-at-start', isAtStart);
            container.classList.toggle('scroll-at-end', isAtEnd);
            
            // Show scroll hint briefly
            container.classList.add('scroll-active');
            clearTimeout(scrollIndicatorTimeout);
            scrollIndicatorTimeout = setTimeout(() => {
                container.classList.remove('scroll-active');
            }, 1000);
        }
        
        container.addEventListener('scroll', updateScrollIndicators, { passive: true });
        updateScrollIndicators(); // Initial state
    }
    
    // === TOUCH SCROLLING FOR MOBILE ===
    function addTouchScrolling(container) {
        let startX = 0;
        let startY = 0;
        let scrollLeft = 0;
        let isScrolling = false;
        
        container.addEventListener('touchstart', function(e) {
            startX = e.touches[0].pageX;
            startY = e.touches[0].pageY;
            scrollLeft = this.scrollLeft;
            isScrolling = false;
        }, { passive: true });
        
        container.addEventListener('touchmove', function(e) {
            if (!startX || !startY) return;
            
            const currentX = e.touches[0].pageX;
            const currentY = e.touches[0].pageY;
            const diffX = startX - currentX;
            const diffY = startY - currentY;
            
            // Determine if this is a horizontal scroll
            if (Math.abs(diffX) > Math.abs(diffY) && Math.abs(diffX) > 10) {
                isScrolling = true;
                e.preventDefault();
                
                const newScrollLeft = scrollLeft + diffX;
                this.scrollLeft = newScrollLeft;
            }
        }, { passive: false });
        
        container.addEventListener('touchend', function() {
            startX = 0;
            startY = 0;
            isScrolling = false;
        }, { passive: true });
    }
    
    // === MODERN CARD INTERACTIONS ===
    function initModernCardInteractions() {
        // Featured card interactions
        const featuredCards = document.querySelectorAll('.featured-card');
        featuredCards.forEach(card => {
            // Add loading state for download buttons
            const playButton = card.querySelector('.modern-play-button');
            if (playButton) {
                playButton.addEventListener('click', function(e) {
                    e.stopPropagation();
                    this.classList.add('loading');
                    
                    // Remove loading state after timeout
                    setTimeout(() => {
                        this.classList.remove('loading');
                    }, 2000);
                });
            }
            
            // Add click analytics
            card.addEventListener('click', function() {
                console.log('Featured card clicked:', this.querySelector('.featured-card-title')?.textContent);
            });
        });
        
        // Artist card interactions
        const artistCards = document.querySelectorAll('.modern-artist-card');
        artistCards.forEach(card => {
            card.addEventListener('click', function() {
                console.log('Artist clicked:', this.querySelector('.modern-artist-name')?.textContent);
            });
        });
        
        // Album card interactions
        const albumCards = document.querySelectorAll('.modern-album-card');
        albumCards.forEach(card => {
            card.addEventListener('click', function() {
                console.log('Album clicked:', this.querySelector('.modern-album-title')?.textContent);
            });
        });
    }
    
    // === MODERN SEARCH ENHANCEMENTS ===
    function initModernSearchEnhancements() {
        const searchInput = document.querySelector('.modern-search-input');
        const searchForm = document.querySelector('.modern-search-container form');
        
        if (searchInput) {
            let searchTimeout;
            
            // Enhanced search input handling
            searchInput.addEventListener('input', function() {
                clearTimeout(searchTimeout);
                const query = this.value.trim();
                
                // Add visual feedback for search state
                const container = this.closest('.modern-search-container');
                if (query.length > 0) {
                    container.classList.add('has-query');
                } else {
                    container.classList.remove('has-query');
                }
                
                // Debounced search suggestions (could be implemented)
                searchTimeout = setTimeout(() => {
                    if (query.length > 2) {
                        console.log('Search suggestion query:', query);
                        // Here you could implement real-time search suggestions
                    }
                }, 300);
            });
            
            // Enhanced focus handling
            searchInput.addEventListener('focus', function() {
                this.closest('.modern-search-container').classList.add('focused');
            });
            
            searchInput.addEventListener('blur', function() {
                this.closest('.modern-search-container').classList.remove('focused');
            });
            
            // Keyboard shortcuts
            searchInput.addEventListener('keydown', function(e) {
                if (e.key === 'Escape') {
                    this.blur();
                    this.value = '';
                    this.closest('.modern-search-container').classList.remove('has-query');
                }
            });
        }
        
        // Enhanced form submission
        if (searchForm) {
            searchForm.addEventListener('submit', function(e) {
                const input = this.querySelector('input[name="q"]');
                if (!input || !input.value.trim()) {
                    e.preventDefault();
                    input?.focus();
                }
            });
        }
    }
    
    // === MODERN QUEUE MANAGEMENT ===
    function initModernQueueManagement() {
        const queueIndicator = document.querySelector('.queue-indicator');
        if (!queueIndicator) return;
        
        // Enhanced queue count animation
        const queueCount = queueIndicator.querySelector('#queue-count, span:last-child');
        if (queueCount) {
            let previousCount = parseInt(queueCount.textContent) || 0;
            
            const observer = new MutationObserver(function(mutations) {
                mutations.forEach(function(mutation) {
                    if (mutation.type === 'childList' || mutation.type === 'characterData') {
                        const newCount = parseInt(queueCount.textContent) || 0;
                        
                        if (newCount !== previousCount) {
                            // Animate count change
                            queueIndicator.classList.add('count-changed');
                            
                            if (newCount > previousCount) {
                                queueIndicator.classList.add('count-increased');
                            } else {
                                queueIndicator.classList.add('count-decreased');
                            }
                            
                            setTimeout(() => {
                                queueIndicator.classList.remove('count-changed', 'count-increased', 'count-decreased');
                            }, 600);
                            
                            previousCount = newCount;
                        }
                    }
                });
            });
            
            observer.observe(queueCount, {
                childList: true,
                characterData: true,
                subtree: true
            });
        }
        
        // Queue indicator click functionality
        queueIndicator.addEventListener('click', function() {
            console.log('Queue indicator clicked');
            // Could show queue details or navigate to queue page
        });
    }
    
    // === MODERN SCROLL TO TOP ===
    function initModernScrollToTop() {
        let scrollToTopButton;
        
        function createScrollToTopButton() {
            scrollToTopButton = document.createElement('button');
            scrollToTopButton.className = 'modern-scroll-to-top';
            scrollToTopButton.innerHTML = '↑';
            scrollToTopButton.setAttribute('aria-label', 'Scroll to top');
            
            scrollToTopButton.style.cssText = `
                position: fixed;
                bottom: 30px;
                right: 30px;
                width: 50px;
                height: 50px;
                background: rgba(255, 255, 255, 0.1);
                border: 1px solid rgba(255, 255, 255, 0.2);
                border-radius: 50%;
                color: white;
                font-size: 20px;
                cursor: pointer;
                z-index: 1000;
                opacity: 0;
                transform: translateY(100px);
                transition: all 0.3s cubic-bezier(0.4, 0, 0.2, 1);
                backdrop-filter: blur(10px);
            `;
            
            scrollToTopButton.addEventListener('click', function() {
                window.scrollTo({
                    top: 0,
                    behavior: 'smooth'
                });
            });
            
            document.body.appendChild(scrollToTopButton);
        }
        
        function toggleScrollToTopButton() {
            const scrolled = window.scrollY || window.pageYOffset;
            const shouldShow = scrolled > 500;
            
            if (shouldShow && !scrollToTopButton) {
                createScrollToTopButton();
            }
            
            if (scrollToTopButton) {
                if (shouldShow) {
                    scrollToTopButton.style.opacity = '1';
                    scrollToTopButton.style.transform = 'translateY(0)';
                } else {
                    scrollToTopButton.style.opacity = '0';
                    scrollToTopButton.style.transform = 'translateY(100px)';
                }
            }
        }
        
        window.addEventListener('scroll', toggleScrollToTopButton, { passive: true });
    }
    
    // === MODERN KEYBOARD SHORTCUTS ===
    function initModernKeyboardShortcuts() {
        document.addEventListener('keydown', function(e) {
            // Only trigger shortcuts if not typing in an input
            if (e.target.tagName === 'INPUT' || e.target.tagName === 'TEXTAREA' || e.target.isContentEditable) {
                return;
            }
            
            switch(e.key) {
                case '/':
                    // Focus search
                    e.preventDefault();
                    const searchInput = document.querySelector('.modern-search-input');
                    if (searchInput) {
                        searchInput.focus();
                    }
                    break;
                    
                case 'Escape':
                    // Blur active element
                    if (document.activeElement) {
                        document.activeElement.blur();
                    }
                    break;
                    
                case 'r':
                    // Refresh cache (if Ctrl/Cmd is held)
                    if (e.ctrlKey || e.metaKey) {
                        e.preventDefault();
                        if (typeof refreshCache === 'function') {
                            refreshCache();
                        }
                    }
                    break;
            }
        });
    }
    
    // === MODERN INTERSECTION OBSERVER ===
    function initModernIntersectionObserver() {
        const observerOptions = {
            threshold: 0.1,
            rootMargin: '0px 0px -50px 0px'
        };
        
        const observer = new IntersectionObserver((entries) => {
            entries.forEach(entry => {
                if (entry.isIntersecting) {
                    entry.target.classList.add('in-viewport');
                    
                    // Trigger any lazy loading or animations
                    const images = entry.target.querySelectorAll('img[data-src]');
                    images.forEach(img => {
                        if (img.dataset.src) {
                            img.src = img.dataset.src;
                            img.removeAttribute('data-src');
                        }
                    });
                } else {
                    entry.target.classList.remove('in-viewport');
                }
            });
        }, observerOptions);
        
        // Observe modern sections
        const sections = document.querySelectorAll(
            '.featured-grid, .modern-artist-grid, .modern-album-grid, .modern-downloads-grid'
        );
        sections.forEach(section => {
            observer.observe(section);
        });
    }
    
    // === PERFORMANCE MONITORING ===
    function initPerformanceMonitoring() {
        // Monitor frame rate for animation performance
        let frameCount = 0;
        let lastTime = performance.now();
        
        function measureFPS() {
            frameCount++;
            const currentTime = performance.now();
            
            if (currentTime >= lastTime + 1000) {
                const fps = Math.round((frameCount * 1000) / (currentTime - lastTime));
                
                // Adjust animations based on performance
                if (fps < 30) {
                    document.body.classList.add('low-performance');
                } else {
                    document.body.classList.remove('low-performance');
                }
                
                frameCount = 0;
                lastTime = currentTime;
            }
            
            requestAnimationFrame(measureFPS);
        }
        
        // Start monitoring after a delay
        setTimeout(() => {
            requestAnimationFrame(measureFPS);
        }, 2000);
    }
    
    // === INITIALIZE ALL MODERN FUNCTIONALITY ===
    function initModernHome() {
        console.log('Initializing modern home interactions...');
        
        // Core functionality
        initModernParallax();
        initModernHorizontalScroll();
        initModernCardInteractions();
        initModernSearchEnhancements();
        initModernQueueManagement();
        
        // Enhanced features
        initModernScrollToTop();
        initModernKeyboardShortcuts();
        initModernIntersectionObserver();
        
        // Performance monitoring (optional)
        if (window.location.hostname !== 'localhost') {
            initPerformanceMonitoring();
        }
        
        console.log('Modern home interactions initialized successfully');
    }
    
    // === INITIALIZATION ===
    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', initModernHome);
    } else {
        initModernHome();
    }
    
    // === EXPOSE UTILITIES ===
    window.modernHome = {
        refresh: initModernHome,
        scrollToSection: function(selector) {
            const element = document.querySelector(selector);
            if (element) {
                element.scrollIntoView({
                    behavior: 'smooth',
                    block: 'start'
                });
            }
        }
    };
    
})();

// === MODERN CSS STYLES FOR ENHANCED FUNCTIONALITY ===
const modernHomeStyles = `
/* Scroll indicators */
.has-horizontal-scroll {
    position: relative;
}

.has-horizontal-scroll:not(.scroll-at-start)::before {
    content: '';
    position: absolute;
    left: 0;
    top: 0;
    bottom: 0;
    width: 20px;
    background: linear-gradient(90deg, rgba(42, 42, 42, 0.8), transparent);
    z-index: 2;
    pointer-events: none;
    opacity: 0;
    transition: opacity 0.3s ease;
}

.has-horizontal-scroll:not(.scroll-at-end)::after {
    content: '';
    position: absolute;
    right: 0;
    top: 0;
    bottom: 0;
    width: 20px;
    background: linear-gradient(270deg, rgba(42, 42, 42, 0.8), transparent);
    z-index: 2;
    pointer-events: none;
    opacity: 0;
    transition: opacity 0.3s ease;
}

.has-horizontal-scroll.scroll-active::before,
.has-horizontal-scroll.scroll-active::after {
    opacity: 1;
}

/* Search enhancements */
.modern-search-container.focused {
    transform: scale(1.01);
}

.modern-search-container.has-query .search-mic {
    color: rgba(255, 255, 255, 0.9);
}

/* Queue indicator animations */
.queue-indicator.count-changed {
    animation: queuePulse 0.6s ease;
}

.queue-indicator.count-increased {
    background: rgba(76, 175, 80, 0.2);
    border-color: rgba(76, 175, 80, 0.4);
}

.queue-indicator.count-decreased {
    background: rgba(255, 152, 0, 0.2);
    border-color: rgba(255, 152, 0, 0.4);
}

@keyframes queuePulse {
    0%, 100% { transform: scale(1); }
    50% { transform: scale(1.05); }
}

/* Loading states */
.modern-play-button.loading {
    animation: spin 1s linear infinite;
    pointer-events: none;
}

@keyframes spin {
    to { transform: rotate(360deg); }
}

/* Low performance optimizations */
.low-performance .featured-card,
.low-performance .modern-artist-card,
.low-performance .modern-album-card {
    transition-duration: 0.1s !important;
}

.low-performance .featured-card::before,
.low-performance .modern-album-artwork::before {
    display: none !important;
}

/* Viewport-based animations */
.in-viewport {
    animation: fadeInViewport 0.6s ease-out;
}

@keyframes fadeInViewport {
    from {
        opacity: 0;
        transform: translateY(20px);
    }
    to {
        opacity: 1;
        transform: translateY(0);
    }
}

/* Scroll to top button hover */
.modern-scroll-to-top:hover {
    background: rgba(255, 255, 255, 0.2);
    transform: translateY(-2px);
}
`;

// Inject styles if not already present
if (!document.querySelector('#modern-home-styles')) {
    const style = document.createElement('style');
    style.id = 'modern-home-styles';
    style.textContent = modernHomeStyles;
    document.head.appendChild(style);
}