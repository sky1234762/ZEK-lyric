import importlib.util
from pathlib import Path
import tempfile
import unittest

try:
    import cairo
    import gi
    gi.require_version('Pango', '1.0')
    gi.require_version('PangoCairo', '1.0')
    from gi.repository import Pango, PangoCairo
    AVAILABLE = True
except (ImportError, ValueError):
    AVAILABLE = False

ROOT = Path(__file__).resolve().parents[1]


@unittest.skipUnless(AVAILABLE, 'Pango/Cairo is needed for actual gradient raster tests')
class GradientTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        spec = importlib.util.spec_from_file_location('lyrics_gradient', ROOT/'render_gradient.py')
        cls.renderer = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.renderer)

    def spec(self, **changes):
        data = dict(text='H',size=56,width=584,height=67.2,color1='#ff0000',color2='#0000ff',font='sans-serif')
        data.update(changes)
        return data

    def test_actual_raster_has_continuous_color_and_no_horizontal_seams(self):
        with tempfile.TemporaryDirectory() as directory:
            result = self.renderer.render(self.spec(), Path(directory))
            image = cairo.ImageSurface.create_from_png(result['path'])
            pixels = bytes(image.get_data())
            stride = image.get_stride()
            columns = []
            for x in range(image.get_width()):
                opaque = []
                for y in range(image.get_height()):
                    b,g,r,a = pixels[y*stride+x*4:y*stride+x*4+4]
                    if a == 255:
                        self.assertEqual(g,0)
                        self.assertLessEqual(abs(r+b-255),1)
                        opaque.append((r,b))
                if opaque:
                    # Vertical stroke is one color; only horizontal position changes it.
                    self.assertLessEqual(max(c[0] for c in opaque)-min(c[0] for c in opaque),1)
                    columns.append((x,opaque[0][0]))
            self.assertGreater(len(columns),80)
            self.assertEqual([x for x,_ in columns],list(range(columns[0][0],columns[-1][0]+1)))
            self.assertGreater(columns[0][1],240)
            self.assertLess(columns[-1][1],15)
            for previous,current in zip(columns,columns[1:]):
                self.assertGreaterEqual(previous[1],current[1])
                self.assertLessEqual(previous[1]-current[1],4)

    def test_font_color_and_text_change_cache_identity(self):
        with tempfile.TemporaryDirectory() as directory:
            directory=Path(directory)
            first=self.renderer.render(self.spec(text='中文 & < >'),directory)
            before=Path(first['path']).stat().st_mtime_ns
            repeat=self.renderer.render(self.spec(text='中文 & < >'),directory)
            self.assertEqual(first,repeat)
            self.assertEqual(Path(first['path']).stat().st_mtime_ns,before)
            self.assertEqual(len(list(directory.glob('*.png'))),1)
            for changes in [dict(color1='#123456'),dict(color2='#00ff00'),dict(size=64),dict(text='下一首')]:
                other=self.renderer.render(self.spec(**changes),directory)
                self.assertNotEqual(first['path'],other['path'])

    def test_long_text_ellipsizes_and_geometry_remains_bounded(self):
        with tempfile.TemporaryDirectory() as directory:
            result=self.renderer.render(self.spec(text='很长的中文歌词'*30,width=280),Path(directory))
            self.assertGreaterEqual(result['left'],0)
            self.assertLessEqual(result['right'],280)
            image=cairo.ImageSurface.create_from_png(result['path'])
            self.assertEqual(image.get_width(),840)
            self.assertEqual(image.get_height(),202)

    def test_invalid_color_and_dimensions_are_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            for changes in [dict(color1='secondary'),dict(width=100000),dict(size=float('nan'))]:
                with self.subTest(changes=changes),self.assertRaises(ValueError):
                    self.renderer.render(self.spec(**changes),Path(directory))
            self.assertEqual(self.renderer.rgba('#12345680')[-1],128/255)
