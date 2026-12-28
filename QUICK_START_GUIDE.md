# 🚀 DeemonWeb - First Time Setup Guide

## ⚡ **SUPER QUICK START** (For Impatient Users!)

### **Windows:**
1. **Right-click** `FIRST_TIME_SETUP.bat` → **"Run as administrator"**
2. **Press Y** when prompted
3. **Wait 3-5 minutes** for automatic installation
4. **Done!** DeemonWeb will start automatically

### **Linux/Mac:**
```bash
chmod +x FIRST_TIME_SETUP.sh
sudo ./FIRST_TIME_SETUP.sh
```

## 📋 **What Gets Installed Automatically**

### **🔧 Core Dependencies:**
- **Python packages**: pydub, FFmpeg-python, Flask, waitress, requests, mutagen, Flask-Login, yt-dlp, psutil
- **FFmpeg**: Audio conversion engine (multiple installation methods)
- **Package managers**: Chocolatey (Windows), Homebrew (macOS), apt/yum (Linux)
- **Git**: Version control (if missing)

### **🎵 Audio Processing Stack:**
- **pydub**: Primary audio manipulation library
- **FFmpeg**: Core audio/video processing engine  
- **mutagen**: MP3/FLAC tag editing
- **Volume normalization**: Professional audio processing

### **🌐 Web Framework:**
- **Flask**: Modern web framework
- **waitress**: Production WSGI server
- **Enhanced security**: Session management, CSRF protection

## 🛠️ **Manual Installation (If Needed)**

### **If Automatic Setup Fails:**

#### **Windows:**
```cmd
# Install Chocolatey
Set-ExecutionPolicy Bypass -Scope Process -Force; [System.Net.ServicePointManager]::SecurityProtocol = [System.Net.ServicePointManager]::SecurityProtocol -bor 3072; iex ((New-Object System.Net.WebClient).DownloadString('https://community.chocolatey.org/install.ps1'))

# Install FFmpeg
choco install ffmpeg -y
# OR
winget install "FFmpeg (Essentials Build)"

# Install Python packages
pip install -r requirements.txt
```

#### **macOS:**
```bash
# Install Homebrew
/bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"

# Install FFmpeg
brew install ffmpeg

# Install Python packages
pip3 install -r requirements.txt
```

#### **Linux (Ubuntu/Debian):**
```bash
# Update packages
sudo apt update

# Install FFmpeg
sudo apt install ffmpeg

# Install Python packages
pip3 install -r requirements.txt
```

## 🔍 **Troubleshooting**

### **Common Issues:**

#### **"Administrator Required" (Windows)**
- **Solution**: Right-click `FIRST_TIME_SETUP.bat` → "Run as administrator"

#### **"Python not found"**
- **Solution**: Install Python 3.8+ from [python.org](https://python.org/downloads)
- **Make sure**: "Add Python to PATH" is checked during installation

#### **FFmpeg Installation Fails**
- **Windows**: Download from [gyan.dev/ffmpeg](https://www.gyan.dev/ffmpeg/builds/)
- **macOS**: Run `brew install ffmpeg`
- **Linux**: Run `sudo apt install ffmpeg`

#### **Package Installation Fails**
```bash
# Upgrade pip first
python -m pip install --upgrade pip

# Install essentials manually
pip install pydub==0.25.1 flask waitress requests mutagen
```

#### **Permission Errors**
- **Windows**: Run Command Prompt as Administrator
- **Linux/Mac**: Use `sudo` for system packages

## ✅ **Verification**

After setup, you should see:
```
================================================================
                    SETUP COMPLETE!
================================================================

Installation Summary:
  ✅ Python: 3.x.x
  ✅ FFmpeg: Working
  ✅ Python Packages: Installed

Next Steps:
  1. Run DeemonWeb: double-click RUN.bat
  2. Open browser to: http://localhost:5000
  3. Complete the setup wizard
```

## 🎯 **What You'll Have After Setup**

### **Professional Audio Workflow:**
1. **Upload WAV files** → Auto-converts to 320kbps MP3
2. **Add album covers** → Embeds artwork in all files  
3. **Edit metadata** → Professional tagging system
4. **Organized library** → Artist/Album folder structure

### **Enhanced Features:**
- **Fast notifications** with smooth animations
- **Batch processing** for multiple files
- **Volume normalization** and audio enhancement
- **Universal format support** (WAV, FLAC, MP3, M4A, etc.)

### **Perfect for Music Producers:**
- **Suno AI integration**: Process AI-generated tracks
- **Professional workflow**: WAV → MP3 with covers
- **Latin music focus**: Reggaeton, Bachata, Salsa optimization
- **Award-winning quality**: Production-ready results

## 🆘 **Still Need Help?**

### **Setup Logs:**
Check `logs/setup_[timestamp].log` for detailed information

### **Run Diagnostics:**
```bash
python ffmpeg_diagnostic.py  # Test FFmpeg
python -c "import pydub; print('pydub working!')"  # Test pydub
```

### **Common Commands:**
```bash
# Start DeemonWeb
python app.py

# Test imports
python -c "import flask, pydub, mutagen; print('All working!')"

# Check FFmpeg
ffmpeg -version
```

The first-time setup handles 95% of installation issues automatically. Just run it as administrator and you'll be ready to create professional music in minutes! 🎵🚀
