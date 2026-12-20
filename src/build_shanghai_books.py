"""把区公示、市教参和图谱合成可离线搜索的选书页。"""
from shanghai_practice import PRACTICE
import collections
import json
from shanghai_scope import ACTIVE, BOOKS, CAT, DATA, DISTRICT, SELECTED, read


def catalog():
    use = collections.defaultdict(list)
    for term,source in DISTRICT.items():
        for r in source['rows']:
            use[r['book']].append(dict(term=term, **r))
    graph = read('shanghai-graph.json')
    topics = collections.defaultdict(list)
    for n in graph['nodes']:
        bid = n['mainBook']
        if bid:
            first = next(iter(n['sections']),{})
            topics[bid].append([n['name'], n['id'], first.get('chapterName','')])
    toc = read('shanghai-toc.json')['books']
    items = []
    for bid in sorted(SELECTED):
        _,ed,subject,system,vol = bid.split('-')
        entry = CAT['platform'].get(bid)
        if bid in ACTIVE:
            volume = entry['volume']
            if system=='w':
                volume = '一二三四五六七八九'[int(vol[0])-1]+'年级'+volume
        else:
            volume = '一二三四五六七八九'[int(vol[0])-1]+'年级下册'
        chapters = []
        for c in toc.get(bid,{}).get("chapters",[]):
            title = ((c.get("no") or "")+" "+(c.get("name") or "")).strip()
            subs = [s["name"] for s in c.get("sections",[]) if s.get("name")]
            if title:
                chapters.append(title + (" · "+" / ".join(subs) if subs else ""))
        items.append(dict(bid=bid, subject='生物学' if subject=='生物' else subject, volume=volume,
                          stage='高中' if system=='s' else '小学' if int(vol[0])<=5 else '初中',
                          publisher='上海教育出版社' if ed=='hj' else '上海科学技术出版社',
                          edition='沪教版' if ed=='hj' else '沪科技版',
                          practice=PRACTICE.get(bid, []),
                          publisherUrl='https://www.seph.com.cn/' if ed=='hj' else 'https://www.sstp.com.cn/synopsis1.html',
                          title=BOOKS.get(bid,{}).get('title',''), chapters=chapters, topics=topics[bid],
                          refs=CAT['references'].get(bid,[]), use=use[bid]))
    return dict(books=items, sources={**CAT['sources'], **{t:d['url'] for t,d in DISTRICT.items()}},
                asOf=CAT['asOf'])


if __name__=='__main__':
    tpl=(DATA.parent/'viz/shanghai-books.html').read_text(encoding='utf-8')
    text=json.dumps(catalog(),ensure_ascii=False,separators=(',',':')).replace('</','<\\/')
    (DATA.parent/'shanghai-books.html').write_text(tpl.replace('__BOOKS__',text),encoding='utf-8')
