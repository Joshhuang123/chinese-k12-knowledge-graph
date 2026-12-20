"""限定上海视图使用的教材。原始跨版本数据保留，用于对照和审计。"""
import json
import re
from pathlib import Path
from functools import lru_cache

DATA = Path(__file__).resolve().parents[1] / 'data'


def read(name):
    return json.loads((DATA / name).read_text(encoding='utf-8'))


CAT = read('shanghai-2026.json')
DISTRICT = read('baoshan-2026.json')
BOOKS = {b['bookId']: b for b in read('shanghai-textbooks.json')['books']}
SELECTED = {r['book'] for term in DISTRICT.values() for r in term['rows']}
ACTIVE = SELECTED & BOOKS.keys()
OFFSETS = read('page-offsets-sh.json')

# 书名、版别和学制独立校验。平台有同出版社同名册，不能按出版社推断。
for bid in ACTIVE:
    book, entry = BOOKS[bid], CAT['platform'][bid]
    high = entry['stage'] == '高中'
    if (entry['id'] != book['contentId'] or bid not in CAT['references']
            or entry['edition'] != ('沪教版' if '-hj-' in bid else '沪科技版')
            or high != ('普通高中' in book['title'])
            or (not high and ('-w-' not in bid or '四学制' not in entry['stage']
                              or '2022年版' not in book['title']))):
        raise ValueError('需复核上海教材版本：' + bid)


def layout_grade(bid, fallback):
    # 排图取最早非补订年级。选修课程可能跨年级，不把坐标解释为授课学期。
    levels = {'高一':10, '高二':11, '高三':12}
    values = [levels[r['grade']] for term in DISTRICT.values() for r in term['rows']
              if r['book']==bid and not r['supplement'] and r['grade'] in levels]
    return min(values, default=fallback)


def compact(text):
    return re.sub(r'\s+', '', text)


@lru_cache(maxsize=1)
def pages():
    lookup = {}
    with (DATA/'lessons-sh.jsonl').open(encoding='utf-8') as f:
        for line in f:
            row = json.loads(line)
            if row['book'] in ACTIVE and not row.get('isToc'):
                lookup[row['book'],row['page']] = compact(row['text'])
    return lookup


def locate(quote, bid, candidates):
    # 合并后的引文列表没有逐句页码，必须在同册正文重新定位。
    text = compact(quote)
    return next((p for p in candidates if text and text in pages().get((bid,p),'')), None)
