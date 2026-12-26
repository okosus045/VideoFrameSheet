#!/usr/bin/env python3
"""VideoFrameSheet: local still-frame contact sheets from explicitly selected video."""
from __future__ import annotations

import argparse
import io
import json
import math
import os
import re
import shutil
import stat
import subprocess
import sys
import threading
import time
from dataclasses import dataclass
from pathlib import Path

from PIL import Image,ImageDraw,ImageFont,ImageOps

VERSION='0.1.0'
MAX_FILE_BYTES=2*1024**3
MAX_DURATION=8*3600
MAX_PIXELS=24_000_000
MAX_SIDE=8192
MAX_FRAMES=12
MAX_STDOUT=8*1024*1024
# Force known self-contained container demuxers; no playlist/concat/HLS/image
# sequences or URL inputs. FFmpeg file protocol remains local to the OS.
FORMAT={'.mp4':'mov','.mov':'mov','.m4v':'mov','.mkv':'matroska','.webm':'matroska','.avi':'avi','.mpg':'mpeg','.mpeg':'mpeg','.ts':'mpegts','.m2ts':'mpegts'}

class Cancelled(Exception):pass
class EngineError(RuntimeError):pass


def _cancel(check):
    if check is not None and check():raise Cancelled()


def _linked(st):return stat.S_ISLNK(st.st_mode) or bool(getattr(st,'st_file_attributes',0)&0x400)


def identity(st):return st.st_dev,st.st_ino,st.st_size,st.st_mtime_ns


def local_file(path:Path):
    p=path.expanduser().absolute()
    if str(p).startswith(('\\\\','//')):raise ValueError('Network share paths are not supported')
    if p.suffix.lower() not in FORMAT:raise ValueError('Use a supported self-contained local video container (MP4/MOV/MKV/WebM/AVI/MPEG/TS)')
    st=p.lstat()
    if _linked(st) or not stat.S_ISREG(st.st_mode):raise ValueError('Select a regular local video file, not a link or device')
    if st.st_size>MAX_FILE_BYTES:raise ValueError('Video exceeds 2 GiB safety limit')
    resolved=p.resolve(strict=True)
    if str(resolved).startswith(('\\\\','//')):raise ValueError('Network share paths are not supported')
    if os.name=='nt':
        import ctypes
        drive=resolved.anchor
        if drive and ctypes.windll.kernel32.GetDriveTypeW(str(drive))==4:
            raise ValueError('Windows network drives are not supported')
    confirmed=resolved.lstat()
    if _linked(confirmed) or not stat.S_ISREG(confirmed.st_mode) or identity(confirmed)!=identity(st):
        raise ValueError('Video path changed since selection')
    return resolved,FORMAT[p.suffix.lower()],identity(confirmed)


def parse_time(value):
    """Seconds or MM:SS[.fraction] or HH:MM:SS[.fraction], nonnegative."""
    if isinstance(value,bool):raise ValueError('Invalid timestamp')
    if isinstance(value,(int,float)):
        val=float(value)
    else:
        parts=str(value).strip().split(':')
        if len(parts)>3 or not re.fullmatch(r'\d+(?:\.\d+)?',parts[-1]):raise ValueError('Use seconds or MM:SS / HH:MM:SS')
        sec=float(parts[-1])
        if len(parts)>1:
            if sec>=60 or not all(re.fullmatch(r'\d+',x) for x in parts[:-1]):raise ValueError('Invalid clock timestamp')
            if len(parts)==3 and int(parts[1])>=60:raise ValueError('Minutes must be below 60 in HH:MM:SS')
        val=sec+sum(int(x)*60**(i+1) for i,x in enumerate(reversed(parts[:-1])))
    if not math.isfinite(val) or val<0 or val>MAX_DURATION:raise ValueError('Timestamp outside supported 0–8 hour range')
    return val


def display_time(value):
    ms=round(value*1000);hours,ms=divmod(ms,3_600_000);minutes,ms=divmod(ms,60_000);seconds,ms=divmod(ms,1000)
    return f'{hours:02}:{minutes:02}:{seconds:02}.{ms:03}'


