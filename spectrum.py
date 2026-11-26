#!/usr/bin/env python3
"""Lease-controlled CAVA output monitor: 32 real FFT bands, one JSON frame per line."""
import json
import os
from pathlib import Path
import select
import signal
import struct
import subprocess
import sys
import tempfile
import time

CONFIG = '''[general]
framerate = 30
bars = 32
autosens = 1
[input]
method = pipewire
source = auto
[output]
method = raw
raw_target = /dev/stdout
data_format = binary
bit_format = 16bit
channels = mono
'''


class Decoder:
    def __init__(self):
        self.pending = b''
    def feed(self, data):
        self.pending += data
        frames = len(self.pending)//64
        if not frames:
            return None
        end = frames*64
        values = struct.unpack('=32H', self.pending[end-64:end])
        self.pending = self.pending[end:]
        return [round(value/65535,4) for value in values]


def stop(process):
    if process is None:
        return
    if process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=1)
        except subprocess.TimeoutExpired:
            process.kill();process.wait()
    if process.stdout:
        process.stdout.close()


def run(control):
    running = True
    def quit(*args):
        nonlocal running
        running = False
    signal.signal(signal.SIGTERM,quit)
    signal.signal(signal.SIGINT,quit)
    process, retry, last_frame = None, 0, 0
    decoder = Decoder()
    def emit(payload):
        print(json.dumps(payload,separators=(',',':')),flush=True)
    with tempfile.TemporaryDirectory(prefix='zek-lyrics-cava-') as directory:
        config=Path(directory)/'config';config.write_text(CONFIG)
        try:
            while running:
                try:
                    if time.time()-control.stat().st_mtime>10:
                        break
                    enabled=json.loads(control.read_text()).get('active') is True
                except (OSError,ValueError):
                    enabled=False
                now=time.monotonic()
                if not enabled:
                    if process:
                        stop(process);process=None;emit({'bands':[0]*32})
                    time.sleep(.1);continue
                if process and process.poll() is not None:
                    stop(process);process=None;retry=now+5
                    emit({'bands':[0]*32,'error':'CAVA 音频采集不可用'})
                if process is None and now>=retry:
                    try:
                        process=subprocess.Popen(['cava','-p',str(config)],stdout=subprocess.PIPE,stderr=subprocess.DEVNULL)
                        os.set_blocking(process.stdout.fileno(),False)
                        decoder=Decoder();last_frame=now
                    except OSError:
                        retry=now+5;emit({'bands':[0]*32,'error':'未能启动 CAVA'})
                if process is None:
                    time.sleep(.1);continue
                readable,_,_=select.select([process.stdout],[],[],.1)
                if readable:
                    data=os.read(process.stdout.fileno(),8192)
                    if data:
                        values=decoder.feed(data)
                        if values is not None:
                            emit({'bands':values});last_frame=now
                if now-last_frame>2:
                    emit({'bands':[0]*32});last_frame=now
        except BrokenPipeError:
            pass
        finally:
            stop(process)
            control.unlink(missing_ok=True)

if __name__=='__main__':
    run(Path(sys.argv[1]))
