import importlib.util
from pathlib import Path
import struct
import unittest
from unittest.mock import Mock

path=Path(__file__).resolve().parents[1]/'spectrum.py'
spec=importlib.util.spec_from_file_location('lyrics_spectrum',path)
module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)

class SpectrumTests(unittest.TestCase):
    def test_partial_frames_and_latest_complete_frame(self):
        decoder=module.Decoder()
        first=struct.pack('=32H',*range(32))
        last=struct.pack('=32H',*([65535]*32))
        self.assertIsNone(decoder.feed(first[:17]))
        result=decoder.feed(first[17:]+last+b'abc')
        self.assertEqual(result,[1.0]*32)
        self.assertEqual(decoder.pending,b'abc')

    def test_silent_frame_is_zero_and_configuration_is_32_mono(self):
        self.assertEqual(module.Decoder().feed(bytes(64)),[0.0]*32)
        for setting in ['bars = 32','channels = mono','bit_format = 16bit','source = auto','method = pipewire']:
            self.assertIn(setting,module.CONFIG)

    def test_stop_terminates_capture(self):
        process=Mock();process.poll.return_value=None
        module.stop(process)
        process.terminate.assert_called_once()
        process.wait.assert_called_once_with(timeout=1)
        process.stdout.close.assert_called_once()
