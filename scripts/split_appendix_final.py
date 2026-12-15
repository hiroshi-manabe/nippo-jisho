"""Split cross-gutter detections above FINIS; retain the unmodified first run."""
import json
import subprocess
import sys
from PIL import Image
from recognize_appendix import ROOT, WORK, MODEL


def main():
    pid = 'supp-f0072v'
    rows = json.loads((WORK/f'{pid}-lines.json').read_bytes())
    halves = []
    for row in rows:
        a, b = row['baseline'][0][0], row['baseline'][-1][0]
        if row['y'] >= 1160 or b-a <= 1250:
            continue
        with Image.open(row['image']) as im:
            cut = round(im.width*(2090-a)/(b-a))
            for col,(x,end) in enumerate(((0,cut),(cut,im.width)),1):
                path = WORK/f'{pid}-split-{len(halves)}.png'
                im.crop((x,0,end,im.height)).save(path)
                half = dict(row, image=str(path), original=row['image'], column=col)
                for key in ('boundary','baseline'):
                    bound = min if col==1 else max
                    half[key] = [[bound(px,2090),py] for px,py in row[key]]
                halves.append(half)
    assert len(halves)==6
    (WORK/'closing-split.json').write_text(json.dumps(halves))
    subprocess.run([sys.executable, ROOT/'scripts/recognize_nippo_calamari.py',
                    *(r['image'] for r in halves), '--prepared', '--model', MODEL,
                    '--output', WORK/'closing-ocr.json'], check=True)


if __name__ == '__main__':
    main()
