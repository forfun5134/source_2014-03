#!/usr/bin/env python3
"""反推 KncWX2Server 的 SP 呼叫合約（docs/08_database.md §3.10）。

用法（repo 根目錄）:
    python3 tools/extract_sp_contracts.py

輸出:
    /tmp/sprecs.json        逐呼叫點原始記錄
    stdout                  統計 + 未達 100% 的失敗案例

profile 固定為 SERV_COUNTRY_TWHK；改 profile 請換 files 清單。
"""
import re,glob,json

files=['KncWX2Server/Common/ServerDefine.h',
       'KncWX2Server/Common/OnlyGlobal/ServerDefine/ServerDefine_Global.h',
       'KncWX2Server/Common/OnlyGlobal/ServerDefine/ServerDefine_TWHK.h']
D=set()
for f in files:
    for line in open(f,encoding='latin-1',errors='replace'):
        t=line.strip()
        m=re.match(r'#\s*define\s+(\w+)',t)
        if m: D.add(m.group(1)); continue
        m=re.match(r'#\s*undef\s+(\w+)',t)
        if m: D.discard(m.group(1))
D.add('SERV_COUNTRY_TWHK')
def ev(expr):
    e=re.sub(r'defined\s*\(\s*(\w+)\s*\)',lambda m:str(m.group(1) in D),expr)
    e=re.sub(r'\b([A-Za-z_]\w*)\b',lambda m:str(m.group(1) in D),e)
    e=e.replace('&&',' and ').replace('||',' or '); e=re.sub(r'!(?!=)',' not ',e)
    try: return bool(eval(e,{'__builtins__':{}}))
    except Exception: return True

CALL=re.compile(r'(DO_QUERY[A-Z_]*)\s*\(\s*L"exec dbo\.([A-Za-z0-9_]+)"\s*(?:,\s*L"([^"]*)")?')
recs=[]
for f in glob.glob('KncWX2Server/**/*.cpp',recursive=True):
    lines=open(f,encoding='latin-1',errors='replace').read().split('\n')
    stack=[]
    for i,line in enumerate(lines):
        t=line.strip()
        m=re.match(r'#\s*ifdef\s+(\w+)',t)
        if m: stack.append([m.group(1) in D,m.group(1)]); continue
        m=re.match(r'#\s*ifndef\s+(\w+)',t)
        if m: stack.append([m.group(1) not in D,'!'+m.group(1)]); continue
        m=re.match(r'#\s*if\s+(.*)',t)
        if m: stack.append([ev(m.group(1)),m.group(1)[:40]]); continue
        m=re.match(r'#\s*elif\s+(.*)',t)
        if m:
            if stack: stack[-1]=[ev(m.group(1)) and not stack[-1][0],'elif']
            continue
        if re.match(r'#\s*else\b',t):
            if stack: stack[-1]=[not stack[-1][0],'else:'+stack[-1][1]]; continue
        if re.match(r'#\s*endif',t):
            if stack: stack.pop(); continue
        mm=CALL.search(line)
        if not mm: continue
        macro,sp,fmt=mm.group(1),mm.group(2),mm.group(3)
        tail=line[mm.end():]
        blk=[tail]
        j=i+1
        # continuation: keep consuming while block unbalanced or next non-empty starts with '%'
        def bal(s): return s.count('(')-s.count(')')
        while j<len(lines):
            if bal('\n'.join(blk))>0:
                blk.append(lines[j]); j+=1; continue
            nxt=lines[j].strip()
            if nxt.startswith('%'):
                blk.append(lines[j]); j+=1; continue
            if blk and blk[-1].strip().endswith('%'):
                blk.append(lines[j]); j+=1; continue
            break
        argtext='\n'.join(blk)
        # remove the leading ";" / "," ; split on top-level '%' tokens
        args=[]
        for am in re.finditer(r'%\s*(?!\s*$)()', argtext):
            pass
        # split by '%' that is followed by a non-format char
        hints={}
        for hm in re.finditer(r'//\s*@?([^\n]*)', argtext):
            pass
        parts=re.split(r'%', argtext)
        for pi,p in enumerate(parts[1:]):
            ex=p
            cm=re.search(r'//\s*(.*)', ex)
            if cm: hints.setdefault(pi, cm.group(1).strip())
            ex=re.sub(r'//[^\n]*','',ex)
            ex=ex.strip().lstrip(',').strip()
            # trim at top-level comma
            depth=0;cut=len(ex)
            for ci,ch in enumerate(ex):
                if ch=='(':depth+=1
                elif ch==')':depth-=1
                elif ch==',' and depth==0: cut=ci;break
            ex=ex[:cut].strip()
            ex=re.sub(r'\s+',' ',ex)
            if ex and not ex.startswith(')'):
                args.append((ex, hints.get(pi,'')))
        fbt='\n'.join(lines[j:j+60])
        fetch=[]
        if 'FETCH_DATA' in fbt:
            fseg=fbt.split('FETCH_DATA',1)[1][:1500]
            for fm in re.finditer(r'>>\s*([\w\.\->\[\]]+)',fseg): fetch.append(fm.group(1))
        recs.append(dict(file=f,line=i+1,macro=macro,sp=sp,fmt=fmt or '',
                         nargs=(fmt or '').count('%'),args=args,
                         alive=all(x[0] for x in stack),
                         guards=[x[1] for x in stack if x[1]],fetch=fetch))
json.dump(recs,open('/tmp/sprecs.json','w'),ensure_ascii=False)
alive=[r for r in recs if r['alive']]
print('records',len(recs),'alive',len(alive),'distinct alive sp',len({r['sp'] for r in alive}))
ok=[r for r in alive if r['nargs']==len(r['args'])]
print(f'fmt/arg MATCH: {len(ok)} / {len(alive)} = {100*len(ok)/len(alive):.1f}%')
bad=[r for r in alive if r['nargs']!=len(r['args'])]
for r in bad[:8]: print(' X',r['sp'],'|',r['fmt'],'| n=',r['nargs'],'args=',r['args'])
