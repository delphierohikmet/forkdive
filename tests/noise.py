import sys,os,array,random
from pathlib import Path
sys.path.insert(0,str(Path(__file__).parent))
import speech_bench as b
r=random.Random(12)
for amp in (0,160,480,1200):
    for duration in (0.65,1.6,3.2):
        raw=array.array('h',(r.randint(-amp,amp) for i in range(int(16000*duration))))
        x=b.live.decode(raw.tobytes())
        print(amp,duration,ascii(x))
