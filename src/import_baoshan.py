"""从宝山区两份公示附件提取学生主教材。只存分类、册次和出处，不入库原件。"""
from pathlib import Path
import sys, csv, json, re, zipfile, hashlib
import xml.etree.ElementTree as ET

BASE = Path(__file__).resolve().parents[1]
TERMS = {
    '2026秋': 'ba575020-9cd8-4fd8-a403-dd0c202d74d7',
    '2027春': 'fc11437f-a736-4ae8-9627-5d8bdedce8dc',
}
NUM = '一二三四五六七八九'


def parse(path, term, export):
    with zipfile.ZipFile(path) as archive:
        doc = ET.fromstring(archive.read('word/document.xml'))
    rows = []
    for table, t in enumerate(doc.findall('.//{*}tbl'), 1):
        for line, tr in enumerate(t.findall('{*}tr'), 1):
            cells = [''.join(s.text or '' for s in tc.findall('.//{*}t'))
                     for tc in tr.findall('{*}tc')]
            if len(cells) < 4:
                continue
            if line == 1:
                continue
            if term == '2026秋':
                cells.insert(5, '')
            if len(cells) != 7:
                raise ValueError((term,table,line,cells))
            # 区公示中同册可跨年级或重复补订。全科表逐行保留，五科主图再去重。
            export.append([term, ('小学','初中','高中','高中')[table-1], *cells, table, line,
                           'https://xxgk.shbsq.gov.cn/article.html?infoid='+TERMS[term]])
            grade, _, imprint, name = cells[:4]
            name = re.sub(r'\s+', '', name)
            match = re.search('教科书(?:[（(]五·四学制[）)])?·(数学|物理|化学|生物学|科学)[（(]', name)
            if not match or re.search('手册|练习|实验|活动部分', name):
                continue
            subject = match[1].removesuffix('学') if match[1] == '生物学' else match[1]
            grade = grade.replace('高中','高').replace('年级','')
            code = {'科技社':'hk', '沪科技':'hk', '上教社':'hj'}[imprint]
            if table == 3:
                m = re.search('(选择性)?必修第?([一二三四1234])', name)
                vol = ('xzxbx' if m[1] else 'bx') + m[2].translate(str.maketrans('一二三四','1234'))
                system = 's'
            else:
                if '五·四学制' not in name or grade+'年级' not in name:
                    raise ValueError(name)
                vol = str(NUM.index(grade)+1) + ('a' if '上册' in name else 'b' if '下册' in name else '')
                system = 'w'
            rows.append(dict(book=f'sh-{code}-{subject}-{system}-{vol}', grade=grade,
                             table=table, row=line, imprint=imprint,
                             print=cells[5] if term=='2027春' else '', supplement='补订' in cells[-1]))
    return dict(url='https://xxgk.shbsq.gov.cn/article.html?infoid='+TERMS[term],
                sha256=hashlib.sha256(path.read_bytes()).hexdigest(), rows=rows)


if __name__ == '__main__':
    if len(sys.argv)!=3:
        sys.exit('python3 src/import_baoshan.py 2026秋.docx 2027春.docx')
    export = []
    result = {term:parse(Path(p),term,export) for term,p in zip(TERMS,sys.argv[1:])}
    for term,entry in result.items():
        print(term,len(entry['rows']))
    (BASE/'data/baoshan-2026.json').write_text(json.dumps(result,ensure_ascii=False,indent=1)+'\n',encoding='utf-8')

    with (BASE/'data/baoshan-all-2026.csv').open('w', encoding='utf-8-sig', newline='') as f:
        out = csv.writer(f, lineterminator='\n')
        out.writerow(['公示学期','学段','公示年级','类别','版别','书名','配套信息','出版情况','备注','附件表序','原表行号（含表头）','公示来源'])
        out.writerows(export)
