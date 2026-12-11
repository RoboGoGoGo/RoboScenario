import io
import struct

import numpy as np
from PIL import Image, PngImagePlugin

from roboscenario.architectural_pbr import metric_uv, portable_png


def test_architectural_uvs_use_metres_and_align_independent_wall_segments():
    positions = np.array([[0,0,0],[1.9,0,0],[0,0,1.9],[3.8,0,1.9]])
    normals = np.tile([0,-1,0],(len(positions),1))
    expected = np.array([[0,0],[1,0],[0,1],[2,1]])
    np.testing.assert_allclose(metric_uv(positions,normals,[1.9,1.9]),expected)
    a = metric_uv(positions[:2],normals[:2],[1.9,1.9])
    b = metric_uv(positions[1:],normals[1:],[1.9,1.9])
    np.testing.assert_array_equal(a[-1],b[0])


def test_png_metadata_normalization_keeps_16bit_pixels_and_compressed_data_exact():
    pixels = np.array([[0,255,256],[1024,32768,65535]],dtype=np.uint16)
    metadata = PngImagePlugin.PngInfo()
    metadata.add_text("Description","Original full bit depth architectural map")
    stream = io.BytesIO()
    Image.fromarray(pixels).save(stream,format="PNG",pnginfo=metadata)
    original = stream.getvalue()
    derivative = portable_png(original)

    def chunks(payload):
        offset, result = 8, []
        while offset < len(payload):
            size = struct.unpack(">I",payload[offset:offset+4])[0]+12
            result.append(payload[offset:offset+size])
            offset += size
        return result

    original_chunks, derived_chunks = chunks(original), chunks(derivative)
    assert derived_chunks == [c for c in original_chunks if c[4:8] in (b"IHDR",b"PLTE",b"IDAT",b"IEND",b"tRNS")]
    assert derived_chunks[0][16] == 16
    np.testing.assert_array_equal(np.asarray(Image.open(io.BytesIO(derivative))),pixels)
    assert b"Description" not in derivative
