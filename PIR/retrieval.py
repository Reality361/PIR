"""Three independent candidate lists, rank fusion, then scope/revision recheck."""
from collections import Counter
import re
import unicodedata
import semantic
import router
from vault import today, tokens

# Small, reviewable bilingual vocabulary. This is query expansion, not an embedding.
GROUPS = tuple(row.split('|') for row in """
费用|花费|开销|支出|expenses|cost
学费|学杂费|tuition
预算|预算上限|budget
申请|申报|application
工作机会|就业|求职|找工作|就业前景|employment|job prospects
推荐信|推荐函|reference letter|recommendation letter
简历|履历|resume|cv
导师|指导老师|supervisor|advisor
上课时间|课表|课程表|timetable
奖学金|奖助金|scholarship
材料提交|递交|submission
截止日期|截止时间|最后期限|到期日|deadline|due date
英语考试|雅思|ielts
口语|口试|speaking
分数|成绩|考了几分|score|grade
写代码|编程|程序设计|开发环境|coding|programming
代码仓库|源码库|repository
数据库|database
人工智能|artificial intelligence|ai
机器学习|machine learning|ml
深度学习|deep learning
显卡|图形处理器|gpu
便携电脑|笔记本电脑|laptop
存储副本|备份|backup
相机|摄像头|camera
校准|标定|calibration
实验报告|lab report
论文|研究文章|paper|thesis
摘要|概要|abstract
会议纪要|会议记录|开会记录|meeting minutes|meeting notes
待办|下一步行动|行动项|todo|action items
复盘|回顾总结|retrospective
实习|internship
偏好|喜欢|偏爱|喜爱|偏好设置|preference|preferences|prefer
常用|习惯|usually
决定|选定|选择|决策|decision|choice
常住地|居住地|住址|address
宿舍|学生公寓|dormitory
地铁|轨道交通|subway|metro
飞机|航班|flight
旅行|出游|旅游|travel
""".strip().splitlines())


def aliases(q):
    q=unicodedata.normalize('NFKC',q).casefold()
    def contains(w):
        if w.isascii():
            return re.search(r'(?<![a-z0-9])'+re.escape(w)+r'(?![a-z0-9])',q)
        return w in q
    return [w for group in GROUPS if any(map(contains,group)) for w in group if not contains(w)][:24]


def search(vault,q,project,kind,cfg):
    warnings=[]
    direct=vault.search(q,project,kind,limit=18)
    extra=aliases(q)
    expanded=[]
    if extra:
        for h in vault.search(' '.join(extra),project,kind,limit=24):
            if any(w in (h['title']+' '+h['snippet']).casefold() for w in extra):
                expanded.append(h)
    dense=[]
    if cfg['embed']:
        try:
            dense=semantic.nearest(vault,cfg,q,project,kind)
        except (router.ModelError,ValueError) as e:
            warnings.append('Embedding search unavailable, Using local keyword search.'+str(e))
    hits={}
    scores=Counter()
    # Weighted reciprocal rank fusion. Scores from the three channels are not comparable.
    for label,rows,weight in [('Keywords',direct,1.0),('Synonyms',expanded,.78),('Vectors',dense,.95)]:
        for rank,h in enumerate(rows,1):
            k=h['id'],h['rev'],h['pos']
            obj=hits.setdefault(k,dict(h,channels=[]))
            obj['channels'].append(label)
            if 'similarity' in h:
                obj['similarity']=h['similarity']
            scores[k]+=weight/(12+rank)
    wanted=list(dict.fromkeys(tokens(q)))[:72]
    for k,h in hits.items():
        txt=(h['title']+' '+h['snippet']).casefold()
        if q.casefold() in txt:
            scores[k]+=.10
        elif wanted:
            scores[k]+=.03*sum(t in txt for t in wanted)/len(wanted)
    # Specific programming questions must not match an unrelated preference solely via "喜欢".
    topic=bool(re.search(r'编程|写代码|开发环境|\b(?:coding|programming)\b',q,re.I)
               and re.search(r'偏好|习惯|喜欢|常用|prefer|habit',q,re.I))
    programming=re.compile(r'开发|编程|代码|测试|调试|操作系统|终端|编辑器|数据库|脚本|程序设计|coding|programming|python|c\+\+|javascript|typescript|java\b|rust\b|powershell|linux|windows|macos|vscode|vs code|git\b|pytest|sql|docker|golang|ruby\b|php\b',re.I)
    out=[]
    seen=Counter()
    with vault.connect() as db:
        for (key,rev,pos),_ in scores.most_common():
            if topic and not programming.search(hits[key,rev,pos]['title']+' '+hits[key,rev,pos]['snippet']):
                continue
            if seen[key]>=2:
                continue
            if not db.execute("""SELECT 1 FROM pir_now WHERE id=? AND rev=? AND
                    (expires='' OR expires>=?) AND (?='' OR project=?) AND (?='' OR kind=?)""",
                    (key,rev,today(),project,project,kind,kind)).fetchone():
                continue
            out.append(hits[key,rev,pos])
            seen[key]+=1
            if len(out)==5:
                break
    return out,' '.join(warnings)
