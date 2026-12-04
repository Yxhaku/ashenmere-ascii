"""Fixed Sharp Default expectations captured before timing changes."""
from dataclasses import asdict
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import unittest

import numpy as np
from PIL import Image, features

from ashenmere_ascii.workspace import sharp_size, startup_settings
from ashenmere_ascii import studio_engine
from ashenmere_ascii.studio_engine import Renderer, Settings, font_for


FIXTURES = Path(__file__).resolve().parents[1] / 'baseline' / 'sharp-default'
MANIFEST = json.loads((FIXTURES / 'manifest.json').read_text(encoding='utf-8'))


def digest(data):
    return sha256(data).hexdigest()


def fixture_rgb(test, case):
    path = FIXTURES / case['input']
    try:
        data = path.read_bytes()
    except FileNotFoundError:
        test.skipTest(f'Historical fixture unavailable: {path.name}')
    test.assertEqual(digest(data), case['input_sha256'], f'Fixture hash: {path.name}')
    with Image.open(BytesIO(data)) as image:
        return np.array(image)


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
        env = MANIFEST['environment']
        font_path = Path(font_for(Settings(), 24).path)
        if (not font_path.is_file() or digest(font_path.read_bytes()) != env['font']['sha256']
                or features.version_module('freetype2') != env['freetype']):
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
