import unittest
from io import BytesIO

import numpy as np
from PIL import Image

from photo_core import (PRESETS_MM, apply_geometry, encode_jpeg, encode_photo,
                        output_dimensions, replace_background, sample_background)


class PhotoCoreTests(unittest.TestCase):
    def test_connected_background_does_not_remove_matching_clothing_detail(self):
        a = np.full((180, 140, 3), (65, 145, 220), dtype=np.uint8)
        a[30:160, 30:110] = (230, 195, 175)
        a[80:100, 60:80] = (65, 145, 220)
        image = Image.fromarray(a)
        result, _ = replace_background(image, sample_background(image), edge=0)
        b = np.asarray(result)
        np.testing.assert_array_equal(b[0, 0], (255, 255, 255))
        np.testing.assert_array_equal(b[30:160, 30:110], a[30:160, 30:110])

    def test_gradient_backdrop_and_foreground_identity(self):
        h, w = 300, 240
        a = np.empty((h, w, 3), dtype=np.uint8)
        for y in range(h):
            a[y] = (65+y//5, 140+y//5, 205+y//6)
        a[50:270, 70:170] = (45, 30, 25)
        a[100:180, 85:155] = (230, 195, 175)
        result, _ = replace_background(Image.fromarray(a), (65,140,205), edge=2)
        b = np.asarray(result)
        np.testing.assert_array_equal(b[:, 5], np.full((h,3),255))
        np.testing.assert_array_equal(b[110:170,95:145],a[110:170,95:145])

    def test_white_background_keeps_dark_subject(self):
        a = np.full((150,120,3),250,dtype=np.uint8)
        a[25:140,35:85] = (35,30,25)
        result, _ = replace_background(Image.fromarray(a), (250,250,250), (215,48,48))
        b = np.asarray(result)
        np.testing.assert_array_equal(b[0,0],(215,48,48))
        np.testing.assert_array_equal(b[80,60],a[80,60])

    def test_brushes_override_automatic_mask(self):
        image = Image.new("RGB", (100,100), (65,145,220))
        result, _ = replace_background(image,(65,145,220),strokes=[(.5,.5,.15,"keep")])
        self.assertEqual(result.getpixel((50,50)),(65,145,220))
        self.assertEqual(result.getpixel((0,0)),(255,255,255))

    def test_file_limit_includes_encoded_jpeg(self):
        rng = np.random.default_rng(42)
        image = Image.fromarray(rng.integers(0,256,(600,800,3),dtype=np.uint8))
        data, size, _ = encode_jpeg(image, max_bytes=40_000)
        self.assertLess(len(data),40_000)
        self.assertEqual(Image.open(BytesIO(data)).size,size)

    def test_physical_and_custom_dimensions(self):
        self.assertEqual(output_dimensions("一寸 25×35 mm"),((295,413),300))
        self.assertEqual(output_dimensions("二寸 35×49 mm"),((413,579),300))
        self.assertEqual(output_dimensions("自定义毫米","25","35","600"),((591,827),600))
        self.assertEqual(output_dimensions("自定义像素","400","600","300"),((400,600),300))
        for w,h in (("0","30"),("-2","30"),("nan","35"),("800","600")):
            with self.assertRaises((ValueError,OverflowError)):
                output_dimensions("自定义毫米",w,h)

    def test_all_formats_have_correct_headers_dimensions_and_resolution(self):
        photo = Image.new("RGB",(120,160),(238,202,180))
        photo = apply_geometry(photo,(295,413))
        for fmt,expected in (("JPG","JPEG"),("PNG","PNG"),("WebP","WEBP")):
            with self.subTest(format=fmt):
                data,size,_ = encode_photo(photo,fmt,100_000,allow_resize=False,dpi=300)
                with Image.open(BytesIO(data)) as decoded:
                    self.assertEqual(decoded.format,expected)
                    self.assertEqual(decoded.size,(295,413))
                    if fmt in ("JPG","PNG"):
                        self.assertAlmostEqual(decoded.info["dpi"][0],300,delta=.1)
                self.assertLess(len(data),100_000)

    def test_exact_size_is_not_shrunk_to_satisfy_byte_limit(self):
        rng = np.random.default_rng(7)
        image = Image.fromarray(rng.integers(0,256,(400,400,3),dtype=np.uint8))
        for fmt in ("JPG","PNG"):
            with self.assertRaises(ValueError):
                encode_photo(image,fmt,10_000,allow_resize=False)

    def test_padding_preserves_full_content_without_stretching(self):
        image = Image.new("RGB",(200,100),(0,0,0))
        result = apply_geometry(image,(100,150),fill=(255,255,255),fit="完整保留（留边）")
        self.assertEqual(result.size,(100,150))
        self.assertEqual(result.getpixel((50,0)),(255,255,255))
        self.assertEqual(result.getpixel((50,75)),(0,0,0))


if __name__ == "__main__":
    unittest.main()
