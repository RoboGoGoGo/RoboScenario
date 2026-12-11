"""Generate an original, seamless woven-fabric color texture for native materials."""

import argparse
from pathlib import Path

import numpy as np
from PIL import Image


def weave(size=512):
    y, x = np.meshgrid(np.linspace(0, 1, size), np.linspace(0, 1, size), indexing="ij")
    warp, weft = np.cos(64 * np.pi * x), np.cos(64 * np.pi * y)
    over = (np.floor(32 * x).astype(int) + np.floor(32 * y).astype(int)) % 2 == 0
    threads = np.where(over, warp, weft)
    cross = np.where(over, weft, warp)
    slub = 0.008 * np.sin(18 * np.pi * x + 0.7) + 0.007 * np.sin(26 * np.pi * y + 1.3)
    light = 0.94 + 0.035 * threads + 0.012 * cross + slub
    pixels = np.rint(np.clip(light[..., None] * [1, 0.997, 0.989], 0, 1) * 255).astype(np.uint8)
    pixels[-1] = pixels[0]
    pixels[:, -1] = pixels[:, 0]
    return pixels


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(weave()).save(args.output, optimize=True)
    print(args.output)


if __name__ == "__main__":
    main()
