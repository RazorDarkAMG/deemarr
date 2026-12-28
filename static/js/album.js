document.addEventListener('DOMContentLoaded', function() {
  // Create animated particles
  function createParticles() {
    const particlesContainer = document.getElementById('particles');
    const particleCount = 50;
    
    for (let i = 0; i < particleCount; i++) {
      const particle = document.createElement('div');
      particle.classList.add('particle');
      particle.style.left = Math.random() * 100 + '%';
      particle.style.top = Math.random() * 100 + '%';
      particle.style.animationDelay = Math.random() * 6 + 's';
      particle.style.animationDuration = (Math.random() * 4 + 6) + 's';
      particlesContainer.appendChild(particle);
    }
  }
  
  createParticles();

  // Enhanced backdrop functionality with color extraction
  const img = document.querySelector('.album-cover');
  const backdrop = document.querySelector('.album-backdrop');
  
  function updateBackdrop() {
    if (!img.src || !backdrop) return;
    
    backdrop.style.backgroundImage = `url("${img.src}")`;
    backdrop.classList.add('is-ready');
    
    // Extract dominant color for glow effect
    extractDominantColor(img).then(color => {
      if (color) {
        document.documentElement.style.setProperty('--glow-color', color);
        document.documentElement.style.setProperty('--accent-color', color);
      }
    });
  }
  
  // Simple color extraction
  function extractDominantColor(img) {
    return new Promise((resolve) => {
      try {
        const canvas = document.createElement('canvas');
        const ctx = canvas.getContext('2d');
        canvas.width = img.naturalWidth || 100;
        canvas.height = img.naturalHeight || 100;
        
        ctx.drawImage(img, 0, 0, canvas.width, canvas.height);
        const imageData = ctx.getImageData(0, 0, canvas.width, canvas.height);
        const data = imageData.data;
        
        let r = 0, g = 0, b = 0;
        let count = 0;
        
        for (let i = 0; i < data.length; i += 16) {
          r += data[i];
          g += data[i + 1];
          b += data[i + 2];
          count++;
        }
        
        r = Math.floor(r / count);
        g = Math.floor(g / count);
        b = Math.floor(b / count);
        
        const enhanced = enhanceColor(r, g, b);
        resolve(`rgba(${enhanced.r}, ${enhanced.g}, ${enhanced.b}, 0.4)`);
      } catch (e) {
        resolve('rgba(255, 107, 107, 0.4)');
      }
    });
  }
  
  function enhanceColor(r, g, b) {
    const factor = 1.3;
    return {
      r: Math.min(255, Math.floor(r * factor)),
      g: Math.min(255, Math.floor(g * factor)),
      b: Math.min(255, Math.floor(b * factor))
    };
  }

  if (img.complete && img.naturalWidth > 0) {
    updateBackdrop();
  } else {
    img.addEventListener('load', updateBackdrop, { once: true });
    img.addEventListener('error', function() {
      backdrop.style.backgroundImage = 'linear-gradient(135deg, #1f1f1f, #0f0f0f)';
      backdrop.classList.add('is-ready');
    }, { once: true });
  }

  const observer = new MutationObserver(function(mutations) {
    for (const mutation of mutations) {
      if (mutation.type === 'attributes' && mutation.attributeName === 'src') {
        backdrop.classList.remove('is-ready');
        requestAnimationFrame(() => {
          requestAnimationFrame(updateBackdrop);
        });
      }
    }
  });
  observer.observe(img, { attributes: true, attributeFilter: ['src'] });

  // Enhanced row hover effects
  document.querySelectorAll('.row').forEach((row, index) => {
    row.style.setProperty('--item-index', index);
    
    row.addEventListener('mouseenter', function() {
      const thumb = this.querySelector('.thumb');
      if (thumb) {
        thumb.style.transform = 'scale(1.1) rotate(2deg)';
      }
    });
    
    row.addEventListener('mouseleave', function() {
      const thumb = this.querySelector('.thumb');
      if (thumb) {
        thumb.style.transform = 'scale(1) rotate(0deg)';
      }
    });
  });
  
  // Similar albums hover effects
  document.querySelectorAll('.sim-card').forEach((card, index) => {
    card.style.setProperty('--item-index', index);
  });
  
  // Add smooth scrolling to similar albums
  const carousel = document.querySelector('.sim-carousel');
  if (carousel) {
    carousel.style.scrollBehavior = 'smooth';
  }
  
  // Add parallax effect to vinyl backdrop
  const vinyl = document.querySelector('.vinyl-backdrop');
  if (vinyl) {
    let rotation = 0;
    setInterval(() => {
      rotation += 0.5;
      vinyl.style.transform = `translate(-50%, -50%) rotate(${rotation}deg)`;
    }, 50);
  }
});
