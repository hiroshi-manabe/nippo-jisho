"""Batch the prepared line images; never modify existing reviews."""
import json, subprocess, sys, time
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
WORK=ROOT/'.cache/ocr-model/appendix-v1'
MODEL=ROOT/'models/local/nippo-calamari-v2-styled'

def run():
    for start in range(2,146,4):
        batch=[]
        for i in range(start,start+4):
            pid=f'supp-f{i//2:04d}{"rv"[i%2]}'
            out=WORK/(pid+'-predictions.json')
            if out.exists():continue
            path=WORK/(pid+'-lines.json')
            while not path.exists() and '--follow' in sys.argv:time.sleep(4)
            if path.exists():
                batch.append((out,[r['image'] for r in json.loads(path.read_bytes())]))
        if not batch:continue
        temp=WORK/'prediction-batch.json'
        subprocess.run([sys.executable,ROOT/'scripts/recognize_nippo_calamari.py',
            *(im for _,images in batch for im in images),'--prepared','--model',MODEL,
            '--output',temp],check=True)
        data=json.loads(temp.read_bytes())
        by_image={line['image']:line for line in data.pop('lines')}
        for out,images in batch:
            partial=out.with_suffix('.tmp')
            partial.write_text(json.dumps(dict(data,lines=[by_image[im] for im in images]),ensure_ascii=False))
            partial.replace(out)
        temp.unlink()

if __name__=='__main__':run()
