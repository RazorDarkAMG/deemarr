document.addEventListener('DOMContentLoaded', function() {
  // Tab switching functionality with theme preview
  const tabButtons = document.querySelectorAll('.tab-btn');
  const tabContents = document.querySelectorAll('.tab-content');
  
  tabButtons.forEach(button => {
    button.addEventListener('click', () => {
      const targetTab = button.getAttribute('data-tab');
      
      // Remove active class from all tabs and contents
      tabButtons.forEach(btn => btn.classList.remove('active'));
      tabContents.forEach(content => content.classList.remove('active'));
      
      // Add active class to clicked tab and corresponding content
      button.classList.add('active');
      const targetContent = document.getElementById(targetTab);
      if (targetContent) targetContent.classList.add('active');
      
      // Add visual feedback for tab switch
      button.style.transform = 'scale(0.95)';
      setTimeout(() => {
        button.style.transform = '';
      }, 150);
    });
  });

  // Support deep-linking to a specific tab (e.g. /settings#library)
  if (window.location.hash) {
    const hashAliases = {
      integrations: 'arl',
      credentials: 'security'
    };
    const rawHash = window.location.hash.replace(/^#/, '').trim();
    const hashTab = hashAliases[rawHash] || rawHash;
    const targetBtn = document.querySelector(`.tab-btn[data-tab="${hashTab}"]`);
    if (targetBtn) targetBtn.click();
  }
  
  // Password confirmation validation
  const newPasswordField = document.getElementById('new_password');
  const confirmPasswordField = document.getElementById('confirm_password');
  
  if (newPasswordField && confirmPasswordField) {
    function validatePasswordMatch() {
      const newPassword = newPasswordField.value;
      const confirmPassword = confirmPasswordField.value;
      
      if (confirmPassword && newPassword !== confirmPassword) {
        confirmPasswordField.setCustomValidity('Passwords do not match');
        confirmPasswordField.style.borderColor = '#ef4444';
      } else {
        confirmPasswordField.setCustomValidity('');
        confirmPasswordField.style.borderColor = '';
      }
    }
    
    newPasswordField.addEventListener('input', validatePasswordMatch);
    confirmPasswordField.addEventListener('input', validatePasswordMatch);
  }
  
  // YouTube directory path validation
  const youtubeBaseDir = document.getElementById('youtube_base_dir');
  if (youtubeBaseDir) {
    youtubeBaseDir.addEventListener('input', function() {
      // Remove invalid characters from path
      this.value = this.value.replace(/[<>"|?*]/g, '');
      
      // Visual feedback for valid path
      if (this.value.length > 0) {
        this.style.borderColor = '#10b981';
      } else {
        this.style.borderColor = '';
      }
    });
  }
  
  // Theme selection preview functionality
  const themeSelects = document.querySelectorAll('select[name*="theme"]');
  themeSelects.forEach(select => {
    select.addEventListener('change', function() {
      // Add visual feedback when theme changes
      this.style.background = 'linear-gradient(135deg, #1a1a1a 0%, #2a2a2a 100%)';
      this.style.borderColor = '#10b981';
      
      // Reset after a moment
      setTimeout(() => {
        this.style.background = '';
        this.style.borderColor = '';
      }, 1000);
      
      // Show preview notification
      showThemePreview(this.name, this.value);
    });
  });
  
  // Temp folder path validation
  const tempFolderField = document.getElementById('temp_download_folder');
  if (tempFolderField) {
    tempFolderField.addEventListener('input', function() {
      // Remove invalid characters
      this.value = this.value.replace(/[<>"|?*]/g, '');
      
      // Ensure it's a relative or absolute path
      if (this.value && !this.value.includes('..')) {
        this.style.borderColor = '#10b981';
      } else {
        this.style.borderColor = '#ef4444';
      }
    });
  }
  
  // Form submission loading states
  const forms = document.querySelectorAll('.settings-form');
  forms.forEach(form => {
    form.addEventListener('submit', function() {
      const submitBtn = this.querySelector('button[type="submit"]');
      if (submitBtn) {
        submitBtn.disabled = true;
        submitBtn.textContent = 'Saving...';
        
        // Re-enable after 3 seconds as fallback
        setTimeout(() => {
          submitBtn.disabled = false;
          submitBtn.textContent = submitBtn.textContent.replace('Saving...', 'Save');
        }, 3000);
      }
    });
  });
  
  // Enhanced form validation
  const requiredFields = document.querySelectorAll('input[required], select[required]');
  requiredFields.forEach(field => {
    field.addEventListener('blur', function() {
      if (!this.value.trim()) {
        this.style.borderColor = '#ef4444';
      } else {
        this.style.borderColor = '#10b981';
      }
    });
  });
  
  // Auto-save draft functionality for text areas
  const textAreas = document.querySelectorAll('textarea');
  textAreas.forEach(textarea => {
    const draftKey = `draft_${textarea.name}`;
    
    // Load saved draft
    const savedDraft = localStorage.getItem(draftKey);
    if (savedDraft && !textarea.value) {
      textarea.value = savedDraft;
      textarea.style.borderColor = '#f59e0b';
      textarea.placeholder = 'Draft restored - ' + textarea.placeholder;
    }
    
    // Save draft on input
    textarea.addEventListener('input', function() {
      localStorage.setItem(draftKey, this.value);
    });
    
    // Clear draft on successful save
    textarea.closest('form').addEventListener('submit', function() {
      localStorage.removeItem(draftKey);
    });
  });
  
  function showThemePreview(themeName, themeValue) {
    // Create temporary notification
    const notification = document.createElement('div');
    notification.style.cssText = `
      position: fixed;
      top: 20px;
      right: 20px;
      background: linear-gradient(135deg, #10b981, #059669);
      color: white;
      padding: 12px 20px;
      border-radius: 8px;
      font-weight: 600;
      z-index: 10000;
      box-shadow: 0 4px 15px rgba(0,0,0,0.3);
      transform: translateX(100%);
      transition: transform 0.3s ease;
    `;
    
    const themeNames = {
      'standard': 'Standard',
      'minimal': 'Minimal',
      'enhanced': 'Enhanced',
      'animated': 'Animated',
      'studio': 'Studio',
      'spotlight': 'Spotlight',
      'backstage': 'Backstage',
      'concert-hall': 'Concert Hall',
      'grid': '3D Grid',
      'dynamic': 'Dynamic Colors',
      'dark-glitch': 'Dark Glitch'
    };
    
    notification.textContent = `${themeName.replace('_', ' ').replace(/\b\w/g, l => l.toUpperCase())} theme: ${themeNames[themeValue] || themeValue}`;
    document.body.appendChild(notification);
    
    // Animate in
    setTimeout(() => {
      notification.style.transform = 'translateX(0)';
    }, 100);
    
    // Remove after 3 seconds
    setTimeout(() => {
      notification.style.transform = 'translateX(100%)';
      setTimeout(() => {
        document.body.removeChild(notification);
      }, 300);
    }, 3000);
  }
  
  // Keyboard shortcuts for tab navigation
  document.addEventListener('keydown', function(e) {
    if (e.ctrlKey || e.metaKey) {
      const tabShortcuts = {
        '1': 'general',
        '2': 'youtube',
        '3': 'upload',
        '4': 'paths',
        '5': 'library',
        '6': 'arl',
        '7': 'cache',
        '8': 'security'
      };
      
      if (tabShortcuts[e.key]) {
        e.preventDefault();
        const targetButton = document.querySelector(`[data-tab="${tabShortcuts[e.key]}"]`);
        if (targetButton) {
          targetButton.click();
        }
      }
    }
  });
  
  // Add tooltips for theme options
  const themeOptions = document.querySelectorAll('select[name*="theme"] option');
  themeOptions.forEach(option => {
    const descriptions = {
      'standard': 'Clean, minimal layout with standard functionality',
      'minimal': 'Simplified interface with essential features only',
      'enhanced': 'Rich layout with animations and enhanced visuals',
      'animated': 'Dynamic interface with smooth animations',
      'studio': 'Professional layout optimized for detailed viewing',
      'spotlight': 'Focus-driven design highlighting key content',
      'backstage': 'Behind-the-scenes style with technical details',
      'concert-hall': 'Immersive experience with atmospheric design',
      'grid': '3D grid background with futuristic styling',
      'dynamic': 'Adaptive colors based on album artwork',
      'dark-glitch': 'Dark theme with glitch effects and red accents'
    };
    
    if (descriptions[option.value]) {
      option.title = descriptions[option.value];
    }
  });
  
  // Initialize any existing alerts for auto-dismiss
  const alerts = document.querySelectorAll('.alert');
  alerts.forEach(alert => {
    // Auto-dismiss success alerts after 5 seconds
    if (alert.classList.contains('alert-success')) {
      setTimeout(() => {
        alert.style.opacity = '0';
        alert.style.transform = 'translateY(-10px)';
        setTimeout(() => {
          alert.remove();
        }, 300);
      }, 5000);
    }
  });

  // Audio Processing Controls
  const volumeSlider = document.getElementById('volume_adjustment');
  const volumeDisplay = document.getElementById('volumeDisplayValue');
  
  if (volumeSlider && volumeDisplay) {
    // Update volume display when slider changes
    volumeSlider.addEventListener('input', function() {
      volumeDisplay.textContent = `${parseFloat(this.value).toFixed(1)} dB`;
    });
  }

  // Library Scan Controls (with live 500ms polling)
  const scanLibraryBtn = document.getElementById('scanLibraryBtn');
  const libStatArtists = document.getElementById('libStatArtists');
  const libStatAlbums = document.getElementById('libStatAlbums');
  const libStatTracks = document.getElementById('libStatTracks');
  const libLastScanText = document.getElementById('libLastScanText');
  const libProgressBox = document.getElementById('libProgressBox');
  const libProgressCounter = document.getElementById('libProgressCounter');
  const libProgressPercent = document.getElementById('libProgressPercent');
  const libProgressFill = document.getElementById('libProgressFill');
  const libCurrentFile = document.getElementById('libCurrentFile');

  let libPollTimer = null;
  let wasScanning = false;

  function stopLibraryPolling() {
    if (libPollTimer) {
      clearInterval(libPollTimer);
      libPollTimer = null;
    }
  }

  function renderLibraryStatus(status) {
    if (!status) return;
    const counts = status.counts || {};
    const artistsCount = status.artists_count ?? counts.artists ?? 0;
    const albumsCount = status.albums_count ?? counts.albums ?? 0;
    const tracksCount = status.running
      ? (status.scanned_files ?? counts.tracks ?? 0)
      : (counts.tracks ?? status.scanned_files ?? 0);

    if (libStatArtists) libStatArtists.textContent = artistsCount;
    if (libStatAlbums) libStatAlbums.textContent = albumsCount;
    if (libStatTracks) libStatTracks.textContent = tracksCount;

    if (status.running) {
      wasScanning = true;
      if (scanLibraryBtn) {
        scanLibraryBtn.disabled = true;
        scanLibraryBtn.textContent = 'Scanning…';
      }
      if (libProgressBox) libProgressBox.style.display = 'block';
      const total = status.total_files || 0;
      const scanned = status.scanned_files || 0;
      const pct = Math.max(0, Math.min(100, status.percent || 0));
      if (libProgressCounter) {
        libProgressCounter.textContent = total > 0 ? `${scanned} / ${total} files` : 'Counting files…';
      }
      if (libProgressPercent) libProgressPercent.textContent = `${pct}%`;
      if (libProgressFill) libProgressFill.style.width = `${pct}%`;
      if (libCurrentFile) libCurrentFile.textContent = status.current_file || '';
      if (libLastScanText) {
        libLastScanText.textContent = `Scanning ${status.music_dir || '/music'}…`;
      }
      if (!libPollTimer) {
        libPollTimer = setInterval(loadLibraryStatus, 500);
      }
      return;
    }

    // Scan is not running
    stopLibraryPolling();
    if (scanLibraryBtn) {
      scanLibraryBtn.disabled = false;
      scanLibraryBtn.textContent = 'Scan Library';
    }

    if (wasScanning) {
      wasScanning = false;
      if (libProgressBox) libProgressBox.style.display = 'block';
      if (libProgressFill) libProgressFill.style.width = status.error ? `${status.percent || 0}%` : '100%';
      if (libProgressPercent) libProgressPercent.textContent = status.error ? `${status.percent || 0}%` : '100%';
      if (libProgressCounter) {
        const total = status.total_files || tracksCount;
        libProgressCounter.textContent = `${total} / ${total} files`;
      }
      if (libCurrentFile) {
        libCurrentFile.textContent = status.error ? `Error: ${status.error}` : 'Scan complete.';
      }
      if (status.error) {
        if (window.toast && typeof window.toast.error === 'function') {
          window.toast.error('Library scan failed: ' + status.error);
        }
      } else if (window.toast && typeof window.toast.success === 'function') {
        window.toast.success(`Library scanned: ${artistsCount} artists, ${albumsCount} albums`);
      }
    }

    if (libLastScanText) {
      const finished = status.finished_at || status.last_scan;
      if (status.error) {
        libLastScanText.textContent = `Last scan failed: ${status.error}`;
      } else if (status.scanned && finished) {
        const dt = new Date(finished);
        const formatted = isNaN(dt.getTime()) ? finished : dt.toLocaleString();
        libLastScanText.textContent = `Last scan: ${formatted} (${status.duration_ms || 0} ms — ${status.music_dir || '/music'})`;
      } else {
        libLastScanText.textContent = `Not scanned yet (target directory: ${status.music_dir || '/music'})`;
      }
    }
  }

  function loadLibraryStatus() {
    fetch('/api/library/status', { credentials: 'same-origin' })
      .then(r => r.json())
      .then(data => {
        if (data && data.ok) renderLibraryStatus(data.status);
      })
      .catch(() => {
        stopLibraryPolling();
        if (libLastScanText) libLastScanText.textContent = 'Unable to load library scan status.';
      });
  }

  if (scanLibraryBtn) {
    loadLibraryStatus();
    scanLibraryBtn.addEventListener('click', async function() {
      scanLibraryBtn.disabled = true;
      scanLibraryBtn.textContent = 'Scanning…';
      try {
        const csrfMeta = document.querySelector('meta[name="csrf-token"]');
        const res = await fetch('/api/library/scan', {
          method: 'POST',
          credentials: 'same-origin',
          headers: {
            'X-CSRFToken': csrfMeta ? csrfMeta.content : ''
          }
        });
        const data = await res.json().catch(() => ({}));
        if (data && data.status) {
          renderLibraryStatus(data.status);
        }
        if (res.status === 409) {
          if (window.toast && typeof window.toast.info === 'function') {
            window.toast.info('A library scan is already in progress');
          }
        } else if (!res.ok || !data.ok) {
          scanLibraryBtn.disabled = false;
          scanLibraryBtn.textContent = 'Scan Library';
          const msg = (data && data.error) || 'Library scan failed';
          if (window.toast && typeof window.toast.error === 'function') {
            window.toast.error(msg);
          }
        }
      } catch (err) {
        scanLibraryBtn.disabled = false;
        scanLibraryBtn.textContent = 'Scan Library';
        if (window.toast && typeof window.toast.error === 'function') {
          window.toast.error('Library scan error: ' + err.message);
        }
      }
    });
  }

  // FFmpeg guide function
  window.showFFmpegGuide = function() {
    const guideText = `
FFmpeg Setup Required for Audio Conversion:

OPTION 1 - Using winget (Windows 10/11):
Open PowerShell as Administrator and run:
> winget install "FFmpeg (Essentials Build)"

OPTION 2 - Manual Installation:
1. Download from: https://www.gyan.dev/ffmpeg/builds/
2. Extract to C:\\ffmpeg
3. Add C:\\ffmpeg\\bin to Windows PATH
4. Restart Deemarr

OPTION 3 - Using Chocolatey:
> choco install ffmpeg

After installing FFmpeg, restart Deemarr and WAV conversion will work!
    `;
    
    if (confirm(guideText + '\n\nWould you like to visit the FFmpeg download page?')) {
      window.open('https://www.gyan.dev/ffmpeg/builds/', '_blank');
    }
  };
});
