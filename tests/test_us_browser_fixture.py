"""Standalone local browser fixture, built with real Store/HTTP and synthetic content."""
from pathlib import Path
import argparse
import json
import sys
import tempfile
import threading
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from PIL import Image,ImageDraw
from ourverse.core import Store
from ourverse.httpd import Server

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--port',type=int,default=0);args=parser.parse_args()
    with tempfile.TemporaryDirectory(prefix='ourverse-star-browser-') as temporary:
        work=Path(temporary);store=Store(work/'data',bootstrap=False)
        people=[store.put('people',{'display_name':name,'role':role})['id'] for role,name in [('me','演示人物甲'),('partner','演示人物乙')]]
        places=[store.put('places',{'name':name,'kind':'city'})['id'] for name in ['海边','山间','城市','校园']]
        period=store.put('life_periods',{'title':'合成演示阶段','status':'published'})['id']
        assets=[]
        for i in range(6):
            photo=work/(str(i)+'.jpg');im=Image.new('RGB',(240,160),(30+i*15,65+i*8,85+i*12));d=ImageDraw.Draw(im)
            d.ellipse((35,20,160,145),outline='#dfc8ac',width=3);im.save(photo);assets.append(store.import_file(photo)['asset']['id'])
        titles=['海边的晚风','走过这条街','山间的清晨','回家的路上','一杯热咖啡','把今天记下来','路边的花开了','夏日片刻']
        for i in range(60):
            date=None if i==59 else f'{2024+i%3}-{i%12+1:02d}-{i%25+1:02d}'
            photos=[{'asset_id':assets[i%6],'display_level':'highlight','is_cover':1}] if i<6 else []
            store.put('memories',{'title':titles[i%8]+f' · {i+1:02d}','summary':'明确标注的合成记忆，仅用于星图布局与交互检查。',
                'kind':'travel' if i%3==0 else 'piece','status':'published','life_period_id':period,
                'time_start':date,'time_confirmation':'confirmed' if date else 'unknown',
                'place_id':places[i%4],'place_confirmation':'confirmed','people':people if i%2==0 else [people[i%2]],
                'is_treasured':int(i%7==0),'photos':photos})
        portrait=Image.new('RGB',(480,560),'#ede6dc');d=ImageDraw.Draw(portrait)
        d.polygon([(100,530),(145,390),(110,290),(120,150),(190,65),(290,70),(350,160),(332,245),
                   (400,300),(350,315),(352,350),(330,365),(345,390),(295,420),(260,420),(260,500),(350,540)],fill='#292c37')
        d.line([(245,245),(290,235),(320,245)],fill='#ede6dc',width=7)
        portrait.save(work/'portrait.png')
        server=Server(('127.0.0.1',args.port),store)
        print(json.dumps({'port':server.server_port,'portrait':str(work/'portrait.png')}),flush=True)
        threading.Thread(target=lambda:(sys.stdin.readline(),server.shutdown()),daemon=True).start()
        try:server.serve_forever()
        finally:server.server_close()

if __name__=='__main__':main()
