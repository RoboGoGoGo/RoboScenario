"""Bridge for a compatible RoboPolicy NativePolicy and instrumented environment."""

import base64
import io

import numpy as np

from .tasks import execute


def native_trial(task, environment, policy, metadata, checkpoint):
    from PIL import Image

    policy.reset(metadata, task["seed"])

    def act(instruction, obs):
        images = {}
        for name, pixels in obs["rgb"].items():
            if pixels.dtype != np.uint8 or pixels.ndim != 3 or pixels.shape[2] != 3:
                raise ValueError("Expected HWC uint8 RGB")
            stream = io.BytesIO()
            Image.fromarray(pixels).save(stream, format="PNG")
            images[name] = dict(
                encoding="png", data=base64.b64encode(stream.getvalue()).decode("ascii")
            )
        return policy.act(dict(images=images, state=np.asarray(obs["proprioception"]).tolist()))

    return dict(
        execute(task, environment, act), checkpoint=checkpoint, controller="robopolicy-native"
    )
