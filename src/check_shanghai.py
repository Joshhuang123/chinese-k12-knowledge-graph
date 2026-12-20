"""上海版端到端不变量。无需网络或原件。"""
from graphlib import TopologicalSorter
import csv
import json
from build_learn_site import site_payload, BASE
from build_learn_questions import load
from shanghai_scope import ACTIVE, DATA, DISTRICT, CAT, SELECTED, read, pages, compact
from build_shanghai_books import catalog


def main():
    with (DATA/'baoshan-all-2026.csv').open(encoding='utf-8-sig', newline='') as f:
        allrows = {(r['公示学期'],int(r['附件表序']),int(r['原表行号（含表头）'])):r for r in csv.DictReader(f)}
    assert len(allrows)==787
    for term,d in DISTRICT.items():
        for r in d['rows']:
            full=allrows[term,r['table'],r['row']]
            assert r['imprint']==full['版别'] and r['book'].split('-')[2] in full['书名']
    assert len(SELECTED)==63 and len(ACTIVE)==55
    assert {k:len(v['rows']) for k,v in DISTRICT.items()} == {'2026秋':44,'2027春':38}
    assert sum('-w-' in k for k in ACTIVE)==32
    assert set(CAT['references'])==ACTIVE
    assert SELECTED-ACTIVE=={'sh-hj-数学-w-'+g+'b' for g in '34589'}|{'sh-hk-科学-w-'+g+'b' for g in '345'}
    assert sum(len(v) for v in CAT['references'].values())==64
    assert CAT['references']['sh-hj-数学-w-7b'][0]['code']=='SD-CJ-2024025'
    assert CAT['references']['sh-hj-数学-w-9a'][0]['code']=='待审'
    graph=read('shanghai-graph.json')
    nodes={n['id']: n for n in graph['nodes']}
    assert len(nodes)==len(graph['nodes'])
    assert {u['bookId'] for u in graph['units']}==ACTIVE
    for n in nodes.values():
        assert set(n['books'])<=ACTIVE
        if n['kind']=='sh':
            assert n['mainBook'] in n['books']
            assert n['stage']==(0 if n['grade']<=5 else 1 if n['grade']<=9 else 2)
    for nid, vol in [('math_7a_rjb_cpt41','6a'), ('math_7b_rjb_cpt43','6b'),
                     ('math_9a_rjb_cpt1','8a'), ('math_7b_rjb_cpt65','7b')]:
        assert nodes[nid]['mainBook']=='sh-hj-数学-w-'+vol
    assert nodes['math_4a_rjb_cpt22']['sections'][0]['section']=='16.2'
    for n in nodes.values():
        for book in n['books'].values():
            assert set(book['evidence']) - {'目录近似','同册'}
    for name in ('edges','isa'):
        pairs={(a,b) for a,b,*_ in graph[name]}
        assert len(pairs)==len(graph[name])
        dag=TopologicalSorter()
        for a,b in pairs:
            assert a in nodes and b in nodes
            dag.add(b,a)
        list(dag.static_order())
    payload=site_payload(BASE/'shanghai.html')
    keys=[n[5] for n in payload['nodes']]
    assert set(keys)==set(nodes)
    assert sorted([keys[a],keys[b],src] for b,a,src,*_ in payload['edges'])==graph['edges']
    assert ('physics_8b_rjb_cpt1','physics_8b_rjb_cpt51') in {(a,b) for a,b,*_ in graph['edges']}
    versions={t:{n['id']:n for n in load(t)['nodes']} for t in ('sh','rjb','kx')}
    assert set(versions['sh'])==set(nodes)
    assert versions['sh']['math_7b_rjb_cpt4']['loc']['sec'][0]['s']=='16.2'
    for nid,n in versions['sh'].items():
        bid=nodes[nid]['mainBook']
        if bid:
            assert n['loc']['bk']==bid
        for r in n.get('rd',[]):
            assert bid and r['b']==bid and compact(r['t']) in pages()[bid,r['p']]
        if n.get('mediaVerified'):
            assert CAT['platform'][bid]['id'] in read('lesson-scripts/sh_'+nid+'.json')['page']['image']
    quiz=list(map(json.loads,(DATA/'learn-questions.jsonl').read_text(encoding='utf-8').splitlines()))
    assert quiz and len({q['id'] for q in quiz})==len(quiz)
    assert quiz==json.loads((DATA/'learn-questions.js').read_text(encoding='utf-8').split('=',1)[1].strip().rstrip(';'))
    for q in quiz:
        n=versions[q['edition']][q['nodeId']]
        assert (n['n'],n['b'],n['g'])==(q['concept'],q['book'],q['grade'])
        assert len(set(q['options']))==4 and q['answer'] in list('ABCD')
        if q['from']=='图谱定义':
            assert n['d'] in q['explanation']
        if q['concept']=='个体' and '调查对象' in q['explanation']:
            assert q['nodeId']=='math_bx2_rjb_cpt105'
    data=catalog()
    assert {b['bid'] for b in data['books']}==SELECTED
    assert sum(len(b['practice']) for b in data['books'])==18
    for b in data['books']:
        assert bool(b['topics'] or b['practice'])==(b['bid'] in ACTIVE)
        for unit, task, key, tip in b['practice']:
            assert any(unit in c for c in b['chapters']) and task and key and tip, unit
    assert all(bool(b['chapters'])==(b['bid'] in ACTIVE) for b in data['books'])
    assert json.dumps(data,ensure_ascii=False,separators=(',',':')).replace('</','<\\/') in (BASE/'shanghai-books.html').read_text(encoding='utf-8')
    print(f"上海教材校验通过 | {len(nodes)} 节点 · {len(graph['edges'])} 条先修边 · {len(quiz)} 道题")


if __name__=='__main__':
    main()
