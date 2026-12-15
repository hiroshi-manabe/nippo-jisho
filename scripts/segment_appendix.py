"""Rectify the supplement in the Kraken ARM environment, retaining raw detections."""
import json, time, sys
from pathlib import Path
from dataclasses import asdict
from PIL import Image, ImageOps
from kraken import blla
from kraken.lib.segmentation import extract_polygons
from ocr_line_images import prepare_rectified_line
import torch

ROOT=Path(__file__).resolve().parents[1]
WORK=ROOT/'.cache/ocr-model/appendix-v1'
def run():
    torch.set_num_threads(1)
    WORK.mkdir(parents=True,exist_ok=True)
    part,count=map(int,sys.argv[sys.argv.index('--part')+1].split('/')) if '--part' in sys.argv else (0,1)
    for i in range(2+part,146,count):
        pid=f'supp-f{i//2:04d}{"rv"[i%2]}'
        out=WORK/(pid+'-lines.json')
        if out.exists():continue
        path=ROOT/f'.cache/sources/bodleian/supplements/{pid}.jpg'
        while not path.exists() and '--follow' in sys.argv:
            time.sleep(3)
        if not path.exists():continue
        with Image.open(path) as scan:
            assert scan.height==4000
            seg=blla.segment(scan)
            (WORK/(pid+'-segmentation.json')).write_text(json.dumps(asdict(seg)))
            left,mid,right=(345,1440,2570) if i%2==0 else (940,2030,3180)
            rows=[]
            for crop,line in extract_polygons(ImageOps.invert(scan.convert('RGB')),seg):
                xs,ys=zip(*line.baseline)
                x,y=sum(xs)/len(xs),sum(ys)/len(ys)
                if not (left<x<right and 365<y<3520):continue
                col=1 if x<mid or i<4 or (i==145 and y>1060) else 2
                img=WORK/f'{pid}__{line.id}.png'
                prepare_rectified_line(ImageOps.invert(crop)).save(img)
                rows.append(dict(image=str(img),column=col,y=y,boundary=line.boundary,baseline=line.baseline))
            rows.sort(key=lambda r:(r['column'],r['y']))
            tmp=out.with_suffix('.tmp')
            tmp.write_text(json.dumps(rows))
            tmp.replace(out)
            print(pid,len(rows),flush=True)

if __name__=='__main__':run()
