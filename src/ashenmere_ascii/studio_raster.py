"""Natural's pixel compositor, separated from glyph selection and media I/O.

All blending uses the original unsigned integer rounding rule. The WebGPU
compositor receives the same atlas and cell data.
"""
import cv2
import numpy as np
from PIL import Image


def compose(masks, ids, colors, active, background, transparent, size):
    rows, cols = ids.shape
    ch, cw = masks.shape[1:]
    h, w = rows * ch, cols * cw
    mask = masks[ids] * active[:, :, None, None]
    if transparent:
        alpha = mask.transpose(0, 2, 1, 3).reshape(h, w)
        pix = cv2.resize(colors, (w, h), interpolation=cv2.INTER_NEAREST)
        rgba = np.empty((h, w, 4), np.uint8)
        rgba[:, :, :3] = pix
        rgba[:, :, 3] = alpha
        tile = Image.fromarray(rgba)
    elif not np.any(background):
        # Native SIMD multiplication; division by 255 has no half-integer ties.
        alpha = mask.transpose(0, 2, 1, 3).reshape(h, w)
        pix = cv2.resize(colors, (w, h), interpolation=cv2.INTER_NEAREST)
        tile = Image.fromarray(cv2.multiply(pix, cv2.merge((alpha, alpha, alpha)), scale=1/255, dtype=cv2.CV_8U))
    else:
        # Blend in cell order, one channel at a time. Avoid expanding the
        # entire RGB color grid into multiple full-size uint16 RGB arrays.
        m = mask.astype(np.uint16)
        inv = 255 - m if np.any(background) else None
        out = np.empty((rows, ch, cols, cw, 3), np.uint8)
        for channel in range(3):
            value = colors[:, :, channel, None, None].astype(np.uint16) * m
            if background[channel]:
                value += int(background[channel]) * inv
            value += 127
            value //= 255
            out[..., channel] = value.transpose(0, 2, 1, 3)
        tile = Image.fromarray(out.reshape(h, w, 3))
    return tile.resize(size, Image.Resampling.LANCZOS) if tile.size != size else tile
