"""Small deterministic checks. Never treat a model's arithmetic as evidence."""
import re
import unicodedata

NUMBERS = {'一':1, '二':2, '两':2, '三':3, '四':4, '五':5, '六':6, '七':7, '八':8, '九':9, '十':10}
IDIOM_NEXT = set('一不句顿漏落差')
LITERAL = re.compile(r'''[“「『'\"]([^“”「」『』'\"\n]{1,40})[”」』'\"]\s*([一二两三四五六七八九十]|\d{1,2})个?字''')


def count(text):
    return sum(unicodedata.category(c)[0] in {'L','N'} for c in text)


def literal_issues(text):
    result=[]
    for match in LITERAL.finditer(text):
        literal, written = match.groups()
        # 『……』一字一顿地说 / 一字不差 / 一字一句: an idiom right after the
        # quote, not a count (0.8.6 A/B false positive that blocked a chapter).
        if '个' not in match.group(0) and text[match.end():match.end() + 1] in IDIOM_NEXT:
            continue
        stated = NUMBERS[written] if written in NUMBERS else int(written)
        actual = count(literal)
        if stated != actual:
            result.append({'literal':literal, 'stated':stated, 'actual':actual,
                           'start':match.start(2), 'end':match.end(2)})
    return result


def memory_display(text):
    """Display a derived arithmetic correction; preserve source-bound originals."""
    issues=literal_issues(text)
    for issue in reversed(issues):
        text=text[:issue['start']]+str(issue['actual'])+text[issue['end']:]
    return text + ('（字数由程序校对；来源原文及原始记录未改写）' if issues else '')


def guidance(project, doc=None, chapter=None):
    # This quotation is already in this book's source-bound memory. Do not
    # introduce another book's characters/plot, or turn an author plan into fact.
    from . import memory_library
    doc=memory_library.read(project) if doc is None else doc
    cache={}
    if any('别接第三次' in item.get('content','') and item.get('status')=='active'
           and (chapter is None or not item['source'].get('chapter') or item['source']['chapter']<chapter)
           and memory_library.freshness(project,item,cache)!='stale' for item in doc['items']):
        return '【程序可复核纠错】“别接第三次”不含引号和标点是5个字。旧章/旧记忆所称“四个字”是计数错误，不能为追求前文一致而沿用。'
    return ''


# Reader-facing prose must not talk about its own chapters. In the 0.8.6
# step-0 check these patterns hit 17 real leaks in 13 final chapters of the
# reference book and nothing else. "读者/作者" were dropped: they matched
# in-story words such as 首读者 and 操作者.
_NUM = r'[0-9０-９一二三四五六七八九十百零两〇]+'
META = re.compile(
    r'[（(【\[]\s*(?:本章完|第' + _NUM + r'章\s*完|未完待续|全章完)\s*[）)】\]]'
    r'|第' + _NUM + r'章(?!节|程)'
    r'|(?:上一章|下一章|前一章|上章|下章|本章)(?!程|节)'
)

END_MARK = re.compile(
    r'\s*[（(【\[]?\s*(?:全书完|全文完|全剧终|本书完|全书终|大结局|完结|本章完|未完待续|第' + _NUM + r'章\s*完|完|END|THE END)\s*[）)】\]]?\s*$',
    re.IGNORECASE)


def strip_end_marks(text):
    """Drop trailing 全书完/（本章完）/END lines a polisher appended.

    They are never story text, and the engine (not the model) decides whether a
    chapter ends the book, so removing them is safe and cheaper than a rewrite.
    """
    if not isinstance(text, str):
        return text
    lines = text.rstrip().split('\n')
    changed = False
    while lines and (not lines[-1].strip() or END_MARK.fullmatch(lines[-1])):
        lines.pop()
        changed = True
    return '\n'.join(lines) + '\n' if changed and lines else text


TITLE_LINE = re.compile(r'\s*第' + _NUM + r'章(?:[\s:：·.、]|$)')
DOCUMENT_TAIL = set('则册法书》典程例本卷规令约纲录志')


def meta_issues(text):
    """Chapter-structure talk inside the body. Heading lines are skipped."""
    found=[]
    offset=0
    for line in str(text or '').splitlines(keepends=True):
        if not line.lstrip().startswith('#') and not TITLE_LINE.match(line):
            for match in META.finditer(line):
                # 守则第三章 / 《某书》第二章 name a document inside the story.
                if match.group(0).startswith('第') and match.start() and line[match.start()-1] in DOCUMENT_TAIL:
                    continue
                found.append({'text':match.group(0),'start':offset+match.start(),'end':offset+match.end()})
        offset+=len(line)
    return found


def issues(project, text):
    problems=[f'引用“{i["literal"]}”实际{i["actual"]}字，不是{i["stated"]}字' for i in literal_issues(text)]
    problems+=[f'正文出现章节元叙述“{i["text"]}”，删掉或改成故事内的说法（如“那天夜里”“上回在值班室”）' for i in meta_issues(text)]
    # Indirect references ("another photo's four words") are semantic, not a
    # provable literal-count error. Never hard-block them by keyword alone.
    return problems


def require(project, text):
    found=issues(project,text)
    if found:
        raise ValueError('确定性文字校验未通过：'+'；'.join(found[:5]))
