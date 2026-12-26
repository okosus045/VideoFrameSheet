import hashlib
import io
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch,MagicMock
from PIL import Image
from videoframesheet import (parse_time,display_time,even_times,explicit_times,local_file,probe,extract_frame,
                             contact_sheet,build_sheet,export_png,engines,Cancelled,EngineError,VideoInfo,_run_pipe)

ROOT=Path(__file__).resolve().parents[1]
DEMO=ROOT/'examples'/'synthetic-silent.mp4'
HAS_ENGINES=bool(shutil.which('ffmpeg') and shutil.which('ffprobe'))

def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()

class FrameTests(unittest.TestCase):
    def setUp(self):self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name)
    def tearDown(self):self.tmp.cleanup()
    def fake(self):p=self.root/'fixture.mp4';p.write_bytes(b'synthetic fake container');return p
    def test_times_and_display(self):
        self.assertEqual(parse_time('1:02.5'),62.5);self.assertEqual(parse_time('1:02:03.250'),3723.25)
        self.assertEqual(display_time(3723.25),'01:02:03.250')
        for bad in ('-1','1:60','1:60:00','NaN','',None,True,float('inf'),'http://example.invalid'):
            with self.assertRaises((ValueError,TypeError),msg=repr(bad)):parse_time(bad)
    def test_even_midpoint_and_explicit_order(self):
        self.assertEqual(even_times(3,3),[.5,1.5,2.5]);self.assertEqual(even_times(10,1,2,6),[4]);self.assertEqual(explicit_times(3,'2.5,0.25,1.5'),[2.5,.25,1.5])
        for n in (0,13,True):
            with self.assertRaises(ValueError):even_times(3,n)
        with self.assertRaises(ValueError):explicit_times(3,'3')
        with self.assertRaises(ValueError):even_times(3,2,2,1)
    def test_local_file_constraints(self):
        p=self.fake();resolved,demuxer,_=local_file(p);self.assertEqual(resolved,p.resolve());self.assertEqual(demuxer,'mov')
        wrong=self.root/'manifest.m3u8';wrong.write_text('#EXTM3U\n')
        with self.assertRaises(ValueError):local_file(wrong)
        with patch('videoframesheet.MAX_FILE_BYTES',2):
            with self.assertRaises(ValueError):local_file(p)
    def test_symlink_refused(self):
        p=self.fake();linky=self.root/'linked.mp4'
        try:linky.symlink_to(p)
        except OSError:self.skipTest('Host symlinks unavailable')
        with self.assertRaises(ValueError):local_file(linky)
    def test_missing_engines(self):
        with patch('videoframesheet.shutil.which',return_value=None):
            with self.assertRaises(EngineError):engines()
    def test_probe_and_frame_arguments_read_only_local_no_audio(self):
        path=self.fake();raw=json.dumps({'streams':[{'index':2,'width':320,'height':200,'duration':'3.0'}],'format':{'duration':'4.0'}}).encode()
        png=io.BytesIO();Image.new('RGB',(320,200),'blue').save(png,'PNG')
        with patch('videoframesheet.engines',return_value=('ffmpeg','ffprobe')),patch('videoframesheet._run_pipe',side_effect=[raw,png.getvalue()]) as run:
            info=probe(path);frame=extract_frame(info,1.5)
        self.assertEqual(info.duration,3.0);self.assertEqual(frame.size,(320,200));a=run.call_args_list[0].args[0];b=run.call_args_list[1].args[0]
        for cmd in (a,b):
            self.assertEqual(cmd[cmd.index('-protocol_whitelist')+1],'file,pipe');self.assertEqual(cmd[cmd.index('-f')+1],'mov')
            self.assertEqual(cmd[cmd.index('-enable_drefs')+1],'0');self.assertEqual(cmd[cmd.index('-i')+1],str(path.resolve()))
        self.assertEqual(a[a.index('-select_streams')+1],'V:0')
        self.assertEqual(b[b.index('-map')+1],'0:2');self.assertEqual(b[b.index('-frames:v')+1],'1');self.assertIn('-an',b);self.assertIn('-sn',b);self.assertIn('-dn',b);self.assertEqual(b[-1],'pipe:1')
    def test_probe_invalid_and_bounds(self):
        path=self.fake()
        with patch('videoframesheet.engines',return_value=('ffmpeg','ffprobe')),patch('videoframesheet._run_pipe',return_value=b'{"streams":[]}'):
            with self.assertRaises(EngineError):probe(path)
        raw=json.dumps({'streams':[{'index':0,'width':9000,'height':9000,'duration':3}]}).encode()
        with patch('videoframesheet.engines',return_value=('ffmpeg','ffprobe')),patch('videoframesheet._run_pipe',return_value=raw):
            with self.assertRaises(ValueError):probe(path)
    def test_source_change_detected(self):
        path=self.fake();resolved,demuxer,ident=local_file(path);info=VideoInfo(resolved,demuxer,ident,3,320,200,0)
        path.write_bytes(b'changed')
        with patch('videoframesheet.engines',return_value=('ffmpeg','ffprobe')),patch('videoframesheet._run_pipe') as run:
            with self.assertRaises(EngineError):extract_frame(info,1)
            run.assert_not_called()
    def test_sheet_layout_and_metadata(self):
        frames=[Image.new('RGB',(320,200),c) for c in ('red','blue','green')]
        sheet=contact_sheet(frames,[.5,1.5,2.5],cols=2);self.assertEqual(sheet.size,(762,526));self.assertEqual(sheet.mode,'RGB')
        out=self.root/'new.png';export_png(sheet,out)
        with Image.open(out) as im:self.assertEqual(im.info,{});self.assertEqual(im.getpixel((196,120)),(255,0,0))
        before=sha(out)
        with self.assertRaises(FileExistsError):export_png(sheet,out)
        self.assertEqual(sha(out),before)
    def test_cancel_kills_local_process(self):
        flag=threading.Event();captured=[];real_popen=subprocess.Popen
        def spawn(*args,**kwargs):
            proc=real_popen(*args,**kwargs);captured.append(proc);return proc
        timer=threading.Timer(.15,flag.set);timer.start()
        try:
            with patch('videoframesheet.subprocess.Popen',side_effect=spawn):
                with self.assertRaises(Cancelled):
                    _run_pipe([sys.executable,'-c','import time; time.sleep(20)'],10,flag.is_set)
            self.assertEqual(len(captured),1);self.assertIsNotNone(captured[0].poll())
        finally:timer.cancel()
    def test_output_bound_stops_running_child(self):
        captured=[];real_popen=subprocess.Popen
        def spawn(*args,**kwargs):
            proc=real_popen(*args,**kwargs);captured.append(proc);return proc
        start=time.monotonic()
        # The child emits beyond the cap then sleeps. A post-communicate cap
        # would time out instead of detecting output-overflow promptly.
        with patch('videoframesheet.subprocess.Popen',side_effect=spawn):
            with self.assertRaisesRegex(EngineError,'bounded output limit'):
                _run_pipe([sys.executable,'-c','import sys,time; sys.stdout.buffer.write(b"x"*8192); sys.stdout.flush(); time.sleep(20)'],10,max_output=512)
        self.assertLess(time.monotonic()-start,5)
        self.assertEqual(len(captured),1);self.assertIsNotNone(captured[0].poll())
    def test_real_bounded_timeout(self):
        start=time.monotonic()
        with self.assertRaisesRegex(EngineError,'timed out'):_run_pipe([sys.executable,'-c','import time; time.sleep(20)'],1)
        self.assertLess(time.monotonic()-start,5)
    @unittest.skipUnless(HAS_ENGINES,'optional FFmpeg/FFprobe missing')
    def test_real_synthetic_silent_frames(self):
        before=sha(DEMO);info=probe(DEMO);self.assertAlmostEqual(info.duration,3,delta=.1);self.assertEqual((info.width,info.height),(320,200))
        streams=subprocess.run([shutil.which('ffprobe'),'-v','error','-show_entries','stream=codec_type','-of','csv=p=0',str(DEMO)],capture_output=True,check=True,text=True,timeout=10).stdout.splitlines()
        self.assertEqual(streams,['video'])
        a=extract_frame(info,.2);b=extract_frame(info,2.5);self.assertNotEqual(a.tobytes(),b.tobytes())
        sheet=build_sheet(info,[.25,1.75,2.5],cols=3);self.assertEqual(sheet.size,(1132,274));self.assertEqual(sha(DEMO),before)
    @unittest.skipUnless(HAS_ENGINES,'optional FFmpeg/FFprobe missing')
    def test_real_cli_export(self):
        out=self.root/'result.png';before=sha(DEMO)
        run=subprocess.run([sys.executable,str(ROOT/'videoframesheet.py'),str(DEMO),'--timestamps','0.3,1.5','--output',str(out)],capture_output=True,check=True,text=True,timeout=45)
        self.assertIn('2 requested still frames',run.stdout);self.assertIn('No audio extracted',run.stdout)
        with Image.open(out) as im:self.assertEqual(im.info,{});self.assertEqual(im.mode,'RGB')
        self.assertEqual(sha(DEMO),before)

if __name__=='__main__':unittest.main()
