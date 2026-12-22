import io
import sqlite3
from zoneinfo import ZoneInfo
from PIL import Image
import pillow_heif
import ourverse

pillow_heif.register_heif_opener()
ZoneInfo('Asia/Shanghai')
with sqlite3.connect(':memory:') as connection:
    assert connection.execute('SELECT 1').fetchone()[0] == 1
photo=Image.new('RGB',(160,120),'navy')
output=io.BytesIO()
photo.save(output,format='HEIF')
with Image.open(io.BytesIO(output.getvalue())) as decoded:
    decoded.load()
    assert decoded.size == (160,120)
print('Runtime check passed: OurVerse '+ourverse.__version__)