def even_times(duration,count=8,start=0,end=None):
    if type(count) is not int or not 1<=count<=MAX_FRAMES:raise ValueError('Choose 1–12 frames')
    duration=parse_time(duration);start=parse_time(start);end=duration if end is None else parse_time(end)
    if not 0<=start<end<=duration:raise ValueError('Choose a nonempty interval within the probed video duration')
    return [start+(i+.5)*(end-start)/count for i in range(count)]


def explicit_times(duration,values):
    duration=parse_time(duration)
    if isinstance(values,str):values=values.split(',')
    values=list(values)
    if not 1<=len(values)<=MAX_FRAMES:raise ValueError('Choose 1–12 timestamps')
    times=[parse_time(x) for x in values]
    if any(t>=duration for t in times):raise ValueError('Timestamps must be below the probed video duration')
    return times


def engines():
    ffmpeg=shutil.which('ffmpeg');ffprobe=shutil.which('ffprobe')
    if not ffmpeg or not ffprobe:raise EngineError('Install trusted FFmpeg and FFprobe on PATH to inspect local videos; they are not bundled.')
    return ffmpeg,ffprobe


def _run_pipe(args,timeout,cancel=None,max_output=MAX_STDOUT):
    if not 1<=timeout<=90:raise ValueError('Command timeout must be 1–90 seconds')
    if not isinstance(max_output,int) or max_output<1:raise ValueError('Invalid output bound')
    _cancel(cancel)
    try:
        # Diagnostics are discarded, not accumulated. Read stdout with a strict
        # retained-byte cap while the child runs, rather than communicate() and
        # checking only after a potentially unbounded allocation.
        proc=subprocess.Popen(args,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
                              creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    except OSError as err:raise EngineError('Could not launch the local video tool') from err
    output=bytearray();overflow=threading.Event();read_error=threading.Event()
    def reader():
        try:
            with proc.stdout as pipe:
                while True:
                    remaining=max_output-len(output)
                    chunk=pipe.read(min(8192,remaining+1))
                    if not chunk:break
                    if len(chunk)>remaining:
                        overflow.set();break
                    output.extend(chunk)
        except (OSError,ValueError):
            read_error.set()
    read_thread=threading.Thread(target=reader,daemon=True);read_thread.start()
    deadline=time.monotonic()+timeout
    try:
        while proc.poll() is None or read_thread.is_alive():
            _cancel(cancel)
            if overflow.is_set():raise EngineError('Local video command exceeded bounded output limit')
            if read_error.is_set():raise EngineError('Could not read local video command output')
            if time.monotonic()>=deadline:raise EngineError('Local video command timed out')
            read_thread.join(timeout=.03)
            if not read_thread.is_alive() and proc.poll() is None:time.sleep(.03)
        _cancel(cancel)
        if overflow.is_set():raise EngineError('Local video command exceeded bounded output limit')
        if read_error.is_set():raise EngineError('Could not read local video command output')
        if proc.returncode:raise EngineError(f'Local video command failed (exit {proc.returncode})')
        return bytes(output)
    finally:
        if proc.poll() is None:proc.kill()
        try:proc.wait(timeout=2)
        except subprocess.TimeoutExpired:pass
        # Do not signal other processes. Reader is daemonized and owns/closes the pipe.
        read_thread.join(timeout=2)


def _input_options(demuxer):
    # Block FFmpeg protocol fetching and external MOV data refs. Force the
    # expected local container so an arbitrary playlist cannot be autodetected.
    opts=['-protocol_whitelist','file,pipe','-f',demuxer,'-probesize','8388608','-analyzeduration','5000000']
    if demuxer=='mov':opts+=['-enable_drefs','0','-use_absolute_path','0']
    return opts


@dataclass(frozen=True)
class VideoInfo:
    path:Path
    demuxer:str
    file_identity:tuple
    duration:float
    width:int
    height:int
    stream:int

    def verify(self):
        st=self.path.lstat()
        if _linked(st) or not stat.S_ISREG(st.st_mode) or identity(st)!=self.file_identity:
            raise EngineError('Video changed during processing; reselect/probe it')


def _positive_duration(val):
    try:x=float(val)
    except (ValueError,TypeError):return None
    return x if math.isfinite(x) and x>0 else None


def probe(path:Path,timeout=20,cancel=None)->VideoInfo:
    _,ffprobe=engines();resolved,demuxer,expected=local_file(Path(path));_cancel(cancel)
    command=[ffprobe,'-v','error','-max_alloc','134217728',*_input_options(demuxer),'-select_streams','V:0',
             '-show_entries','stream=index,width,height,duration:format=duration','-of','json','-i',str(resolved)]
    raw=_run_pipe(command,timeout,cancel,max_output=256*1024)
    try:
        data=json.loads(raw);streams=data['streams'];s=streams[0]
        width,height,stream=int(s['width']),int(s['height']),int(s['index'])
        durations=[x for x in (_positive_duration(s.get('duration')),_positive_duration(data.get('format',{}).get('duration'))) if x is not None]
        duration=min(durations)
    except (ValueError,TypeError,KeyError,IndexError):raise EngineError('No usable video stream or finite duration was reported') from None
    if stream<0 or width<=0 or height<=0 or width*height>MAX_PIXELS or max(width,height)>MAX_SIDE:
        raise ValueError('Video dimensions exceed supported 24 MP / 8192 side safety limit')
    if duration>MAX_DURATION:raise ValueError('Video duration exceeds 8 hour safety limit')
    info=VideoInfo(resolved,demuxer,expected,duration,width,height,stream);info.verify();return info


def extract_frame(info:VideoInfo,timestamp:float,timeout=25,cancel=None)->Image.Image:
    ffmpeg,_=engines();t=parse_time(timestamp)
    if t>=info.duration:raise ValueError('Timestamp must be below video duration')
    info.verify();_cancel(cancel)
    ratio=min(1,960/info.width,540/info.height);tw=max(1,round(info.width*ratio));th=max(1,round(info.height*ratio))
    command=[ffmpeg,'-hide_banner','-v','error','-nostdin','-max_alloc','134217728',
             '-filter_threads','1','-filter_complex_threads','1','-threads','1','-max_pixels',str(MAX_PIXELS),
             *_input_options(info.demuxer),'-ss',f'{t:.6f}','-i',str(info.path),
             '-map',f'0:{info.stream}','-frames:v','1','-an','-sn','-dn','-vf',f'scale={tw}:{th}:force_original_aspect_ratio=decrease,setsar=1',
             '-threads','1','-f','image2pipe','-c:v','png','pipe:1']
    try:output=_run_pipe(command,timeout,cancel)
    except EngineError as err:raise EngineError(f'Frame at requested {display_time(t)} could not be decoded: {err}') from None
    info.verify();_cancel(cancel)
    try:
        with Image.open(io.BytesIO(output)) as src:
            if src.format!='PNG' or src.width<=0 or src.height<=0 or src.width>960 or src.height>540:raise ValueError('Unexpected frame dimensions')
            result=Image.new('RGB',src.size);result.paste(src.convert('RGB'));return result
    except (OSError,ValueError,Image.DecompressionBombError):raise EngineError(f'No usable frame at requested {display_time(t)}; choose another timestamp') from None


def _font(size):
    try:return ImageFont.truetype('DejaVuSans.ttf',size)
    except OSError:return ImageFont.load_default(size=size)


def contact_sheet(frames,times,cols=3):
    if not 1<=len(frames)<=MAX_FRAMES or len(times)!=len(frames):raise ValueError('A sheet needs 1–12 frames with timestamps')
    if type(cols) is not int or not 1<=cols<=4:raise ValueError('Choose 1–4 columns')
    cols=min(cols,len(frames));rows=math.ceil(len(frames)/cols);cw=360;ph=210;label_h=32;gap=10;margin=16;ch=ph+label_h
    out=Image.new('RGB',(2*margin+cols*cw+(cols-1)*gap,2*margin+rows*ch+(rows-1)*gap),'white');draw=ImageDraw.Draw(out);font=_font(17)
    for i,(frame,t) in enumerate(zip(frames,times)):
        _=parse_time(t)
        x=margin+(i%cols)*(cw+gap);y=margin+(i//cols)*(ch+gap)
        draw.rectangle((x,y,x+cw-1,y+ph-1),fill='#eef2f4')
        fitted=ImageOps.contain(frame.convert('RGB'),(cw,ph),Image.Resampling.LANCZOS)
        out.paste(fitted,(x+(cw-fitted.width)//2,y+(ph-fitted.height)//2))
        caption=f'Requested {display_time(t)}'
        draw.text((x+5,y+ph+6),caption,fill='#273844',font=font)
    return out


def build_sheet(info:VideoInfo,times,cols=3,timeout=25,cancel=None,progress=None):
    chosen=explicit_times(info.duration,times);frames=[]
    if type(cols) is not int or not 1<=cols<=4:raise ValueError('Choose 1–4 columns')
    for i,t in enumerate(chosen):
        _cancel(cancel);frames.append(extract_frame(info,t,timeout,cancel))
        if progress:progress(i+1,len(chosen))
    _cancel(cancel);return contact_sheet(frames,chosen,cols)


def export_png(sheet:Image.Image,path:Path):
    if path.suffix.lower()!='.png':raise ValueError('Choose a new .png output file')
    if sheet.width*sheet.height>6_000_000:raise ValueError('Contact sheet exceeds output bound')
    clean=Image.new('RGB',sheet.size,'white');clean.paste(sheet.convert('RGB'));buffer=io.BytesIO();clean.save(buffer,'PNG',pnginfo=None)
    with path.open('xb') as f:
        data=buffer.getbuffer()
        if f.write(data)!=len(data):raise OSError('Incomplete output; check available disk space')


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('video',type=Path,nargs='?',help='explicit local video filename')
    p.add_argument('--gui',action='store_true');p.add_argument('--count',type=int,help='even samples 1–12 (default 8)')
    p.add_argument('--start',help='range start seconds or clock (default 0)');p.add_argument('--end',help='range end seconds or clock (default duration)')
    p.add_argument('--timestamps',help='ordered comma-separated explicit times, 1–12; overrides even sampling')
    p.add_argument('--cols',type=int,default=3);p.add_argument('--timeout',type=int,default=25,help='per-command timeout 1–90 seconds')
    p.add_argument('--output',type=Path,help='new PNG only');p.add_argument('--version',action='version',version=VERSION)
    args=p.parse_args(argv)
    if args.gui or args.video is None:
        try:
            from videoframesheet_gui import launch
            return launch(args.video)
        except (RuntimeError,ImportError) as err:p.error(f'GUI unavailable: {err}')
    if args.output is None:p.error('Specify --output or use --gui')
    try:
        if args.timestamps is not None and any(x is not None for x in (args.count,args.start,args.end)):
            raise ValueError('Use explicit --timestamps or range/count, not both')
        if not 1<=args.cols<=4 or not 1<=args.timeout<=90:raise ValueError('Columns 1–4, timeout 1–90 seconds')
        if args.output.exists():raise FileExistsError('Output already exists')
        info=probe(args.video,args.timeout)
        times=explicit_times(info.duration,args.timestamps) if args.timestamps is not None else even_times(info.duration,args.count if args.count is not None else 8,args.start or 0,args.end)
        sheet=build_sheet(info,times,args.cols,args.timeout);export_png(sheet,args.output)
    except (OSError,ValueError,EngineError) as err:p.error(str(err))
    except KeyboardInterrupt:
        print('Cancelled; original untouched.',file=sys.stderr);return 130
    print(f'Created {len(times)} requested still frames ({sheet.width}×{sheet.height}). No audio extracted. Original unchanged.')
    print('Requested times: '+', '.join(display_time(t) for t in times))
    return 0

if __name__=='__main__':sys.exit(main())
