#!/bin/bash
set -e

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m' # No Color

# Logging setup
LOGDIR="logs"
mkdir -p "$LOGDIR"
LOGFILE="$LOGDIR/setup_$(date +%Y-%m-%d_%H%M%S).log"

log() {
    echo "[$(date '+%Y-%m-%d %H:%M:%S')] $1" >> "$LOGFILE"
}

print_header() {
    echo -e "${BLUE}================================================================${NC}"
    echo -e "${BLUE}               DeemonWeb - First Time Setup${NC}"
    echo -e "${BLUE}================================================================${NC}"
    echo ""
}

print_step() {
    echo -e "${BLUE}[$1] $2${NC}"
    log "STEP $1: $2"
}

print_success() {
    echo -e "    ${GREEN}✅ $1${NC}"
    log "SUCCESS: $1"
}

print_warning() {
    echo -e "    ${YELLOW}⚠️ $1${NC}"
    log "WARNING: $1"
}

print_error() {
    echo -e "    ${RED}❌ $1${NC}"
    log "ERROR: $1"
}

# Detect OS
if [[ "$OSTYPE" == "linux-gnu"* ]]; then
    OS="linux"
elif [[ "$OSTYPE" == "darwin"* ]]; then
    OS="macos"
else
    OS="unknown"
fi

print_header

echo "This will automatically install everything needed:"
echo " • Python packages (pydub, ffmpeg-python, etc.)"
echo " • FFmpeg (audio conversion engine)"
echo " • Package managers (Homebrew on macOS, apt packages on Linux)"
echo ""
echo "Detected OS: $OS"
echo "Estimated time: 3-5 minutes"
echo ""

read -p "Continue with automatic setup? (y/N): " -n 1 -r
echo ""
if [[ ! $REPLY =~ ^[Yy]$ ]]; then
    echo "Setup cancelled."
    exit 0
fi

echo ""
echo "================================================================"
echo "                    STARTING SETUP..."
echo "================================================================"

log "Starting DeemonWeb First Time Setup on $OS"
echo "Setup log: $LOGFILE"
echo ""

# Step 1: Check Python
print_step "1/6" "Checking Python installation..."
if command -v python3 &> /dev/null; then
    PYTHON_VERSION=$(python3 --version)
    print_success "Python found: $PYTHON_VERSION"
    PYTHON_CMD="python3"
elif command -v python &> /dev/null; then
    PYTHON_VERSION=$(python --version)
    print_success "Python found: $PYTHON_VERSION"
    PYTHON_CMD="python"
else
    print_error "Python not found! Please install Python 3.8+"
    if [[ "$OS" == "macos" ]]; then
        echo "    Install with: brew install python3"
    elif [[ "$OS" == "linux" ]]; then
        echo "    Install with: sudo apt install python3 python3-pip"
    fi
    exit 1
fi
echo ""

# Step 2: Install package manager
print_step "2/6" "Setting up package manager..."
if [[ "$OS" == "macos" ]]; then
    if ! command -v brew &> /dev/null; then
        echo "    Installing Homebrew..."
        /bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)" >> "$LOGFILE" 2>&1
        print_success "Homebrew installed"
    else
        print_success "Homebrew already installed"
    fi
elif [[ "$OS" == "linux" ]]; then
    if command -v apt &> /dev/null; then
        echo "    Updating package lists..."
        sudo apt update >> "$LOGFILE" 2>&1
        print_success "Package lists updated"
    elif command -v yum &> /dev/null; then
        echo "    Updating package lists..."
        sudo yum update -y >> "$LOGFILE" 2>&1
        print_success "Package lists updated"
    elif command -v pacman &> /dev/null; then
        echo "    Updating package lists..."
        sudo pacman -Sy >> "$LOGFILE" 2>&1
        print_success "Package lists updated"
    else
        print_warning "Unknown package manager, some installations may fail"
    fi
fi
echo ""

# Step 3: Install FFmpeg
print_step "3/6" "Installing FFmpeg (Audio Processing Engine)..."
if command -v ffmpeg &> /dev/null; then
    print_success "FFmpeg already installed"
else
    echo "    Installing FFmpeg..."
    if [[ "$OS" == "macos" ]]; then
        brew install ffmpeg >> "$LOGFILE" 2>&1
    elif [[ "$OS" == "linux" ]]; then
        if command -v apt &> /dev/null; then
            sudo apt install -y ffmpeg >> "$LOGFILE" 2>&1
        elif command -v yum &> /dev/null; then
            sudo yum install -y ffmpeg >> "$LOGFILE" 2>&1
        elif command -v pacman &> /dev/null; then
            sudo pacman -S --noconfirm ffmpeg >> "$LOGFILE" 2>&1
        else
            print_error "Cannot install FFmpeg automatically on this system"
            echo "    Please install FFmpeg manually"
        fi
    fi
    
    if command -v ffmpeg &> /dev/null; then
        print_success "FFmpeg installed successfully"
    else
        print_error "FFmpeg installation failed"
    fi
fi
echo ""

# Step 4: Install Git
print_step "4/6" "Checking Git installation..."
if command -v git &> /dev/null; then
    print_success "Git already installed"
