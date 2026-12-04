"""End-to-end timing checks against the packets written to MP4."""
from dataclasses import replace
from fractions import Fraction
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import numpy as np

from ashenmere_ascii.workspace import source_timing
from ashenmere_ascii.studio_encoding import Encoder, probe_hardware, software_encoder
from ashenmere_ascii.studio_engine import Settings, Source, export, plan_timing


def ffmpeg(*args):
    return subprocess.run([software_encoder().exe, '-nostdin', '-v', 'error', *map(str,args)],
                          check=True, capture_output=True).stdout


def make_video(path, rate, count, audio=False, vfr=False):
    cmd=['-y','-f','lavfi','-i',f'testsrc2=size=160x90:rate={rate}']
    if audio:
        cmd+=['-f','lavfi','-i','anoisesrc=sample_rate=48000:seed=455','-c:a','aac',
              '-b:a','192k','-t',f'{float(count/rate):.9f}']
    if vfr:
        cmd+=['-vf',"select='lt(n,8)+not(mod(n,3))'",'-fps_mode','vfr']
    ffmpeg(*cmd,'-frames:v',count,'-c:v','libx264','-threads','2',path)


def packet_timing(path):
    data=ffmpeg('-copyts','-i',path,'-map','0:v:0','-c','copy','-copytb','1','-f','framecrc','-')
    lines=data.decode('ascii').splitlines()
    time_base=Fraction(next(line.split(':')[1].strip() for line in lines if line.startswith('#tb 0:')))
    packets=sorted((int(parts[2]),int(parts[3])) for line in lines if not line.startswith('#')
                   for parts in [line.split(',')])
    return [(pts*time_base,duration*time_base) for pts,duration in packets]


class CFRTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp=tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.folder=Path(temp.name)
        cls.source=cls.folder/'source-2997.mp4'
        cls.rate=Fraction(30000,1001)
        make_video(cls.source,cls.rate,90,audio=True)

    def settings(self,path=None,**changes):
        src=Source(path=path or self.source)
        try:
            fps,seconds=source_timing(src)
            return replace(Settings(width=320,height=180,columns=32,fps=fps,seconds=seconds),**changes)
        finally:
            src.close()

    def assert_video(self,out,rate,count):
        packets=packet_timing(out)
        self.assertEqual(packets,[(index/rate,1/rate) for index in range(count)])
        self.assertEqual(sum(duration for _,duration in packets),count/rate)

    def assert_audio(self,out,start=0,duration=Fraction(3003,1000),source=None):
        def samples(path,offset,length):
            raw=ffmpeg('-ss',f'{float(offset):.9f}','-i',path,'-t',f'{float(length):.9f}',
                       '-map','0:a:0','-ac','1','-ar','22050','-f','f32le','-')
            return np.frombuffer(raw,dtype='<f4')
        end=duration-Fraction(2,5)
        for offset in (Fraction(1,10),end):
            a=samples(source or self.source,start+offset,Fraction(1,4))
            b=samples(out,offset,Fraction(1,4))
            self.assertEqual(len(a),len(b))
            margin=40
            scores=[np.corrcoef(a[margin:-margin],b[margin+i:len(b)-margin+i])[0,1]
                    for i in range(-margin,margin+1)]
            self.assertLessEqual(abs(np.argmax(scores)-margin),1)
            self.assertGreater(max(scores),.95)

    def test_full_2997_cpu_and_audio(self):
        out=export(self.folder/'full-cpu.mp4','Media',self.source,self.settings(),'mp4')
        self.assert_video(out,self.rate,90)
        self.assert_audio(out)

    def test_full_23976_and_integer_fps(self):
        for rate,count in ((Fraction(24000,1001),41),(Fraction(25),30)):
            with self.subTest(rate=rate):
                path=self.folder/f'source-{rate.numerator}.mp4'
                make_video(path,rate,count)
                s=self.settings(path)
                self.assertEqual(s.fps,rate)
                self.assertEqual(s.seconds,count/rate)
                out=export(path.with_stem(path.stem+'-out'),'Media',path,s,'mp4')
                self.assert_video(out,rate,count)

    def test_cfr_on_coarse_container_clock(self):
        path=self.folder/'coarse.mkv'
        make_video(path,self.rate,90)
        self.assertEqual(self.settings(path).fps,self.rate)
        out=export(self.folder/'coarse-out.mp4','Media',path,self.settings(path),'mp4')
        self.assert_video(out,self.rate,90)

    def test_audio_uses_first_video_timestamp(self):
        path=self.folder/'late-video.mp4'
        ffmpeg('-y','-itsoffset','0.32','-f','lavfi','-i','testsrc2=size=160x90:rate=25:duration=1.6',
               '-f','lavfi','-i','anoisesrc=sample_rate=48000:seed=455:duration=2.1',
               '-fps_mode','passthrough','-threads','2','-c:v','libx264','-c:a','aac','-b:a','192k',path)
        origin=packet_timing(path)[0][0]
        self.assertEqual(origin,Fraction(8,25))
        out=export(self.folder/'late-video-out.mp4','Media',path,self.settings(path),'mp4')
        self.assert_video(out,Fraction(25),40)
        self.assert_audio(out,origin,Fraction(8,5),source=path)

    def test_trim_custom_fps_and_ping_pong(self):
        start=Fraction(1001,2000)
        s=self.settings(start=start,seconds=Fraction(1001,1000))
        out=export(self.folder/'trim.mp4','Media',self.source,s,'mp4')
        self.assert_video(out,self.rate,30)
        self.assert_audio(out,start,30/self.rate)
        custom=replace(s,fps=24,seconds=1,loop='Ping-pong')
        src=Source(path=self.source)
        try:
            plan=plan_timing(src,custom)
            self.assertEqual(list(plan.order()),list(range(24))+list(range(22,0,-1)))
            self.assertEqual(plan.index(float(45/plan.fps)),1)
        finally:
            src.close()
        out=export(self.folder/'ping-pong.mp4','Media',self.source,custom,'mp4')
        self.assert_video(out,Fraction(24),46)
        report=subprocess.run([software_encoder().exe,'-hide_banner','-i',str(out)],
                              capture_output=True,text=True).stderr
        self.assertNotIn('Audio:',report)
        repeat=replace(custom,fps=Fraction('23.5'),loop='Repeat')
        out=export(self.folder/'custom-repeat.mp4','Media',self.source,repeat,'mp4')
        self.assert_video(out,Fraction(47,2),24)
        self.assert_audio(out,start,Fraction(48,47))

    def test_failed_hardware_export_falls_back_at_exact_rate(self):
        s=self.settings(hardware_encode=True)
        bad=Encoder(software_encoder().exe,'invalid_encoder',(),'Broken GPU')
        status=[]
        with patch('ashenmere_ascii.studio_engine.probe_hardware',return_value=bad):
            out=export(self.folder/'fallback.mp4','Media',self.source,s,'mp4',status=status.append)
        self.assertIn('Hardware encoding failed · restarting on CPU',status)
        self.assertEqual(status[-1],'Encoded with CPU / libx264')
        self.assert_video(out,self.rate,90)
        self.assert_audio(out)

    def test_full_2997_real_nvenc(self):
        encoder=probe_hardware(320,180,self.rate)
        if encoder is None or encoder.codec!='h264_nvenc':
            self.skipTest('working NVIDIA NVENC unavailable')
        status=[]
        out=export(self.folder/'full-nvenc.mp4','Media',self.source,
                   self.settings(hardware_encode=True),'mp4',status=status.append)
        self.assertEqual(status[-1],'Encoded with NVIDIA NVENC')
        self.assert_video(out,self.rate,90)
        self.assert_audio(out)

    def test_vfr_is_not_classified_as_exact_cfr(self):
        path=self.folder/'variable.mp4'
        make_video(path,Fraction(30),20,vfr=True)
        pts=[time for time,_ in packet_timing(path)]
        self.assertGreater(len({b-a for a,b in zip(pts,pts[1:])}),1)
        src=Source(path=path)
        try:
            self.assertIsNone(src.cfr_fps)
        finally:
            src.close()
