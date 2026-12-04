"""Fixed Sharp Default expectations captured before timing changes."""
from dataclasses import asdict
from hashlib import sha256
from io import BytesIO
import json
import math
from pathlib import Path
import unittest

import numpy as np
from PIL import Image, features

from ashenmere_ascii.studio import sharp_size, startup_settings
from ashenmere_ascii import studio_engine
from ashenmere_ascii.studio_engine import Renderer, Settings, font_for


FIXTURES = Path(__file__).resolve().parents[1] / 'baseline' / 'sharp-default'
MANIFEST = json.loads((FIXTURES / 'manifest.json').read_text(encoding='utf-8'))
PUBLIC_FIXTURES = FIXTURES.parent / 'public-synthetic'
PUBLIC_MANIFEST = json.loads((PUBLIC_FIXTURES / 'manifest.json').read_text(encoding='utf-8'))


def digest(data):
    return sha256(data).hexdigest()


def _load_png_rgb(test, path, expected_sha256):
    data = path.read_bytes()
    test.assertEqual(digest(data), expected_sha256, f'Fixture hash: {path.name}')
    with Image.open(BytesIO(data)) as image:
        return np.array(image)


def fixture_rgb(test, case):
    path = FIXTURES / case['input']
    try:
        return _load_png_rgb(test, path, case['input_sha256'])
    except FileNotFoundError:
        test.skipTest(f'Historical fixture unavailable: {path.name}')


def public_fixture_rgb(test, case):
    path = PUBLIC_FIXTURES / case['input']
    test.assertTrue(path.is_file(), f'Missing public synthetic fixture: {path}')
    return _load_png_rgb(test, path, case['input_sha256'])


def has_recorded_font_and_freetype(env):
    try:
        font_path = Path(font_for(Settings(), 24).path)
    except ValueError:
        return False
    return (
        font_path.is_file()
        and digest(font_path.read_bytes()) == env['font']['sha256']
        and features.version_module('freetype2') == env['freetype']
    )


def portable_glyph_atlas(ramp, font_name, cw, ch, normalize):
    """Deterministic pure-NumPy glyph atlas independent of host fonts and FreeType."""
    del font_name, normalize
    yy = np.linspace(-1.0, 1.0, ch, dtype=np.float32)[:, None]
    xx = np.linspace(-1.0, 1.0, cw, dtype=np.float32)[None, :]
    non_space = [idx for idx, char in enumerate(ramp) if char != ' ']
    rank_map = {idx: pos / max(1, len(non_space) - 1) for pos, idx in enumerate(non_space)}
    masks = np.zeros((len(ramp), ch, cw), dtype=np.uint8)
    for idx, char in enumerate(ramp):
        if char == ' ':
            continue
        pos = rank_map[idx]
        jitter = 0.025 * math.sin(ord(char) * 1.7 + idx * 0.9)
        target = min(0.65, max(0.04, 0.04 + 0.61 * pos + jitter))
        variant = idx % 4
        if variant == 0:
            field = np.sqrt((xx * 1.05) ** 2 + (yy * 0.85) ** 2)
        elif variant == 1:
            field = 0.65 * np.abs(xx) + 0.55 * np.abs(yy)
        elif variant == 2:
            field = np.minimum(np.abs(xx - 0.55 * yy), np.abs(xx + 0.55 * yy)) + 0.35 * (yy ** 2)
        else:
            field = np.maximum(np.abs(xx) * 0.95, np.abs(yy) * 0.8)
        threshold = float(np.quantile(field, target))
        soft = np.clip((threshold + 0.14 - field) / 0.28, 0.0, 1.0)
        masks[idx] = np.rint(soft * 255.0).astype(np.uint8)
    masks.setflags(write=False)
    return masks


class HistoricalRenderer(Renderer):
    """Keep the historical raster contract executable without a shipping mode."""
    def cells(self, rgb):
        adjusted, _, density, ids, active = self.prepare_cells(rgb)
        return ids, self.stock_colors(adjusted,density), active

    def paint(self, *args):
        return studio_engine.compose(*args)


class SharpDefaultBaseline(unittest.TestCase):
    def test_startup_and_auto_sharp(self):
        self.assertEqual(asdict(startup_settings()), MANIFEST['startup_settings'])
        for w, h, cols, out_w, out_h in MANIFEST['auto_sharp_examples']:
            self.assertEqual(sharp_size(w, h, cols), (out_w, out_h))

    def test_cells_and_text(self):
        for case in MANIFEST['cases']:
            with self.subTest(input=case['input']):
                renderer, rgb = self.load_case(case)
                ids, colors, active = renderer.cells(rgb)
                expected = case['sha256']
                self.assertEqual(list(ids.shape), case['grid_shape'])
                self.assertEqual(digest(ids.astype('<i4').tobytes()), expected['ids_i32le'])
                self.assertEqual(digest(colors.tobytes()), expected['colors_u8'])
                self.assertEqual(digest(active.astype('u1').tobytes()), expected['active_u8'])
                self.assertEqual(digest(renderer.text(rgb).encode('utf-8')), expected['txt_utf8'])

    def test_calibrated_atlas_and_pixels(self):
        if not has_recorded_font_and_freetype(MANIFEST['environment']):
            self.skipTest('Sharp Default pixel baseline needs the recorded font and FreeType')
        for case in MANIFEST['cases']:
            with self.subTest(input=case['input']):
                renderer, rgb = self.load_case(case)
                image = renderer.render(rgb)
                self.assertEqual(image.mode, case['image_mode'])
                self.assertEqual(image.size, (renderer.s.width, renderer.s.height))
                self.assertEqual(digest(renderer.masks.tobytes()), case['sha256']['atlas_u8'])
                self.assertEqual(digest(image.tobytes()), case['sha256']['pixels_u8'])

    def load_case(self, case):
        rgb = fixture_rgb(self, case)
        return HistoricalRenderer(Settings(**case['settings'])), rgb


class PublicSyntheticSharpBaseline(unittest.TestCase):
    def test_cells_and_text(self):
        for case in PUBLIC_MANIFEST['cases']:
            with self.subTest(input=case['input']):
                renderer, rgb = self.load_case(case)
                ids, colors, active = renderer.cells(rgb)
                expected = case['sharp_default']
                self.assertEqual(list(ids.shape), case['grid_shape'])
                self.assertEqual(digest(ids.astype('<i4').tobytes()), expected['ids_i32le'])
                self.assertEqual(digest(colors.tobytes()), expected['colors_u8'])
                self.assertEqual(digest(active.astype('u1').tobytes()), expected['active_u8'])
                self.assertEqual(digest(renderer.text(rgb).encode('utf-8')), expected['txt_utf8'])

    def test_calibrated_atlas_and_pixels(self):
        if not has_recorded_font_and_freetype(PUBLIC_MANIFEST['environment']):
            self.skipTest('Public synthetic pixel baseline needs the recorded font and FreeType')
        for case in PUBLIC_MANIFEST['cases']:
            with self.subTest(input=case['input']):
                renderer, rgb = self.load_case(case)
                image = renderer.render(rgb)
                expected = case['sharp_default']
                self.assertEqual(image.mode, case['image_mode'])
                self.assertEqual(image.size, (renderer.s.width, renderer.s.height))
                self.assertEqual(digest(renderer.masks.tobytes()), expected['atlas_u8'])
                self.assertEqual(digest(image.tobytes()), expected['pixels_u8'])

    def load_case(self, case):
        rgb = public_fixture_rgb(self, case)
        return HistoricalRenderer(Settings(**case['settings'])), rgb
