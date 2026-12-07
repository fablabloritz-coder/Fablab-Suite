"""PretGo — un upload d'image est vérifié par son contenu, pas par son nom.

Un fichier texte renommé ``.png`` ne doit jamais entrer dans la bibliothèque.
"""

import io
import os
import sys
import unittest

_APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _APP_DIR not in sys.path:
    sys.path.insert(0, _APP_DIR)

from werkzeug.datastructures import FileStorage  # noqa: E402

from utils import image_signature_matches, read_upload_head  # noqa: E402

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 16
JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 16
GIF = b"GIF89a" + b"\x00" * 16
WEBP = b"RIFF\x00\x00\x00\x00WEBP" + b"\x00" * 8


class UploadSignatureTests(unittest.TestCase):
    def test_html_renamed_as_png_is_refused(self):
        self.assertFalse(image_signature_matches(b"<html><script>", ".png"))
        self.assertFalse(image_signature_matches(b"<?php echo 1;", ".jpg"))
        self.assertFalse(image_signature_matches(b"", ".png"))

    def test_real_images_are_accepted(self):
        self.assertTrue(image_signature_matches(PNG, ".png"))
        self.assertTrue(image_signature_matches(JPEG, ".jpg"))
        self.assertTrue(image_signature_matches(JPEG, ".jpeg"))
        self.assertTrue(image_signature_matches(GIF, ".gif"))
        self.assertTrue(image_signature_matches(WEBP, ".webp"))

    def test_webp_container_is_checked(self):
        self.assertFalse(image_signature_matches(b"RIFF\x00\x00\x00\x00WAVE", ".webp"))

    def test_unknown_extension_is_refused(self):
        self.assertFalse(image_signature_matches(PNG, ".svg"))
        self.assertFalse(image_signature_matches(PNG, ""))

    def test_head_reading_does_not_consume_stream(self):
        fichier = FileStorage(stream=io.BytesIO(PNG), filename="photo.png")
        self.assertEqual(read_upload_head(fichier), PNG[:16])
        self.assertTrue(image_signature_matches(read_upload_head(fichier), ".png"))
        self.assertEqual(fichier.stream.tell(), 0)


if __name__ == "__main__":
    unittest.main()
