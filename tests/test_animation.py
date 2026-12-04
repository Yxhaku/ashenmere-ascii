"""Animation timings and compositing checked against decoded export frames."""
from dataclasses import replace
from fractions import Fraction as F
from itertools import accumulate
import json
from pathlib import Path
from struct import pack, unpack
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from weakref import ref
from zlib import compress, crc32

import numpy as np
from PIL import Image, ImageDraw

from ashenmere_ascii.session import read_project, write_project
from ashenmere_ascii.studio_engine import Renderer, Settings, Source, export, gif_palette
from .session_support import open_session, poll_until
from .test_studio import fixture
from .test_vfr import decoded, resample

DELAYS = [30,110,50,70]


def source_file(folder, fmt, delays=DELAYS):
    images = [Image.new('RGB', (160,80), color) for color in ('red','lime','blue','white')]
    for i, im in enumerate(images):
        ImageDraw.Draw(im).rectangle((20*i,10,20*i+40,70), fill='black')
    path = folder / ('input.gif' if fmt=='gif' else 'input.png')
    images[0].save(path,save_all=True,append_images=images[1:],duration=delays,loop=3)
    return path, images


def write_apng(path, frames, poster=None, size=(4,2)):
    def png_chunk(fp, name, data):
        fp.write(pack('>I',len(data))+name+data+pack('>I',crc32(name+data)))

    def pixels(w,h,color):
        return compress((b'\0'+bytes(color)*w)*h)

    with path.open('wb') as fp:
        fp.write(b'\x89PNG\r\n\x1a\n')
        png_chunk(fp,b'IHDR',pack('>IIBBBBB',*size,8,6,0,0,0))
        png_chunk(fp,b'acTL',pack('>II',len(frames),2))
        seq=0
        if poster is not None:
            png_chunk(fp,b'IDAT',pixels(*size,poster))
        for w,h,x,y,num,den,dispose,blend,color in frames:
            png_chunk(fp,b'fcTL',pack('>5I2H2B',seq,w,h,x,y,num,den,dispose,blend))
            seq+=1
            if seq==1 and poster is None:
                png_chunk(fp,b'IDAT',pixels(w,h,color))
            else:
                png_chunk(fp,b'fdAT',pack('>I',seq)+pixels(w,h,color))
                seq+=1
        png_chunk(fp,b'IEND',b'')


def apng_intervals(path):
    with path.open('rb') as fp:
        fp.read(8)
        while True:
            size, tag = unpack('>I4s',fp.read(8))
            if tag==b'IEND':
                return
            if tag==b'fcTL':
                n,d=unpack('>5I2H2B',fp.read(size))[5:7]
                yield F(n,d or 100)
                fp.seek(4,1)
            else:
                fp.seek(size+4,1)


