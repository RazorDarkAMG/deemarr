#!/bin/bash
# update_ytdlp.sh - Script to update yt-dlp to fix YouTube format errors

echo "Updating yt-dlp to fix YouTube format errors..."

# Try different Python commands
if command -v python3 &> /dev/null; then
    echo "Using python3..."
    python3 -m pip install --upgrade yt-dlp
elif command -v python &> /dev/null; then
    echo "Using python..."
    python -m pip install --upgrade yt-dlp
elif command -v py &> /dev/null; then
    echo "Using py..."
    py -m pip install --upgrade yt-dlp
else
    echo "Python not found. Please install Python first."
    exit 1
fi

echo "yt-dlp update complete!"
echo "You can now try downloading from YouTube again."
