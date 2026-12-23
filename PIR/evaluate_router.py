"""Small reproducible intent smoke set. Only fabricated sentences, no user content."""
import collections
import statistics
import time
import router

CASES = {
    'find':['找出签证的那份笔记','帮我搜索实习周报','查一下申请材料','检索开会资料','find my project notes'],
    'recall':['我一般喜欢哪种格式','我的写作偏好是什么','我上次决定了什么','我习惯使用哪种语言','what did I decide last time'],
    'draft':['记住我喜欢清淡的汤','以后请记得叫我小张','帮我记住下次要带水','请记下我明天有课','remember that I like piano'],
    'ask':['根据笔记总结讨论结果','结合项目资料分析利弊','对比这两份资料','根据知识库回答计划进展','summarize my meeting notes'],
    'chat':['帮我写一段新年贺词','把这句话翻译成英语','什么是动态规划','给我讲个故事','write a poem about wind'],
}


# Separate sanity set added after tuning on CASES. Do not optimize on this set.
CHECK = {
    'find':['请查找课程安排的原文','搜一下预算表','where are the notes on design','检索去年提交的论文'],
    'recall':['我之前的选择是哪个','我喜欢哪种回答方式','上次我用的是哪套环境','recall my keyboard preference'],
    'draft':['记一下开会用英文','我想把这句话存入记忆','请你记住明天复习','save my preference for tea'],
    'ask':['基于我的笔记归纳重点','从这两份资料里提炼区别','根据课程资料给出复习建议','based on my notes give me ideas'],
    'chat':['给我写首诗','解释一下递归调用','能把这句话翻译成英文吗','hello there']
}


def report(model='',cases=CASES,hybrid=False):
    paths=collections.Counter()
    scores=collections.Counter()
    times=[]
    print('Backend:',model or ('0.4 rules + abstention' if hybrid else 'built-in 3-NN'), '| Auto router' if hybrid else '| Raw classifier')
    for label,questions in cases.items():
        for q in questions:
            start=time.perf_counter()
            try:
                if hybrid:
                    guess,why,_=router.decide(q,'auto',model)
                    if 'fallback' in why:
                        paths['fallback']+=1
                    elif why.startswith('Ollama'):
                        paths['Ollama']+=1
                    elif guess=='clarify':
                        paths['clarify']+=1
                    elif why.startswith('Local 3-NN') or why.startswith('Local classifier'):
                        paths['3-NN']+=1
                    else:
                        paths['rules']+=1
                else:
                    guess=router.llm_route(model,q) if model else router.classify(q)[0]
            except router.ModelError as e:
                raise SystemExit(str(e)) from None
            times.append(1000*(time.perf_counter()-start))
            if guess==label:
                scores[label]+=1
            else:
                print(label,'->',guess,q)
        print(label,scores[label],'/',len(questions))
    print('Total',sum(scores.values()),'/',len(times),'| median %.2f ms'%statistics.median(times))
    if hybrid:
        print('Route paths:',dict(paths))
    print('Small sample only. Not a general accuracy estimate.')


if __name__=='__main__':
    report()
