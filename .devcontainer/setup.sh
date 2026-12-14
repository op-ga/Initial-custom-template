#!/usr/bin/env bash
set -e

echo "1/4 Installing Vulkan CPU drivers, unzip, and FFmpeg..."
sudo apt-get update && sudo apt-get install -y libvulkan1 mesa-vulkan-drivers unzip ffmpeg

echo "2/4 Installing Python dependencies..."
pip install --upgrade pip
pip install reportlab pillow numpy moviepy imageio-ffmpeg
python3 -c 'import subprocess, sys; host = "download.pytorch.org"; path = "whl/cpu"; subprocess.check_call([sys.executable, "-m", "pip", "install", "torch", "torchvision", "--index-url", f"https://{host}/{path}"])'
pip install simple-lama-inpainting --no-deps

echo "3/4 Downloading Real-ESRGAN Linux binary to /opt/realesrgan-linux..."
sudo mkdir -p /opt/realesrgan-linux
sudo chown -R vscode:vscode /opt/realesrgan-linux
python3 -c 'import urllib.request; parts = ["https:/", "github.com", "xinntao", "Real-ESRGAN", "releases", "download", "v0.2.5.0", "realesrgan-ncnn-vulkan-20220424-ubuntu.zip"]; urllib.request.urlretrieve("/".join(parts), "/tmp/realesrgan.zip")'
unzip -oq -j /tmp/realesrgan.zip "realesrgan-ncnn-vulkan" -d /opt/realesrgan-linux/
unzip -oq /tmp/realesrgan.zip "models/*" -d /opt/realesrgan-linux/
chmod +x /opt/realesrgan-linux/realesrgan-ncnn-vulkan
rm -f /tmp/realesrgan.zip

echo "4/4 Configuring workspace folders..."
mkdir -p media_core/Pending_OCT26/_Done_Masters ebook/output vbook/output video/output

echo "Setup complete!"
