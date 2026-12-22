"""Generate explicitly synthetic demo assets without touching existing photos."""
import argparse
import json
import tempfile
from pathlib import Path
from PIL import Image, ImageDraw


def generate(output):
    output = Path(output).resolve()
    if output.exists() and any(output.iterdir()):
        raise ValueError('Refusing to overwrite an existing nonempty demo source directory.')
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='ourverse-synthetic-demo-', dir=output.parent) as temporary:
        stage = Path(temporary)
        places = [{'id': f'synthetic-place-{i}', 'name': f'合成演示地点 {i}', 'lat': lat, 'lon': lon,
                   'note': '合成内容的布局示意点，不是照片 GPS。'}
                  for i, (lat, lon) in enumerate([(48.9, 2.3), (35.7, 139.7), (-33.9, 151.2)], 1)]
        assets = []
        for index in range(25):
            identity = f'synthetic-{index+1:03d}'
            image = Image.new('RGB', (720, 480), ((index*37+20) % 200, (index*61+25) % 180, (index*23+50) % 190))
            draw = ImageDraw.Draw(image)
            draw.rectangle((35, 35, 685, 445), outline='#e6d2a6', width=4)
            draw.ellipse((180+index % 5*12, 95, 470, 365), outline='#fff5da', width=8)
            draw.line((75, 370-index*4, 640, 130+index*3), fill='white', width=3)
            draw.text((55, 55), f'OURVERSE SYNTHETIC {index+1:02d}', fill='white')
            image.save(stage / (identity+'.jpg'), 'JPEG', quality=88)
            assets.append({'id': identity, 'name': identity+'.jpg', 'folder': 'synthetic-only',
                           'taken': None, 'lat': None, 'lon': None, 'width': 720, 'height': 480})
        events, offset = [], 0
        for index in range(14):
            count = 2 if index < 11 else 1
            events.append({'id': f'synthetic-event-{index+1:02d}', 'date': f'2026-01-{index+1:02d}',
                           'title': f'合成记忆 {index+1:02d}', 'kind': 'piece' if index % 2 else 'travel',
                           'place': places[index % len(places)]['id'],
                           'ids': [a['id'] for a in assets[offset:offset+count]],
                           'summary': '程序生成的几何图片与示例日期，仅供演示，不是真实经历。', 'first': False})
            offset += count
        (stage/'demo.json').write_text(json.dumps({'places': places, 'assets': assets, 'events': events},
                                                ensure_ascii=False, indent=2), encoding='utf-8')
        if output.exists():
            output.rmdir()
        stage.rename(output)
    return {'output': str(output), 'synthetic_assets': len(assets), 'synthetic_events': len(events)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=Path(__file__).resolve().parents[1]/'ourverse/demo-source')
    args = parser.parse_args()
    print(json.dumps(generate(args.output), ensure_ascii=False))


if __name__ == '__main__':
    main()