class AnimationTests(unittest.TestCase):
    def setUp(self):
        temp=TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder=Path(temp.name)
        self.settings=Settings(width=240,height=120,columns=40,fps=None,seconds=F(26,100),transparent=True)

    def assert_export(self, path, fmt, images, settings, order, milliseconds):
        out=export(self.folder/f'output.{fmt}','Media',path,settings,fmt)
        with Image.open(out) as im:
            self.assertEqual(im.n_frames,len(order))
            self.assertEqual(im.info['loop'],0)
            renderer=Renderer(settings)
            delays=[]
            for j,i in enumerate(order):
                im.seek(j)
                expected=renderer.render(np.asarray(images[i]))
                actual=np.asarray(im.convert('RGBA'))
                if fmt=='gif':
                    expected=np.asarray(gif_palette(expected).convert('RGBA'))
                    alpha=expected[:,:,3]
                    np.testing.assert_array_equal(actual[:,:,3],alpha)
                    np.testing.assert_array_equal(actual[alpha>0],expected[alpha>0])
                    delays.append(im.info['duration'])
                else:
                    np.testing.assert_array_equal(actual,np.asarray(expected))
                    self.assertTrue(np.any((actual[:,:,3]>0)&(actual[:,:,3]<255)))
            if fmt=='apng':
                delays=[d*1000 for d in apng_intervals(out)]
            self.assertEqual(delays,milliseconds)

    def test_full_cut_manual_and_pingpong(self):
        for source_fmt in ('gif','apng'):
            path,images=source_file(self.folder,source_fmt)
            for output_fmt in ('gif','apng'):
                with self.subTest(source=source_fmt,output=output_fmt):
                    self.assert_export(path,output_fmt,images,self.settings,[0,1,2,3],DELAYS)
                    cut=replace(self.settings,start=F(20,1000),seconds=F(205,1000))
                    self.assert_export(path,output_fmt,images,cut,[0,1,2,3],
                                       [10,110,50,40 if output_fmt=='gif' else 35])
                    manual=replace(self.settings,fps=10)
                    self.assert_export(path,output_fmt,images,manual,[0,1,3],[100,100,60])
                    pingpong=replace(self.settings,loop='Ping-pong')
                    self.assert_export(path,output_fmt,images,pingpong,[0,1,2,3,2,1],[30,110,50,70,50,110])

    def test_constant_source_cut_differs_from_manual_grid(self):
        p,images=source_file(self.folder,'gif',[100]*4)
        native=replace(self.settings,start=F(3,100),seconds=F(25,100))
        self.assert_export(p,'apng',images,native,[0,1,2],[70,100,80])
        manual=replace(native,fps=10)
        self.assert_export(p,'apng',images,manual,[0,1,2],[100,100,50])

    def test_gif_rounds_boundaries_and_splits_long_delays(self):
        p,images=source_file(self.folder,'apng',[14,13,14,14])
        settings=replace(self.settings,seconds=F(55,1000))
        self.assert_export(p,'gif',images,settings,[0,1,2,3],[10,20,10,20])
        p,images=source_file(self.folder,'apng',[700000,110,50,70])
        settings=replace(settings,seconds=F(700))
        self.assert_export(p,'gif',images,settings,[0,0],[655350,44650])

    def test_apng_default_image_alpha_blend_and_disposal(self):
        path=self.folder/'poster.png'
        write_apng(path,[
            (2,2,0,0,1,60,0,1,(200,0,0,128)),
            (2,2,0,0,1,30,2,1,(0,0,200,128)),
            (1,2,1,0,2,30,1,0,(0,80,0,255)),
            (1,2,2,0,1,100,0,0,(200,200,0,255)),
        ],poster=(255,0,255,255))
        with Image.open(path) as im:
            self.assertTrue(im.info['default_image'])
        src=Source(path=path)
        self.addCleanup(src.close)
        self.assertEqual(src.count,4)
        self.assertEqual(src.duration,F(19,150))
        expected=[
            [[100,0,0],[100,0,0],[0,0,0],[0,0,0]],
            [[50,0,101],[50,0,101],[0,0,0],[0,0,0]],
            [[100,0,0],[0,80,0],[0,0,0],[0,0,0]],
            [[100,0,0],[0,0,0],[200,200,0],[0,0,0]],
        ]
        for i in (0,3,1,2,3,0):
            np.testing.assert_array_equal(src.frame(src.clock.time_at(i))[0],expected[i])
        out=export(self.folder/'native.png','Media',path,self.settings,'apng')
        self.assertEqual(list(apng_intervals(out)),[F(1,60),F(1,30),F(1,15),F(1,100)])

    def test_gif_import_disposal_and_transparency(self):
        path=self.folder/'dispose.gif'
        images=[]
        for i in range(4):
            im=Image.new('P',(4,2),0)
            im.putpalette([0,0,0, 255,0,0, 0,255,0, 0,0,255, 255,255,255])
            im.putpixel((i,0),i+1)
            images.append(im)
        images[0].save(path,save_all=True,append_images=images[1:], optimize=False,
                       transparency=0,duration=DELAYS,disposal=[1,3,2,1],loop=0)
        src=Source(path=path)
        self.addCleanup(src.close)
        red,green,blue,white,empty=[255,0,0],[0,255,0],[0,0,255],[255,255,255],[0,0,0]
        expected=[[red,empty,empty,empty],[red,green,empty,empty],
                  [red,empty,blue,empty],[red,empty,empty,white]]
        for i in (0,1,2,3,1):
            np.testing.assert_array_equal(src.frame(src.clock.time_at(i))[0],expected[i])

    def test_mp4_intervals_and_frame_identity(self):
        settings=replace(self.settings,transparent=False)
        for fmt in ('gif','apng'):
            p,images=source_file(self.folder,fmt)
            for chosen,order,ms in [(settings,[0,1,2,3],DELAYS),
                                    (replace(settings,fps=10),[0,1,3],[100,100,60]),
                                    (replace(settings,fps=20,seconds=F(1,5)),[0,1,1,2],[50]*4),
                                    (replace(settings,loop='Ping-pong'),[0,1,2,3,2,1],[30,110,50,70,50,110])]:
                with self.subTest(fmt=fmt,fps=chosen.fps,loop=chosen.loop):
                    out=export(self.folder/'animation.mp4','Media',p,chosen,'mp4')
                    frames,end=decoded(out)
                    self.assertEqual([t for t,d,_ in frames],[F(ms,1000) for ms in accumulate([0]+ms[:-1])])
                    self.assertEqual([d for t,d,_ in frames],[F(ms,1000) for ms in ms])
                    self.assertEqual(end,F(sum(ms),1000))
                    renderer=Renderer(chosen)
                    references=np.array([resample(renderer.render(np.asarray(im))) for im in images])
                    self.assertEqual([int(np.argmin(np.abs(references-resample(rgb)).mean(axis=(1,2,3))))
                                      for _,_,rgb in frames],order)

    def test_streaming_long_exports_and_bounded_import(self):
        for fmt in ('gif','apng'):
            base=fixture(self.folder,size=(160,80),count=28,delay=10)
            if fmt=='apng':
                with Image.open(base) as im:
                    path=self.folder/'large.png'
                    frames=[]
                    for i in range(im.n_frames):
                        im.seek(i)
                        frames.append(im.convert('RGB'))
                    frames[0].save(path,save_all=True,append_images=frames[1:],duration=10)
            else:
                path=base
            settings=replace(self.settings,width=1920,height=1080,seconds=1,loop='Ping-pong')
            src=Source(path=path)
            live_rgb=[]
            for i in range(src.count):
                live_rgb.append(ref(src.frame(src.clock.time_at(i))))
            self.assertEqual(sum(weak() is not None for weak in live_rgb),1)
            src.close()
            renders=[]
            def render(_, rgb):
                im=Image.new('RGBA',(settings.width,settings.height),(len(renders),30,0,180))
                renders.append(1)
                # PIL images are unhashable; use weak references with identity.
                live_rgb.append(ref(im))
                self.assertEqual(sum(weak() is not None for weak in live_rgb[-len(renders):]),1)
                return im
            with patch.object(Renderer,'render',render):
                out=export(self.folder/f'long.{fmt}','Media',path,settings,fmt)
            self.assertEqual(len(renders),28)
            with Image.open(out) as im:
                self.assertEqual(im.n_frames,54)

    def test_cancel_disk_pressure_and_cleanup(self):
        path,_=source_file(self.folder,'apng')
        for fmt in ('gif','apng','mp4'):
            out=self.folder/f'test.{fmt}'
            out.write_bytes(b'original')
            files=set(self.folder.iterdir())
            progress=[]
            with self.assertRaises(InterruptedError):
                export(out,'Media',path,self.settings,fmt,lambda *args:progress.append(args),lambda:bool(progress))
            self.assertTrue(progress)
            self.assertEqual(out.read_bytes(),b'original')
            self.assertEqual(set(self.folder.iterdir()),files)
            def disk_budget(*args):
                if progress: raise ValueError('Insufficient disk space')
            progress.clear()
            modules=('studio_engine','studio_animation')
            with (patch(f'ashenmere_ascii.{modules[0]}.require_space',side_effect=disk_budget),
                  patch(f'ashenmere_ascii.{modules[1]}.require_space',side_effect=disk_budget)):
                with self.assertRaisesRegex(ValueError,'disk space'):
                    export(out,'Media',path,self.settings,fmt,lambda *args:progress.append(args))
            self.assertTrue(progress)
            self.assertEqual(out.read_bytes(),b'original')
            self.assertEqual(set(self.folder.iterdir()),files)

    def test_preview_output_and_saved_projects(self):
        session = open_session(self)
        path, images = source_file(self.folder, 'apng')
        session.request_source(str(path))
        poll_until(session, lambda: session.image is not None)
        self.assertEqual(session.format, 'APNG')
        self.assertIn('VFR (source)', session.summary)
        self.assertIn('0.26 s · 4 frames', session.summary)
        session.seek(.19)
        poll_until(session, lambda: session.preview_job is None and session.last_request[1] == 3)
        np.testing.assert_array_equal(session.crop_frame, np.asarray(images[3]))
        session.edit('fps', '10')
        self.assertIn('10 FPS (custom)', session.summary)
        self.assertIn('0.26 s · 3 frames', session.summary)
        session.full_source()
        self.assertIsNone(session.get_settings().fps)

        project = self.folder / 'saved.json'
        session.format = 'GIF'
        session.refresh()
        self.assertTrue(session.valid)
        write_project(project, session.kind, session.path, session.get_settings(), session.source, session.format)
        data = json.loads(project.read_text(encoding='utf-8'))
        self.assertTrue(data['use_source_fps'])
        self.assertEqual(data['timing_exact']['seconds'], '13/50')
        self.assertEqual(data['export_format'], 'GIF')
        for legacy, expected in ((False, None), (True, 10)):
            if legacy:
                data['version'] = 1
                data.pop('export_format')
                data.pop('use_source_fps')
                data.pop('timing_exact')
                data['settings']['fps'] = 10
                project.write_text(json.dumps(data), encoding='utf-8')
            session.edit('fps', '24')
            source, settings, legacy_timing, notes, export_format = read_project(project)
            self.assertFalse(notes)
            session.format = 'TXT'
            session.request_source(source, settings, legacy_timing, export_format)
            poll_until(session, lambda: session.import_job is None)
            self.assertEqual(session.get_settings().fps, expected)
            self.assertEqual(session.format, 'APNG' if legacy else 'GIF')
