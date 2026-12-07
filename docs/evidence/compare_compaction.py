"""Runs the compaction scenario and prints every summary: compare_compaction.py ROOT MODELS.json RUNS"""
import sys,json,pathlib,tempfile,time
root,models,n=sys.argv[1],sys.argv[2],int(sys.argv[3]); sys.path.insert(0,root)
from h2609.cli import build_agent
from h2609.models import make_model
import h2609; assert h2609.__path__[0].startswith(root)
for k in range(n):
    with tempfile.TemporaryDirectory() as t:
        t=pathlib.Path(t).resolve(); w=t/"w"; u=t/"u"; w.mkdir(); u.mkdir(); (u/"models.json").write_text(open(models).read())
        for i in range(8): (w/f"log{i}.txt").write_text(f"The code of file {i} is {i}{i}{i}.\n"+"filler line of text\n"*450)
        m=make_model("gpt-oss:20b",u); m.context_window=14000; real=m.complete; sums=[]; sizes=[]
        def complete(s,ms,ts):
            r=real(s,ms,ts)
            if not ts: sums.append((r.stop_reason,len(r.text)))
            else: sizes.append(r.input_tokens)
            return r
        m.complete=complete
        a=build_agent(m,w,mode="plan"); b=time.time()
        r=a.run("Read log0.txt to log7.txt with read_file, one at a time, and then list the code of every file.")
        print(json.dumps({"run":k+1,"ok":r.status=="answered" and all(f"{i}{i}{i}" in r.text for i in range(8)),"status":r.status,"reason":r.reason[:80],"exercised":a.compaction.count>0,"turns":r.turns,"compactions":a.compaction.count,"summaries":sums,"prompt_tokens":sizes,"s":round(time.time()-b)}),flush=True)
