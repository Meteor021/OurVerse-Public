"""Create a single clearly labelled synthetic memory in an otherwise empty pilot root."""
import argparse
from pathlib import Path
from PIL import Image, ImageDraw
from ourverse.core import Store


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--root', required=True)
    args = p.parse_args()
    root = Path(args.root).resolve()
    if root.name != 'pilot-data':
        raise SystemExit('Refusing to seed anything except an explicitly named pilot-data directory.')
    store = Store(root, bootstrap=False)
    if store.list('memories') or store.list('assets'):
        raise SystemExit('Pilot is not empty; existing uploads were left untouched.')
    stage = store.put('life_periods', {'title': '日常生活 · 云端试用', 'people': []})
    source = root / 'synthetic-sample.jpg'
    image = Image.new('RGB', (1200, 800), '#101f34')
    draw = ImageDraw.Draw(image)
    for x, y, radius in [(250, 270, 70), (600, 430, 100), (920, 200, 45)]:
        draw.ellipse((x-radius, y-radius, x+radius, y+radius), outline='#e5c58f', width=6)
    draw.line((250, 270, 600, 430, 920, 200), fill='#8da5c0', width=3)
    image.save(source, 'JPEG', quality=90)
    asset = store.import_file(source)['asset']
    source.unlink()
    memory = store.put('memories', {'title': '云端联调样例', 'summary': '这是一张程序生成的测试图，并非真实照片。',
        'kind': 'piece', 'status': 'published', 'life_period_id': stage['id'], 'people': [],
        'photos': [{'asset_id': asset['id'], 'is_cover': 1, 'display_level': 'highlight'}]})
    print('One synthetic pilot memory created:', memory['id'])


if __name__ == '__main__':
    main()
