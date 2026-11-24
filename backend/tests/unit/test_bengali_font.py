"""The Bangla-digit invoices of the eval need a Bengali font. The API image
installs fonts-beng-extra, so there the generator must find one; otherwise
the eval silently leaves that kind of invoice out."""
from pathlib import Path

import pytest

from eval import bangladesh

FONT_DIR = Path("/usr/share/fonts/truetype/fonts-beng-extra")


@pytest.mark.skipif(not FONT_DIR.is_dir(), reason="fonts-beng-extra is not installed here")
def test_generator_finds_the_bengali_font_the_image_installs():
    assert bangladesh.bengali_font() == "Bengali"
