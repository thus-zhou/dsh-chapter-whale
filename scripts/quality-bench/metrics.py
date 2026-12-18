"""AI-flavour metrics for chapter text files (per 1k CJK chars). Usage: python metrics.py LABEL=dir_or_file [LABEL=...]"""
import re, sys, os, glob, json
P = {
 '比喻': r'像[^。，！？]{2,16}(?:一样|似的|般)?|仿佛|如同|宛如|好似',
 '冷硬修饰': r'精准|冰冷|冷硬|疯狂|令人牙酸|死死|狠狠|惨白|字字|一字一顿|极硬|极轻|极慢|极快|彻底|毫无|不可逆|瞳孔骤缩|指节发白|后背发凉',
 '术语腔': r'程序|机制|逻辑|锚定|闭环|物理|合法|判定|节点|链路|变量|参数|协议|模块',
 '不是A是B': r'不是[^。！？\n]{1,20}[，,]\s*(?:而)?是|最[^。，]{1,6}的不是',
 '格言短段': r'(?m)^[^“「\n]{2,14}[。！]$',
 '那是X段': r'(?m)^(?:那|这)是[^“\n]{2,30}。$',
 '精确数字': r'[零一二三四五六七八九十百\d]+(?:点[零一二三四五六七八九\d]+)?(?:度|米|毫米|厘米|秒|微米|公里)|\d{2}:\d{2}',
 '内心': r'心想|心里|暗想|想着|想起|觉得|忍不住|心头|心口|嘀咕',
 '笑': r'笑',
 '元叙述': r'第[零一二三四五六七八九十百千\d]+章(?!节|程)|(?:上一章|下一章|本章)(?!程|节)|读者|作者',
}
QUOTED = re.compile(r'[「“"]([^」”"]*)[」”"]')
PART = re.compile(r'[吧呢啊嘛呗呀啦哦哎嗯唉]')
def files(spec):
    if os.path.isdir(spec):
        return sorted(glob.glob(os.path.join(spec, '**', '*.md'), recursive=True) + glob.glob(os.path.join(spec, '**', '*.txt'), recursive=True))
    return [spec]
def measure(text):
    text = re.sub(r'(?m)^#.*\n', '', text)
    k = max(1, len(re.findall(r'[一-鿿]', text)))
    r = {p: round(1000 * len(re.findall(x, text)) / k, 2) for p, x in P.items()}
    q = QUOTED.findall(text)
    r['对白语气词/百句'] = round(100 * sum(1 for s in q if PART.search(s)) / max(1, len(q)), 1)
    paras = [x for x in text.split('\n') if x.strip()]
    r['单句段占比%'] = round(100 * sum(1 for x in paras if len(re.findall(r'[。！？]', x)) <= 1) / max(1, len(paras)), 1)
    r['_chars'] = k
    return r
out = {}
for arg in sys.argv[1:]:
    label, spec = arg.split('=', 1)
    rows = {os.path.basename(f): measure(open(f, encoding='utf-8', errors='ignore').read()) for f in files(spec)}
    keys = [k for k in next(iter(rows.values())) if not k.startswith('_')] if rows else []
    avg = {k: round(sum(v[k] for v in rows.values()) / len(rows), 2) for k in keys} if rows else {}
    out[label] = {'files': rows, 'avg': avg}
    print(label, len(rows), 'files', json.dumps(avg, ensure_ascii=False))
json.dump(out, open('metrics-result.json', 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
