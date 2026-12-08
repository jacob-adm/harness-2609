"""Lines that shellsplit.plain accepts, run in a real shell. Every command that ran must be one that split returned.

Usage, from the project directory: PYTHONPATH=. python docs/evidence/compare_plain_lines.py SHELL COUNT SEED [all]
With "all", every line that split can read is run, plain or not: a check that the comparison finds differences.
The commands are stand-ins that only record their arguments. A C compiler is needed (cc, or the one named in CC).
"""
import os,pathlib,random,shutil,subprocess,sys,tempfile
from concurrent.futures import ThreadPoolExecutor
from h2609 import shellsplit as s
STAND_IN=r'''#include <fcntl.h>
#include <string.h>
#include <unistd.h>
int main(int c,char**v){char b[65536];int n=0;for(int i=0;i<c;i++){const char*s=v[i];if(!i){const char*p=strrchr(s,'/');if(p)s=p+1;}int l=strlen(s);if(n+l+2>65536)return 9;memcpy(b+n,s,l);n+=l;b[n++]=1;}b[n++]=2;int f=open("../log",O_WRONLY|O_CREAT|O_APPEND,0600);write(f,b,n);return (v[0][strlen(v[0])-1]-'0')%3==0;}
'''
sh,N,seed=sys.argv[1],int(sys.argv[2]),int(sys.argv[3]); R=random.Random(seed)
base=pathlib.Path(tempfile.mkdtemp(prefix="pdiff-")); (base/"bin").mkdir()
(base/"rec.c").write_text(STAND_IN)
subprocess.run([os.environ.get("CC","cc"),"-w","-o",str(base/"bin/p1"),str(base/"rec.c")],check=True)
for i in range(2,7): os.link(base/"bin/p1",base/f"bin/p{i}")
P=["p1","p2","p3","p4","p5","p6"]
X=P*3+["p1 a","p2 -x","p3 b"]+[" "]*22+["\t","\n","\n",";",";","&&","||","|","|","&","(",")","{","}","{}","-{}",",",",o}","}","<",">",">/dev/null"," 2>&1"," >&2"," 2>/dev/null"," &>/dev/null"," 1>&2",">>","'","'",'"','"',"\\","\\\n"," \\\n","\\;","\\'",'\\"',"\\ ","\\#","\\(","\\$","#"," #","# it's","$","$X","$HOME","${X}","$(p4 z)","$((1))","`p5`","!","=","A=1","A=","A=(","[","[[","]]","*","?","~","'a;p2 q'","'$(p3)'",'"a $X b"','"a\\"b"','"$X"','"c\\\\"','"\\$(p1)"','"`p2`"','"it\'s"',"'#'","if","then","fi","for","do","done","time","function","case","in","esac","-","--","2","1","é","\r","\x01","@","%","^",",",":","+=1"]
def gen():
    if R.random()<.5: return "".join(R.choice(X) for _ in range(R.randrange(2,16)))
    out=[]
    for _ in range(R.randrange(1,5)):
        out.append(R.choice(P)+"".join(R.choice([" ","  "," \\\n "])+"".join(R.choice(X[24+22:]) for _ in range(R.randrange(1,3))) for _ in range(R.randrange(0,4))))
        out.append(R.choice([";","\n"," && "," || ","|"," # c'd\n"]))
    return "".join(out[:-1])
def readable(line):
    try: return bool(s.split(line)) or True
    except s.Unparseable: return False
accept=readable if sys.argv[4:]==["all"] else s.plain
lines=set(); tried=0
while len(lines)<N:
    tried+=1; l=gen()
    if accept(l): lines.add(l)
def one(a):
    i,l=a; d=base/f"r{i}"; (d/"w").mkdir(parents=True)
    r=subprocess.run([sh,"-c",l],cwd=d/"w",env={"PATH":str(base/"bin"),"HOME":"/h","X":"v w"},stdin=subprocess.DEVNULL,capture_output=True,timeout=20)
    log=(d/"log").read_bytes().decode("utf-8","replace") if (d/"log").exists() else ""
    ran=[c.split("\x01")[:-1] for c in log.split("\x02")[:-1]]; made=os.listdir(d/"w")
    try: got=s.split(l)
    except s.Unparseable: return None,bool(ran)
    bad=[]
    for c in ran:
        ok=any(list(g)==c or (g and g[0]==c[0] and any(getattr(w,"computed",False) or w[:1]=="~" or "~" in w for w in g)) for g in got)
        if not ok: bad.append(c)
    if bad or made or b"yntax" in r.stderr: return (l,got,bad,made,r.stderr[-80:]),bool(ran)
    return None,bool(ran)
with ThreadPoolExecutor(8) as ex: res=list(ex.map(one,enumerate(sorted(lines))))
bad=[r for r,_ in res if r]; hidden=[b for b in bad if b[2] or b[3]]
print(sh,"generated",tried,"plain and run",len(lines),"ran a stand-in",sum(x for _,x in res),"| hidden command or file made:",len(hidden),"| syntax errors only:",len(bad)-len(hidden))
for b in sorted(hidden,key=lambda b:len(b[0]))[:12]+sorted([b for b in bad if b not in hidden],key=lambda b:len(b[0]))[:5]: print("  ",b)
shutil.rmtree(base)
raise SystemExit(bool(bad))
