"""Link previews (Open Graph) and icons: what chat apps and browsers show for a shared link."""

import struct

import pytest
from django.contrib.staticfiles import finders
from django.templatetags.static import static
from django.urls import reverse

pytestmark = pytest.mark.django_db


def test_sign_in_page_has_link_preview_tags_with_absolute_urls(client):
    response = client.get(reverse("login"), HTTP_HOST="demo.example.org", secure=True)
    html = response.content.decode()

    assert '<meta property="og:title" content="Graduation MIS">' in html
    assert '<meta property="og:url" content="https://demo.example.org/accounts/login/">' in html
    image_url = f"https://demo.example.org{static('img/og-image.png')}"
    assert f'<meta property="og:image" content="{image_url}">' in html
    assert '<meta name="twitter:card" content="summary_large_image">' in html
    assert '<meta name="description" content="A management information system' in html


def test_pages_link_the_favicons(client):
    html = client.get(reverse("login")).content.decode()

    for name in ("favicon.ico", "favicon.svg", "apple-touch-icon.png"):
        assert static(f"img/{name}") in html


def test_favicon_ico_at_the_root_redirects_to_the_static_icon(client):
    response = client.get("/favicon.ico")

    assert response.status_code == 301
    assert response["Location"] == static("img/favicon.ico")


@pytest.mark.parametrize(
    ("name", "size"), [("og-image.png", (1200, 630)), ("apple-touch-icon.png", (180, 180))]
)
def test_preview_images_exist_at_the_size_the_tags_promise(name, size):
    path = finders.find(f"img/{name}")
    assert path is not None
    with open(path, "rb") as image:
        header = image.read(24)
    # PNG: 8-byte signature, then the IHDR chunk whose first fields are width and height.
    assert header[:8] == b"\x89PNG\r\n\x1a\n"
    assert struct.unpack(">II", header[16:24]) == size
