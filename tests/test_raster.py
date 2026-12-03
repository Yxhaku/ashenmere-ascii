"""Pixel-level regression against the stable SourceInfo blend and linear-light blend rules."""
import unittest
from dataclasses import replace
import cv2
import numpy as np
from PIL import Image
from ashenmere_ascii.studio_engine import Renderer, Settings, COLORS, RAMPS
from tests.test_sharp_baseline import HistoricalRenderer


def reference(r, rgb, historical=False):
    ids, colors, active = r.cells(rgb)
    rows, cols = ids.shape
    h, w = rows*r.ch, cols*r.cw
    mask = r.masks[ids]*active[:,:,None,None]
    alpha = mask.transpose(0,2,1,3).reshape(h,w)
    pix = cv2.resize(colors,(w,h),interpolation=cv2.INTER_NEAREST)
    a = alpha[:,:,None].astype(np.uint16)
    if r.s.transparent:
        tile = Image.fromarray(np.dstack((pix,alpha)).astype(np.uint8),'RGBA')
    elif historical:
        pix = ((pix.astype(np.uint16)*a+r.bg.astype(np.uint16)*(255-a)+127)//255).astype(np.uint8)
        tile = Image.fromarray(pix)
    else:
        from ashenmere_ascii.studio_natural import DECODE, encode
        opacity = a.astype(np.float32)/255
        background = DECODE[r.bg]
        tile = Image.fromarray(encode(background+opacity*(DECODE[pix]-background)))
    size=(r.s.width,r.s.height)
    return tile.resize(size,Image.Resampling.LANCZOS) if tile.size!=size else tile

class RasterTests(unittest.TestCase):
    def test_exact_reference(self):
        rgb=np.random.default_rng(38).integers(0,256,(131,213,3),dtype=np.uint8)
        base=Settings(width=321,height=197,columns=64)
        cases=[replace(base,color=c,background=b,transparent=t) for c in COLORS for b in ('#000000','#ffffff','#a23c7f') for t in (False,True)]
        cases += [replace(base,ramp=r,width=512,height=256,columns=64) for r in RAMPS]
        cases += [replace(base,custom=' .:O@',crop='.1,.2,.8,.9',invert=True,fit='Cover',width=197,height=321),replace(base,width=1,height=1,columns=20)]
        for s in cases:
            with self.subTest(settings=s):
                old=HistoricalRenderer(s)
                self.assertEqual(reference(old,rgb,True),old.render(rgb))
                r=Renderer(s)
                np.testing.assert_array_equal(np.asarray(reference(r,rgb)),np.asarray(r.render(rgb)))

    def test_atlas_cache_reuses_tone_independent_masks(self):
        s=Settings(width=640,height=480)
        a=Renderer(s); b=Renderer(replace(s,brightness=.2,color='Pink'))
        self.assertIs(a.masks,b.masks)
        self.assertFalse(a.masks.flags.writeable)
        self.assertIsNot(a.masks,Renderer(replace(s,ramp='Binary')).masks)


