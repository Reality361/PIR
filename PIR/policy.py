"""Intent rules and consent boundaries. Unknown input is never a search command."""
import re
import unicodedata

NO_READ = re.compile(
    r'(?:不要|不许|不必|不用|不需|无需|别|禁止|不)(?:再|去|要|用)?(?:查询?|搜(?:索)?|检索|翻|参考|使用|访问|读(?:取)?|结合|看|调取|调用|打开|依赖|用).{0,24}?(?:库|记录|笔记|资料|文档|文件|记忆|历史|个人数据|信息|附件)|'
    r'(?:不查库|只用常识|不要联网也不要查库)|\b(?:without|do not|don.t|never|no)\b.{0,45}\b(?:paragraphs?|notes?|documents?|files?|data|memory|knowledge base|records?|history)\b')
NO_SAVE = re.compile(r'(?:不要|不用|别|不必|无需|禁止|勿|不想).{0,10}(?:记住|保存|存入|记下|记录|记忆)|\b(?:do not|don.t|never)\b.{0,12}\b(?:remember|store|save|record)\b')
SOURCE = re.compile(
 r'笔记(?!本电脑)|知识库|文档|资料|原文|原句|段落|附件|课件|文件(?!系统)|报告|周报|简报|记录|清单|日志|会议纪要|表格|课表|论文|幻灯片|上传的|保存的|收藏的|'
 r'\b(?:paragraphs?|notes?|documents?|files?|reports?|records?|minutes|proposals?|papers?|notebooks?|knowledge base|logbooks?|attachments?)\b')
ACTION = re.compile(
 r'总结|梳理|概括|对比|比较|提炼|归纳|分析|回答|整理|解释|介绍|讲解|哪些|几点|需要什么|提取|列出下一步|给出|建议|推断|汇总|概述|'
 r'\b(?:summari[sz]e|compare|extract|analy[sz]e|based on|according to|differences|takeaways)\b')
GROUND = re.compile(r'按(?:我|照)?上传|根据|结合|参考|按照|照着|基于|依据|从.{0,24}(?:里|中)|(?:笔记|文档|资料|知识库)(?:里|中)|\b(?:based on|according to|(?:in|using|from) (?:my|our|these|the))\b')
FIND = re.compile(
 r'^(?:(?:请你?|请帮我|帮我|麻烦|替我|给我|在.{0,24}?(?:中|里))\s*){0,3}'
 r'(?:搜一下|搜索|搜搜|检索|查找|查一下|找一下|找出|找找|翻出|翻一下|调出|定位|查阅|打开|列出含有|我想看看之前的)|'
 r'^(?:(?:please|can you|could you)\s+){0,2}(?:find|search|look up|locate|retrieve|pull up)\b')
CREATE = re.compile(
 r'(?:写一|写个|写首|写封|帮我写|撰写|代写|拟一|拟个|起草|润色|翻译|译成|改写|改得|实现|给我讲|讲个|讲讲|帮我算|计算一下|设计一|制定一|生成一|编写|推荐一)|'
 r'^(?:(?:please|can you|could you|help me)\s+){0,2}(?:write|translate|implement|create|draft|compose|polish|rewrite|give me|generate|design|how (?:can|do) i|tell me)\b')
PERSON = re.compile(
 r'你还记得|记不记得|回忆一下|^(?:请问|请告诉我|告诉我|你知道)?(?:我(?!怎么|怎样|如何|想问|想知道|能否|可以|需要|该|应该|想学|想写|要怎么|能不能)|上次|以前|之前|平时|通常).{0,50}(?:哪|什么|多少|几[分点次个岁]|怎样|怎么|吗|如何|还是|谁|何时|[?？])|'
 r'\b(?:recall|do you remember|do i|did i|have i|was my|is my|are my|my usual)\b')
DRAFT = re.compile(
 r'^(?:(?:请你?|帮我|请帮我|麻烦|以后|今后)\s*){0,3}(?:记住(?!了|的|吗)|记下(?!来了吗)|记一下|记得(?=叫我|称呼我|使用|用)|记录一下)\s*[：:,，]?\s*(.+)|'
 r'^(?:please\s+)?(?:remember that|save my preference|make a note that|keep a note that|store my|add to my memory that)\s+(.+)',re.I|re.S)
STORE = re.compile(r'^(?:更新我的偏好|保存我的偏好)|(?:存入|存进|保存到|加入|添加到|写入)(?:我的)?(?:长期|个人)?记忆|(?:请|帮我|并|把.{1,40})(?:记一下|记下来|记住)[。.!！]?$')


def norm(q):
    return unicodedata.normalize('NFKC',q).casefold().strip()


def blocked(q):
    return bool(NO_READ.search(norm(q)))


