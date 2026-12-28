#!/bin/bash

echo "==============================================="
echo " DeemonWeb v2.1 - Batch Operations Update"
echo "==============================================="
echo ""
echo "Starting DeemonWeb with batch upload optimizations..."
echo "- Max 25 files per batch upload"
echo "- 8-thread server configuration"
echo "- Enhanced memory management"
echo ""
echo "For large music collections (200+ files):"
echo "Use: python3 batch_uploader.py \"/path/to/music\""
echo ""
echo "==============================================="

# Get the directory where the script is located
SCRIPT_DIR="$( cd "$( dirname "${BASH_SOURCE[0]}" )" &> /dev/null && pwd )"
cd "$SCRIPT_DIR"

echo "[*] Setting up Python environment..."

# Check if virtual environment exists
if [ ! -d "venv" ]; then
    echo "[*] Creating virtual environment..."
    python3 -m venv venv
fi

echo "[*] Activating virtual environment..."
source venv/bin/activate

echo "[*] Installing/updating requirements..."
pip install --upgrade pip
pip install -r requirements.txt

echo "[*] Launching DeemonWeb on port 9444..."
export FLASK_ENV=production

echo "Exporting monitored artists..."
if command -v deemon &> /dev/null; then
    deemon show artists --filter id,name --export app_data/artists.csv
else
    echo "Note: deemon command not found, skipping artist export"
fi

echo ""
echo "Starting server..."
echo "Open your browser to: http://localhost:9444"
echo "Press Ctrl+C to stop the server"
echo ""

python3 app.py
