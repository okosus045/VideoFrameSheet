#!/usr/bin/env python3
"""Generate a synthetic silent local video using installed FFmpeg; no input files."""
from pathlib import Path
import shutil,subprocess


def generate(path):
    ffmpeg=shutil.which('ffmpeg')
    if not ffmpeg:raise RuntimeError('Install trusted FFmpeg for the optional synthetic generator')
    # testsrc2 is a procedural video pattern. No audio source or music.
    subprocess.run([ffmpeg,'-hide_banner','-v','error','-nostdin','-n','-f','lavfi','-i','testsrc2=size=320x200:rate=12',
                    '-t','3','-an','-sn','-dn','-c:v','mpeg4','-q:v','5','-threads','1','-pix_fmt','yuv420p',str(path)],
                   check=True,timeout=20,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE,
                   creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))

if __name__=='__main__':generate(Path(__file__).parent/'synthetic-silent.mp4')
