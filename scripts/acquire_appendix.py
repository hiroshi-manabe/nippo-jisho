"""Fetch the Bodleian supplement independently of the Paris replacement leaves."""
from concurrent.futures import ThreadPoolExecutor
import json, hashlib, subprocess
from pathlib import Path
from PIL import Image
from acquire_bodleian_supplements import CACHE, ROOT, OBJECT, MANIFEST

def fetch(pair):
    i,c=pair
    stem=c['images'][0]['resource']['service']['@id']
    pid=f'supp-f{i//2:04d}{"rv"[i%2]}'
    path=CACHE/(pid+'.jpg')
    url=stem+'/full/full/0/default.jpg'
    if not path.exists():
        tmp=path.with_suffix('.part')
        subprocess.run(['curl','-fsSL','--max-time','150','--retry','4','--retry-all-errors','-o',tmp,url],check=True)
        with Image.open(tmp) as im: im.load()
        tmp.replace(path)
    with Image.open(path) as im:
        im.load()
        w,h=im.size
    print(pid,c['label'],w,h,flush=True)
    return dict(id=pid,view=pid,leaf=pid,canvas_label=c['label'],canvas=c['@id'],
        printed_page=c['label'],source_url=OBJECT,image_url=url,
        source_credit='Bodleian Library, Arch. B d.13. Photo: © Bodleian Libraries, University of Oxford. CC BY-NC 4.0.',
        image_stem='appendix/'+pid,cache_path=str(path.relative_to(ROOT)),width=w,height=h,
        sha256=hashlib.sha256(path.read_bytes()).hexdigest())

if __name__=='__main__':
    CACHE.mkdir(parents=True,exist_ok=True)
    manifest=CACHE/'manifest.json'
    if not manifest.exists():
        subprocess.run(['curl','-fsSL',MANIFEST,'-o',manifest],check=True)
    cs=json.loads(manifest.read_bytes())['sequences'][0]['canvases']
    assert [cs[i]['label'] for i in (670,671,672,815)]==['fol. o2r','fol. o2v','fol. p1r','fol. ii4v']
    with ThreadPoolExecutor(max_workers=4) as pool:
        pages=list(pool.map(fetch,enumerate(cs[672:816],2)))
    assert len({p['sha256'] for p in pages})==144
    (ROOT/'sources/appendix.json').write_text(json.dumps(dict(manifest=MANIFEST,pages=pages),ensure_ascii=False,indent=2)+'\n')
