import json
import shutil
import tempfile
from pathlib import Path
from .core import Store,uid

def prepare_demo(root):
    store=Store(root,demo=True,bootstrap=False)
    if store.setting('demo_ready',False):return store
    if store.list('memories'):
        # Interrupted setup keeps saved content; do not duplicate it.
        with store.connect(True) as c:c.execute('INSERT OR REPLACE INTO app_settings VALUES (?,?)',('demo_ready','true'))
        return store
    target=store.root
    stage=Path(tempfile.mkdtemp(prefix='.demo-build-',dir=target.parent))
    previous=target.with_name('.demo-previous-'+uid())
    try:
        candidate=Store(stage,demo=True,bootstrap=False)
        _populate_demo(candidate)
        target.rename(previous)
        try:stage.rename(target)
        except Exception:
            previous.rename(target)
            raise
        shutil.rmtree(previous)
        return Store(target,demo=True,bootstrap=False)
    finally:
        if stage.exists():shutil.rmtree(stage)

def _populate_demo(store):
    source=Path(__file__).parent/'demo-source'
    fixture=json.loads((source/'demo.json').read_text(encoding='utf-8'))
    people=[store.put('people',{'display_name':name,'role':role})['id'] for name,role in [('我（演示）','me'),('伙伴（演示）','partner')]]
    stage=store.put('life_periods',{'title':'演示素材 · 待确认编排','description':'缩小副本用于体验；标题、日期、人物和里程碑均为演示，不是已确认真实经历。','people':people})
    pids={};activities={}
    for p in fixture['places']:
        pids[p['id']]=store.put('places',{'name':p['name'],'kind':'city' if p['id']=='nanjing' else 'other',
          'latitude':p['lat'],'longitude':p['lon'],'coordinate_precision':'city_center' if p['id']=='nanjing' else 'approximate',
          'coordinate_source':'原型示意坐标','confirmation':'confirmed','note':p['note']+'；仅演示位置。'})['id']
        activities[p['id']]=store.put('activities',{'title':p['name']+' · 演示分组','kind':'travel','life_period_id':stage['id'],
            'description':'按素材来源分组；旅行是否实际发生、时间和人物须由用户确认。','people':people})['id']
    aidmap={}
    for a in fixture['assets']:
        imported=store.import_file(source/(a['id']+'.jpg'),source_name='演示缩小副本_'+a['name'])
        aidmap[a['id']]=imported['asset']['id']
    for e in fixture['events']:
        milestones=[]
        if e['first']:milestones=[{'kind':'first','label':'First · 演示人生节点','is_confirmed':1,'confirmed_by':people[0]}]
        store.put('memories',{'title':e['title'],'summary':e['summary'],'kind':e['kind'],
             'activity_id':activities[e['place']],'place_id':pids[e['place']],'place_confirmation':'confirmed',
             'time_start':e['date'],'time_source':'context','time_confirmation':'suggested','status':'published','people':people,
             'photos':[{'asset_id':aidmap[aid],'display_level':'highlight' if i==0 else 'memory','is_cover':int(i==0)} for i,aid in enumerate(e['ids'])],
             'notes':[{'body':'这段内容用于体验照片、文字与星点的关联。你可以在演示库编辑它，正式记录请切回“我的记忆”。',
                       'author_id':people[0],'is_primary':1,'origin':'imported','status':'published'}],
             'milestones':milestones},origin='imported')
    with store.connect(True) as c:c.execute('INSERT OR REPLACE INTO app_settings VALUES (?,?)',('demo_ready','true'))
    return store
