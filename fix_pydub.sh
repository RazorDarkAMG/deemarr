#!/bin/bash
echo "==============================================="
echo "DeemonWeb Audio Conversion - Quick Fix"
echo "==============================================="
echo ""
echo "Problem: pydub library is missing"
echo "Solution: Installing pydub now..."
echo ""

pip install pydub==0.25.1

echo ""
echo "Verifying installation..."
if python -c "import pydub; print('✅ pydub installed successfully')" 2>/dev/null; then
    echo ""
    echo "==============================================="
    echo "SUCCESS! WAV conversion should now work"
    echo "==============================================="
    echo ""
    echo "Next steps:"
    echo "1. Restart DeemonWeb"
    echo "2. Try uploading a WAV file"
    echo "3. Should convert to MP3 automatically"
    echo ""
else
    echo ""
    echo "❌ Installation failed. Trying alternative method..."
    echo ""
    pip install --user pydub==0.25.1
    echo ""
    echo "If this also fails, run:"
    echo "  pip install --upgrade pip"
    echo "  pip install pydub"
fi

read -p "Press Enter to continue..."
