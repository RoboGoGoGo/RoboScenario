#!/usr/bin/env bash
# One-time Ubuntu host setup for Docker with native CDI support.
# https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/latest/install-guide.html
set -euo pipefail
image=nvcr.io/nvidia/isaac-sim:6.0.1
nvidia-smi --query-gpu=name,driver_version --format=csv
docker info >/dev/null

if ! command -v nvidia-ctk >/dev/null; then
    echo 'Installing the NVIDIA Container Toolkit from NVIDIA’s signed stable repository.'
    sudo -v
    if ! command -v gpg >/dev/null || ! command -v curl >/dev/null; then
        sudo apt-get update
        sudo apt-get install -y --no-install-recommends curl gnupg ca-certificates
    fi
    tmp=$(mktemp -d)
    trap 'rm -rf -- "$tmp"' EXIT
    key=/usr/share/keyrings/nvidia-container-toolkit-keyring.gpg
    repo=/etc/apt/sources.list.d/nvidia-container-toolkit.list
    base=https://nvidia.github.io/libnvidia-container
    curl -fsSL "$base/gpgkey" | gpg --dearmor > "$tmp/key.gpg"
    curl -fsSL "$base/stable/deb/nvidia-container-toolkit.list" |
        sed "s|deb https://|deb [signed-by=$key] https://|g" > "$tmp/stable.list"
    grep -Fq "deb [signed-by=$key] $base/stable/deb/" "$tmp/stable.list"
    sudo install -m 0644 "$tmp/key.gpg" "$key"
    sudo install -m 0644 "$tmp/stable.list" "$repo"
    sudo apt-get update
    sudo apt-get install -y nvidia-container-toolkit
fi

sudo systemctl restart nvidia-cdi-refresh.service
nvidia-ctk cdi list
if docker image inspect "$image" >/dev/null 2>&1; then
    echo 'Testing the same GPU request as RoboScenario with the cached Isaac Sim image.'
    docker run --pull=never --rm --device nvidia.com/gpu=all --entrypoint nvidia-smi "$image" -L
else
    echo 'Isaac Sim image is not cached. Skipping the container test.'
fi
