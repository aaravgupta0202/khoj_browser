"""
Khoj Browser — Build Script
=============================

Compiles the PyQt5 Khoj Browser into a standalone, single-file executable using
PyInstaller. It removes previous builds, sets the application name, and strips
the console window.
"""

import PyInstaller.__main__
import os
import shutil

def build_executable():
    """Clean the workspace and build the single-file executable."""
    # Clean up previous builds
    if os.path.exists('dist'):
        shutil.rmtree('dist')
    if os.path.exists('build'):
        shutil.rmtree('build')
        
    PyInstaller.__main__.run([
        'src/main.py',              # Entry point
        '--name=KhojBrowser',       # Output executable name
        '--windowed',               # No console window
        '--onefile',                # Single executable
        '--noconsole',              # Strip console on Windows
        '--icon=src/assets/icons/browser/khoj_final.png', # Add window icon
        # Ensure our custom HTML templates and icons are bundled
        '--add-data=src/assets:assets',
    ])

if __name__ == '__main__':
    build_executable()