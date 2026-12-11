"""Isolated CPU render denoising; arrays stay in memory and are never recorded."""

import io
import sys

import numpy as np


def main():
    import pyoidn

    source = np.load(io.BytesIO(sys.stdin.buffer.read()), allow_pickle=False)
    images = {
        key: np.ascontiguousarray(source[key], dtype=np.float32)
        for key in ("color", "albedo", "normal")
        if key in source
    }
    output = np.empty_like(images["color"])
    with pyoidn.Device(pyoidn.OIDN_DEVICE_TYPE_CPU) as device:
        device.set_int("numThreads", 4)
        device.commit()
        with pyoidn.Filter(device, pyoidn.OIDN_FILTER_TYPE_RT) as flt:
            for name, image in {**images, "output": output}.items():
                flt.set_image(name, image, pyoidn.OIDN_FORMAT_FLOAT3)
            flt.set_bool("hdr", True)
            flt.set_int("quality", pyoidn.OIDN_QUALITY_HIGH)
            flt.commit()
            flt.execute()
            error = device.get_error()
            if error is not None:
                raise RuntimeError(error)
    # NumPy's direct file writer seeks when stdout is a pipe. Serialize in
    # memory first so the worker also works under subprocess.PIPE.
    encoded = io.BytesIO()
    np.save(encoded, output, allow_pickle=False)
    sys.stdout.buffer.write(encoded.getvalue())


if __name__ == "__main__":
    main()
