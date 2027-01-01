"""Size-limited artwork thumbnails."""
import io
from PIL import Image, ImageOps
def thumb(raw):
    if not raw or len(raw)>12*1024**2:return None
    try:
        with Image.open(io.BytesIO(raw)) as pic:
            if pic.width*pic.height>18000000:return None
            pic.thumbnail((512,512))
            out=io.BytesIO()
            ImageOps.exif_transpose(pic).convert('RGB').save(out,format='JPEG',quality=84)
            return out.getvalue()
    except (OSError,Image.DecompressionBombError,ValueError):return None
