import os,sys,wave,random,statistics,math,time,tempfile,array
from pathlib import Path
root=Path(__file__).resolve().parents[1]
runtime=Path(os.environ['LOCALAPPDATA'])/'FreefallTerra'
sys.path[:0]=[str(root/'desktop')]+[str(runtime/d) for d in ('source/src','voice_lib','live_lib')]
import live,speech
speech.ROOT=runtime
speech.BIN=speech.find(runtime)
def measure():
    expected=['Not Defteri','Hesap Makinesi','Chrome','Claude','other','other','other','stop','stop','other']
    rnd=random.Random(72);timings=[];errors=[];bad=0
    for i in range(30):
        with wave.open(str(Path(tempfile.gettempdir())/'ForkdiveTTS'/f'{i}.wav')) as f:
            assert f.getframerate()==16000
            raw=array.array('h',f.readframes(f.getnframes()))
        if i%3==2:
            raw=array.array('h',(max(-32768,min(32767,v+rnd.randint(-135,135))) for v in raw))
        before=time.perf_counter()
        text=live.decode(raw.tobytes())
        elapsed=round(1000*(time.perf_counter()-before))
        if i:timings.append(elapsed)
        guess=live.first(text)[0] or ('stop' if live.is_stop(text) or live.norm(text) in ('dur','iptal') else 'other')
        if guess!=expected[i//3]:
            errors.append((i,ascii(text),guess))
            if i>=12 and guess not in ('other','stop'):bad+=1
    print('routing',30-len(errors),'/30; unwanted launches',bad,'median',statistics.median(timings),'p95',sorted(timings)[27], 'ms, fallback',speech.decoder.disabled)
    print(errors)
    assert bad==0 and not speech.decoder.disabled
if __name__=='__main__':measure()