else
    echo "    Installing Git..."
    if [[ "$OS" == "macos" ]]; then
        brew install git >> "$LOGFILE" 2>&1
    elif [[ "$OS" == "linux" ]]; then
        if command -v apt &> /dev/null; then
            sudo apt install -y git >> "$LOGFILE" 2>&1
        elif command -v yum &> /dev/null; then
            sudo yum install -y git >> "$LOGFILE" 2>&1
        elif command -v pacman &> /dev/null; then
            sudo pacman -S --noconfirm git >> "$LOGFILE" 2>&1
        fi
    fi
    print_success "Git installed"
fi
echo ""

# Step 5: Install Python packages
print_step "5/6" "Installing Python packages..."

echo "    Upgrading pip..."
$PYTHON_CMD -m pip install --upgrade pip >> "$LOGFILE" 2>&1

echo "    Installing requirements from requirements.txt..."
if [ -f "requirements.txt" ]; then
    $PYTHON_CMD -m pip install -r requirements.txt >> "$LOGFILE" 2>&1
    if [ $? -eq 0 ]; then
        print_success "All requirements.txt packages installed"
    else
        print_warning "Some packages from requirements.txt failed, installing essentials manually..."
    fi
else
    print_warning "requirements.txt not found, installing essential packages manually..."
fi

echo "    Installing essential packages..."
PACKAGES=(
    "pydub>=0.25.1"
    "ffmpeg-python>=0.2.0"
    "Flask==3.0.2"
    "waitress==3.0.0"
    "requests==2.32.3"
    "mutagen==1.47.0"
    "Flask-Login==0.6.3"
    "yt-dlp"
    "psutil>=5.9.0"
)

for package in "${PACKAGES[@]}"; do
    echo "      Installing $package..."
    $PYTHON_CMD -m pip install "$package" >> "$LOGFILE" 2>&1
    if [ $? -ne 0 ]; then
        print_warning "Failed to install $package"
    fi
done

print_success "Python packages installation completed"
echo ""

# Step 6: Verify installations
print_step "6/6" "Verifying installations..."

echo "    Testing Python imports..."
$PYTHON_CMD -c "import pydub; print('✅ pydub working')" 2>/dev/null
if [ $? -eq 0 ]; then
    print_success "pydub verified"
else
    print_error "pydub verification failed"
fi

$PYTHON_CMD -c "import ffmpeg; print('✅ ffmpeg-python working')" 2>/dev/null
if [ $? -eq 0 ]; then
    print_success "ffmpeg-python verified"
else
    print_warning "ffmpeg-python verification failed (optional)"
fi

$PYTHON_CMD -c "import flask; print('✅ Flask working')" 2>/dev/null
if [ $? -eq 0 ]; then
    print_success "Flask verified"
else
    print_error "Flask verification failed"
fi

echo "    Testing FFmpeg..."
ffmpeg -version > /dev/null 2>&1
if [ $? -eq 0 ]; then
    print_success "FFmpeg verified"
    FFMPEG_STATUS="SUCCESS"
else
    print_error "FFmpeg verification failed"
    FFMPEG_STATUS="FAILED"
fi
echo ""

# Final Status Report
echo "================================================================"
echo "                    SETUP COMPLETE!"
echo "================================================================"
echo ""
echo "Installation Summary:"
echo "  ✅ Python: $PYTHON_VERSION"
if [[ "$FFMPEG_STATUS" == "SUCCESS" ]]; then
    echo "  ✅ FFmpeg: Working"
else
    echo "  ❌ FFmpeg: FAILED - Manual installation needed"
fi
echo "  ✅ Python Packages: Installed"
echo ""

log "Setup completed"

if [[ "$FFMPEG_STATUS" == "FAILED" ]]; then
    echo "⚠️ FFmpeg installation failed. DeemonWeb will work but WAV conversion"
    echo "   will be disabled. To fix:"
    if [[ "$OS" == "macos" ]]; then
        echo "   Run: brew install ffmpeg"
    elif [[ "$OS" == "linux" ]]; then
        echo "   Run: sudo apt install ffmpeg (Ubuntu/Debian)"
        echo "   Or:  sudo yum install ffmpeg (RHEL/CentOS)"
    fi
    echo ""
fi

echo "Next Steps:"
echo "  1. Run DeemonWeb: bash RUN.sh (or python3 app.py)"
echo "  2. Open browser to: http://localhost:5000"
echo "  3. Complete the setup wizard"
echo ""
echo "Setup log saved to: $LOGFILE"
echo ""

read -p "Start DeemonWeb now? (y/N): " -n 1 -r
echo ""
if [[ $REPLY =~ ^[Yy]$ ]]; then
    echo "Starting DeemonWeb..."
    if [ -f "RUN.sh" ]; then
        chmod +x RUN.sh
        ./RUN.sh
    elif [ -f "app.py" ]; then
        $PYTHON_CMD app.py
    else
        echo "Could not find RUN.sh or app.py"
        echo "Please start DeemonWeb manually"
    fi
fi

echo ""
echo "================================================================"
echo "               Setup Complete - DeemonWeb Ready!"
echo "================================================================"