def rule(q,explain):
    s=norm(q)
    def result(label,why,body=q):
        return label,'Local rule · '+why,body
    if NO_READ.search(s):
        return result('chat','Retrieval disabled')
    if NO_SAVE.search(s):
        return result('chat','Do not save')
    # The text being quoted or translated is not an instruction to read data.
    if re.match(r'^(?:(?:请你?|帮我|请帮我|麻烦)\s*){0,3}(?:翻译|润色|改写|把.{0,12}(?:句|段|话|文字|内容).{0,10}(?:翻译|译成)|(?:please )?(?:translate|rewrite|polish)\b)',s) and re.search(r'[:“「"‘「]|这句|下文|如下|以下',s):
        return result('chat','Transform supplied text, no retrieval')
    m=DRAFT.match(q)
    if m:
        body=(m[1] or m[2]).strip()
        # Keep the whole sentence if stripping a prefix would remove meaning.
        if not m[1] or '记得' in q[:8]:
            body=q
        return result('draft','Save requested, Pending review',body or q)
    if re.match(r'^(?:请问|请|帮我)?(?:什么是|什么叫|如何|为什么|怎样|怎么)|^what (?:is|are) (?!my )',s) and not GROUND.search(s):
        return result('chat','General question, no retrieval')
    source=SOURCE.search(s)
    grounded=source and GROUND.search(s)
    locate=FIND.search(s)
    if source and re.search(r'(?:我的|上传的|保存的|这份|那份|\bmy\b)',s) and re.search(r'翻译|译成|润色|改写|\b(?:translate|polish|rewrite)\b',s):
        return result('ask','Transform saved content')
    if not grounded and not locate and re.search(r'为什么|怎么办|应该|如何解决|怎么样才能|\bdo i (?:need|have to|require)\b|\bwhy (?:do|did|should) i\b',s):
        return result('chat','Explanation or advice, no retrieval')
    if not grounded and re.search(r'^(?:请|帮我|给我|请帮我)?(?:写|撰写|设计|讲讲|翻译|润色|解释一下)|^(?:please )?(?:write|draft|translate|create|explain)\b',s) and not re.search(r'我的|这[份个几两篇些]|那[份个几两篇些]|上传|知识库|\b(my|these|our) (notes?|reports?|files?|documents?)\b',s):
        return result('chat','Creative writing, no retrieval')
    if grounded or (source and ACTION.search(s) and (
        re.search(r'我的|这[份个几两篇些]|那[份个几两篇些]|上周|日志|会议纪要|课件|笔记|周报|知识库|\b(my|our|these|the)\b',s)
        or re.match(r'总结|概括|归纳|比较|对比|提炼|梳理|读完|分析|汇总|整理',s))):
        if not locate or re.search(r'并|然后|再|and (?:summari|compare|analy)',s):
            return result('ask','Answer from sources')
    if (locate or (source and re.search(r'哪(?:里|儿)有|在哪|放哪|位置|原文[?。! ]*$|含有|展示出来|列出来|\bwhere (?:is|are)|which file|show me\b',s))
            or re.search(r'\bwhich file\b',s)):
        return result('find','Find sources')
    if CREATE.search(s) and not re.match(r'(?:请)?(?:记住|记下)',s) and not STORE.search(s):
        return result('chat','Writing, coding or conversion, no retrieval')
    if STORE.search(s) and not re.search(r'如何|怎么|为什么|什么是|能否|能不能|[?？]',s):
        return result('draft','Memory update requested, Pending review')
    if re.search(r'^(?:请问|请|帮我)?(?:什么是|什么叫|如何|为什么|怎样)|^what (?:is|are) (?!my )',s):
        return result('chat','General question, no retrieval')
    if personal(s) and re.search(r'偏好|习惯|个人信息|开发环境|preferences?',s):
        return result('ask','Use documents and memories')
    if PERSON.search(s) and not re.search(r'^(?:帮我|给我|为我|请帮我|教我|告诉我如何|我想知道什么是)',s):
        return result('recall','Personal experience or preference')
    if explain.search(s) or re.fullmatch(r'(?:你好|您好|早上好|谢谢|谢谢你|hi|hello|hello there|hey|你是谁)[!。? ]*',s):
        return result('chat','Chat, no retrieval')
    return None


def personal(s):
    return bool(re.search(
        r'^(?:(?:请问|请你|请|能不能|帮我|告诉我|你知道|你还记得|总结一下|总结|梳理|回顾一下|说说|介绍一下)[,， ]*){0,4}(?:我的?|本人|以前我|上次我|之前我|平时我).{0,36}(?:偏好|习惯|喜好|首选|常用|决定|常住地|喜欢|选择|打算|专业|预算|目标|个人信息|编程环境|开发环境|工作环境|母语|常住|称呼|名字|口味)'
        r'|\b(?:my|our)\b.{0,40}\b(?:preferences?|habits?|decisions?|goals?|favorites?|usual|setup)\b',s)
        and not re.search(r'^(?:我想(?:用|写|学|让|开发)|我喜欢.{0,20}[,， ](?:请|帮我|能否))',s)
        and (re.search(r'谁|哪些|什么|多少|怎样|如何|吗|哪种|哪个|怎么|[?？]|^(?:总结|请总结|梳理|回顾|说说|介绍一下|告诉我|你还记得)|\b(?:what|which|describe|summari[sz]e|tell me)\b',s)
             or re.fullmatch(r'我的.{0,20}(偏好|习惯|喜好|目标|决定|开发环境)',s)))
