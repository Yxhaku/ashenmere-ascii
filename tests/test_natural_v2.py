"""Natural v2 acceptance and regressions."""
from dataclasses import asdict, replace
from importlib.util import find_spec
import json
from pathlib import Path
import unittest
from unittest.mock import Mock, patch

import numpy as np
from PIL import features

from ashenmere_ascii import studio_engine
from ashenmere_ascii.studio_engine import Renderer, Settings, font_for, linear_raster, migrate_settings, tone_plan
from ashenmere_ascii.studio_gpu import Compositor, ExportCompositor
from ashenmere_ascii.studio_natural import DECODE, LinearRaster
from tests.test_sharp_baseline import (
    FIXTURES,
    PUBLIC_MANIFEST,
    HistoricalRenderer,
    digest,
    fixture_rgb,
    has_recorded_font_and_freetype,
    portable_glyph_atlas,
    public_fixture_rgb,
)


MANIFEST = FIXTURES.parent / 'natural-v2' / 'manifest.json'


class NaturalV2(unittest.TestCase):
    def test_versioned_baseline(self):
        new = json.loads(MANIFEST.read_text(encoding='utf-8'))
        environment = new['environment']
        if (digest(Path(font_for(Settings(),24).path).read_bytes()) != environment['font']['sha256']
                or features.version_module('freetype2') != environment['freetype']):
            self.skipTest('Natural v2 hashes need the recorded Consolas and FreeType')
        self.assertEqual(new['version'],2)
        for case in new['cases']:
            with self.subTest(input=case['input']):
                rgb = fixture_rgb(self, case)
                renderer = Renderer(Settings(**case['settings']))
                ids,inks,active = renderer.cells(rgb)
                rendered = renderer.render(rgb)
                self.assertEqual(list(ids.shape),case['grid_shape'])
                self.assertEqual(rendered.mode,case['image_mode'])
                self.assertEqual(rendered.size,(renderer.s.width,renderer.s.height))
                self.assertEqual(dict(
                    ids_i32le=digest(ids.astype('<i4').tobytes()),colors_u8=digest(inks.tobytes()),
                    active_u8=digest(active.astype('u1').tobytes()),txt_utf8=digest(renderer.text(rgb).encode('utf-8')),
                    atlas_u8=digest(renderer.masks.tobytes()),pixels_u8=digest(rendered.tobytes())),case['sha256'])

    def test_public_synthetic_baseline(self):
        if not has_recorded_font_and_freetype(PUBLIC_MANIFEST['environment']):
            self.skipTest('Natural v2 public pixel hashes need the recorded Consolas and FreeType')
        self.assertEqual(PUBLIC_MANIFEST['version'], 1)
        for case in PUBLIC_MANIFEST['cases']:
            with self.subTest(input=case['input']):
                rgb = public_fixture_rgb(self, case)
                renderer = Renderer(Settings(**case['settings']))
                ids, inks, active = renderer.cells(rgb)
                rendered = renderer.render(rgb)
                self.assertEqual(list(ids.shape), case['grid_shape'])
                self.assertEqual(rendered.mode, case['image_mode'])
                self.assertEqual(rendered.size, (renderer.s.width, renderer.s.height))
                self.assertEqual(dict(
                    ids_i32le=digest(ids.astype('<i4').tobytes()),
                    colors_u8=digest(inks.tobytes()),
                    active_u8=digest(active.astype('u1').tobytes()),
                    txt_utf8=digest(renderer.text(rgb).encode('utf-8')),
                    atlas_u8=digest(renderer.masks.tobytes()),
                    pixels_u8=digest(rendered.tobytes()),
                ), case['natural_v2'])

    def test_public_synthetic_pipeline_portable(self):
        tone_plan.cache_clear()
        linear_raster.cache_clear()
        try:
            with patch.object(studio_engine, 'glyph_atlas', portable_glyph_atlas):
                for case in PUBLIC_MANIFEST['cases']:
                    with self.subTest(input=case['input']):
                        rgb = public_fixture_rgb(self, case)
                        renderer = Renderer(Settings(**case['settings']))
                        ids, inks, active = renderer.cells(rgb)
                        rendered = renderer.render(rgb)
                        self.assertEqual(list(ids.shape), case['grid_shape'])
                        self.assertEqual(rendered.mode, case['image_mode'])
                        self.assertEqual(rendered.size, (renderer.s.width, renderer.s.height))
                        self.assertEqual(dict(
                            ids_i32le=digest(ids.astype('<i4').tobytes()),
                            colors_u8=digest(inks.tobytes()),
                            active_u8=digest(active.astype('u1').tobytes()),
                            txt_utf8=digest(renderer.text(rgb).encode('utf-8')),
                            pixels_u8=digest(rendered.tobytes()),
                        ), case['portable_natural_v2'])
        finally:
            tone_plan.cache_clear()
            linear_raster.cache_clear()

    def test_highlight_response(self):
        r=Renderer(Settings(width=2500,height=2500,columns=250,font_ratio=.8))
        plan=tone_plan(*r.atlas_key,r.s.gamma,r.s.luminance)
        self.assertGreater(plan.coefficient[221]*DECODE[221],plan.coefficient[220]*DECODE[220])
        active=plan.neutral_ink>0
        values=plan.coefficient*DECODE
        self.assertGreaterEqual(float(np.diff(values)[active[1:]&active[:-1]].min()),-2e-7)
        for code in (220,221):
            src=np.full((72,72,3),code,np.uint8)
            ids,ink,_=r.cells(src)
            self.assertTrue(np.all(ids==plan.neutral_ids[code]))
            self.assertTrue(np.all(ink==plan.neutral_ink[code]))

    def test_project_lift_affects_ink_not_symbols(self):
        rgb=np.full((50,80,3),(112,83,55),np.uint8)
        base=Settings(width=320,height=200,columns=40)
        default,_=migrate_settings(dict(width=320,height=200,columns=40))
        self.assertEqual(default,base)
        prior,_=migrate_settings(dict(asdict(base),method='legacy',color_lift=.27))
        self.assertEqual(prior.color_lift,.27)
        restored,_=migrate_settings(json.loads(json.dumps(asdict(prior))))
        self.assertEqual(restored,prior)
        zero=Renderer(replace(base,color_lift=0)).cells(rgb)
        raised=Renderer(restored).cells(rgb)
        np.testing.assert_array_equal(zero[0],raised[0])
        np.testing.assert_array_equal(zero[2],raised[2])
        self.assertTrue((raised[1]>zero[1]).all())

    def test_transparency_and_full_size_preview(self):
        rgb=np.random.default_rng(200).integers(0,256,(97,151,3),dtype=np.uint8)
        for alpha in (False,True):
            s=Settings(width=343,height=215,columns=67,transparent=alpha,background='#273957',
                       crop='.1,.2,.8,.9',fit='Cover',color_lift=.22)
            r=Renderer(s)
            result=r.render(rgb)
            self.assertEqual(result,r.preview(rgb,result.size,lambda: False))
            if alpha:
                self.assertEqual(result,HistoricalRenderer(s).render(rgb))

    def test_tile_cache_and_fallback(self):
        r=Renderer(Settings(width=320,height=203,columns=35,background='#27439f'))
        linear_raster.cache_clear()
        args=(*r.atlas_key,None,tuple(r.bg))
        first=linear_raster(*args)
        self.assertIs(first,linear_raster(*args))
        rgb=np.full((45,77,3),(168,89,43),np.uint8)
        ids,ink,active=r.cells(rgb)
        with patch('ashenmere_ascii.studio_natural.TILE_CACHE_BYTES',0):
            direct=LinearRaster(r.masks,r.bg)
        self.assertFalse(direct.tiles)
        self.assertTrue(first.tiles)
        self.assertEqual(first.compose(r.masks,ids,ink,active,(320,203)),
                         direct.compose(r.masks,ids,ink,active,(320,203)))
        for color in ((238,47,95),(251,13,60),(140,86,55)):
            linear_raster(*r.atlas_key,None,color)
        self.assertEqual(linear_raster.cache_info().currsize,2)

    @unittest.skipUnless(find_spec('wgpu'),'WebGPU environment unavailable')
    def test_linear_webgpu_parity(self):
        try:
            gpu=Compositor()
        except RuntimeError as exc:
            if str(exc)=='No hardware WebGPU adapter' or str(exc).startswith('Request adapter failed ('):
                self.skipTest(str(exc))
            raise
        self.addCleanup(gpu.close)
        gpu.linear=True
        rgb=np.random.default_rng(83).integers(0,256,(90,150,3),dtype=np.uint8)
        for bg, alpha in (('#000000',False),('#273957',False),('#273957',True),('#e1f7ab',False)):
            r=Renderer(Settings(width=227,height=110,columns=37,background=bg,transparent=alpha))
            self.assertEqual(r.render(rgb),Renderer(r.s,gpu).render(rgb))

    @unittest.skipUnless(find_spec('wgpu'),'WebGPU environment unavailable')
    def test_qualification_pays_for_startup(self):
        status=Mock()
        gpu=Mock(return_value='same')
        cpu=Mock(return_value='same')
        points=[0,900_000_000,901_000_000,937_000_000,938_000_000,948_000_000]
        with (patch('ashenmere_ascii.studio_gpu.Compositor',return_value=gpu),
              patch('ashenmere_ascii.studio_gpu.perf_counter_ns',side_effect=points)):
            backend=ExportCompositor(lambda:False,status,cpu=cpu,frames=48)
            self.assertEqual(backend(),backend())
        self.assertTrue(backend.disabled)
        self.assertTrue(gpu.linear)
        status.assert_not_called()
