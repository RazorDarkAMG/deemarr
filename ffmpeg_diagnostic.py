#!/usr/bin/env python3
"""
FFmpeg Diagnostic Tool for DeemonWeb
Helps diagnose FFmpeg installation and detection issues
"""

import subprocess
import sys
import os
from pathlib import Path

def test_ffmpeg_path(path):
    """Test if FFmpeg is available at a specific path"""
    try:
        result = subprocess.run(
            [path, '-version'], 
            capture_output=True, 
            text=True, 
            timeout=10,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0
        )
        
        if result.returncode == 0 and 'ffmpeg version' in result.stdout.lower():
            version_line = result.stdout.split('\n')[0]
            return True, version_line
        else:
            return False, f"Exit code: {result.returncode}, stderr: {result.stderr[:100]}"
            
    except Exception as e:
        return False, str(e)

def main():
    print("🔧 DeemonWeb FFmpeg Diagnostic Tool")
    print("=" * 50)
    
    # Common FFmpeg installation paths
    paths_to_check = [
        'ffmpeg',  # System PATH
        'ffmpeg.exe',  # Windows
        r'C:\ffmpeg\bin\ffmpeg.exe',  # Common Windows install
        r'C:\Program Files\ffmpeg\bin\ffmpeg.exe',  # Program Files
        r'C:\Program Files (x86)\ffmpeg\bin\ffmpeg.exe',  # Program Files x86
        '/usr/local/bin/ffmpeg',  # macOS Homebrew
        '/usr/bin/ffmpeg',  # Linux system
        '/opt/homebrew/bin/ffmpeg',  # macOS Apple Silicon
    ]
    
    found_working = []
    failed_paths = []
    
    print("🔍 Testing FFmpeg paths...")
    print()
    
    for path in paths_to_check:
        print(f"Testing: {path}")
        success, info = test_ffmpeg_path(path)
        
        if success:
            print(f"  ✅ FOUND: {info}")
            found_working.append((path, info))
        else:
            print(f"  ❌ FAILED: {info}")
            failed_paths.append((path, info))
        print()
    
    print("=" * 50)
    print("📊 RESULTS:")
    print()
    
    if found_working:
        print(f"✅ Found {len(found_working)} working FFmpeg installation(s):")
        for path, info in found_working:
            print(f"  • {path}: {info}")
        print()
        print("🎉 FFmpeg is available! Your DeemonWeb should work.")
        
        # Test a simple conversion
        best_path = found_working[0][0]
        print(f"🧪 Testing audio conversion with: {best_path}")
        
        try:
            # Test basic format info
            result = subprocess.run([best_path, '-f', 'lavfi', '-i', 'sine=frequency=1000:duration=1', '-t', '0.1', '-f', 'null', '-'], 
                                  capture_output=True, text=True, timeout=5)
            if result.returncode == 0:
                print("  ✅ Audio processing test PASSED")
            else:
                print("  ⚠️ Audio processing test failed, but FFmpeg is installed")
        except Exception as e:
            print(f"  ⚠️ Could not test audio processing: {e}")
        
    else:
        print("❌ No working FFmpeg installations found!")
        print()
        print("🛠️ TO FIX THIS:")
        print("1. Install FFmpeg using one of these methods:")
        print("   • Windows: winget install 'FFmpeg (Essentials Build)'")
        print("   • Windows: Download from https://www.gyan.dev/ffmpeg/builds/")
        print("   • macOS: brew install ffmpeg")
        print("   • Linux: sudo apt install ffmpeg")
        print()
        print("2. Make sure FFmpeg is in your PATH")
        print("3. Restart DeemonWeb after installation")
        print()
        print("📝 Detailed failure reasons:")
        for path, error in failed_paths:
            print(f"  • {path}: {error}")
    
    print()
    print("🔄 Run this script again after installing FFmpeg to verify")
    input("Press Enter to exit...")

if __name__ == '__main__':
    main()
