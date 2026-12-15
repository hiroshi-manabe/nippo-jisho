"""Bootstrap editable 1604 supplement drafts from the frozen styled OCR run."""
from pathlib import Path
import hashlib
import json
import sys
from PIL import Image
from compile_level1_markdown import export_markdown, parse_markdown, write_json
from render_format_trial import validate_page, render_page
from structure_bodleian_supplement import structure_page
from acquire_bodleian_supplements import OBJECT, CACHE, ROOT
from recognize_appendix import MODEL

WORK = ROOT / '.cache/ocr-model/appendix-v1'
TRIAL = ROOT / 'pilot/format-v1-trial'


def prepare(pid):
    scan = CACHE / (pid + '.jpg')
    with Image.open(scan) as im:
        width, height = im.size
    page = dict(format='nippo-level1-page', format_version=1, id=pid,
                source=dict(repository='Bodleian Library Arch. B d.13', view=pid,
                            url=OBJECT, master_sha256=hashlib.sha256(scan.read_bytes()).hexdigest()),
                scope='full_dictionary_text_and_furniture',
                review=dict(origin='calamari_v2_machine_provisional',
                            wikisource_used_for_this_trial=False, physical_lineation_checked=False,
                            status='visual_draft'), zones=[])
    geo = dict(id=pid, source_size=[width, height], columns={})
    rows = json.loads((WORK / f'{pid}-lines.json').read_bytes())
    result = json.loads((WORK / f'{pid}-predictions.json').read_bytes())
    assert result['model'] == MODEL.name and result['mode'] == 'styled'
    preds = result['lines']
    assert [r['image'] for r in rows] == [p['image'] for p in preds]
    intro = pid.startswith('supp-f0001')
    last = pid == 'supp-f0072v'
    if intro:
        # Exclude only decorative bands and the device, not the raw detections.
        rows, preds = zip(*[(r,p) for r,p in zip(rows,preds) if not (
            1100 < r['y'] < 1450 if pid.endswith('r') else r['y'] > 1200)])
    if last:
        halves = json.loads((WORK/'closing-split.json').read_bytes())
        split = json.loads((WORK/'closing-ocr.json').read_bytes())['lines']
        assert [h['image'] for h in halves] == [p['image'] for p in split]
        replaced = {h['original'] for h in halves}
        assert len(replaced)==3 and replaced <= {r['image'] for r in rows}
        # Ornament clusters flanking FINIS and below LAVS DEO.
        pairs = [(r,p) for r,p in zip(rows,preds) if r['image'] not in replaced
                 and not (1150 < r['y'] < 1200 or 1250 < r['y'] < 1300 or r['y'] > 3200)]
        rows, preds = zip(*(pairs + list(zip(halves,split))))
        # End of the dictionary, then FINIS and a centred note across both columns.
        for row in rows:
            xs = [p[0] for p in row['baseline']]
            row['column'] = 2 if row['y'] >= 1160 or sum(xs)/len(xs) > 2090 else 1
        ordered = sorted(zip(rows, preds), key=lambda p: (p[0]['column'],p[0]['y']))
        rows, preds = zip(*ordered)
    for col in ([1] if intro else [1, 2]):
        name = f'column-{col}'
        zone = dict(id=name, kind='column', label=f'Column {col}', lines=[])
        page['zones'].append(zone)
        left, right = (300, 2620) if pid.endswith('r') else (860, 3250)
        g = dict(box=[left, 360, right, 3520], visual_review='ocr_bootstrap_unreviewed', lines={})
        geo['columns'][name] = g
        for row, pred in zip(rows, preds):
            if row['column'] != col:
                continue
            lid = f"c{col}-l{len(zone['lines'])+1:03d}"
            runs = pred['runs'] or [dict(typeface='roman', text='[unreadable]')]
            zone['lines'].append(dict(id=lid, runs=runs))
            if intro or last:
                xs, ys = zip(*row['boundary'])
                a, b = max(0, int(min(ys))-15), min(height, int(max(ys))+15)
                x, end = left, right
                if last and row['y'] < 1160:
                    if col == 1:
                        end = 2080
                    else:
                        x = 1990
                x, end = max(0,min(x,min(xs)-10)), min(width,max(end,max(xs)+10))
                g['lines'][lid] = dict(centre_y=row['y'], crop=[x,a,end-x,b-a],
                    context_crop=[x,max(0,a-80),end-x,min(height,b+80)-max(0,a-80)])
    if intro and pid.endswith('r'):
        lines = page['zones'][0]['lines']
        page['zones'] = [
            dict(id='column-1-title',kind='column',label='Supplement title',lines=lines[:5]),
            dict(id='column-1',kind='column',label='To the reader',lines=lines[5:-1]),
            dict(id='bottom-column-1',kind='page_furniture',label='Catchword',lines=lines[-1:])]
        del geo['columns']['column-1']['lines'][lines[-1]['id']]
    if not intro and not last:
        page, geo = structure_page(page, geo, rows)
        if pid == 'supp-f0002r':
            title = []
            for z in page['zones']:
                title.extend(l for l in z['lines'] if l['id'].startswith('c1-') and l['id'] <= 'c1-l006')
                z['lines'] = [l for l in z['lines'] if l not in title]
            for line in title:
                geo['columns']['column-1']['lines'].pop(line['id'], None)
            page['zones'] = [dict(id='section-column-1',kind='section_heading',
                                  label='Opening heading',lines=sorted(title,key=lambda l:l['id']))] + [
                z for z in page['zones'] if z['lines']]
    if last:
        zones = []
        for zone in page['zones']:
            g = geo['columns'][zone['id']]['lines']
            header = [l for l in zone['lines'] if g[l['id']]['centre_y'] < 565]
            if header:
                zones.append(dict(id='header-'+zone['id'], kind='running_header',
                                  label='Running header', lines=header))
                for line in header:
                    del g[line['id']]
            zone['lines'] = [l for l in zone['lines'] if l not in header]
            closing = [l for l in zone['lines'] if g[l['id']]['centre_y'] >= 1160]
            zone['lines'] = [l for l in zone['lines'] if l not in closing]
            zones.append(zone)
            if closing:
                zones.append(dict(id='column-2-closing',kind='column',label='Closing note',lines=closing))
        page['zones'] = zones
    path = WORK / (pid + '.md')
    path.write_text(export_markdown(page))
    parsed = parse_markdown(path)
    assert len(validate_page(parsed, path)) == len(rows)
    boxes = {lid: box for col in geo['columns'].values() for lid,box in col['lines'].items()}
    assert set(boxes) == {l['id'] for z in parsed['zones'] if z['kind']=='column' for l in z['lines']}
    for lid, box in boxes.items():
        for key in ('crop', 'context_crop'):
            x,y,w,h = box[key]
            assert 0 <= x < x+w <= width and 0 <= y < y+h <= height, (pid,lid,key,box)
    return parsed, geo


def main():
    pages = []
    for file in sorted(WORK.glob('supp-f*-predictions.json')):
        pid = file.name.split('-predictions')[0]
        page, geo = prepare(pid)
        pages.append((page, geo))
        print(pid, *(len(col['lines']) for col in geo['columns'].values()),
              *(''.join(r['text'] for r in z['lines'][0]['runs'])
                for z in page['zones'] if z['kind']=='running_header'))
    if '--publish' not in sys.argv:
        return
    registry = json.loads((ROOT/'sources/appendix.json').read_bytes())['pages']
    assert len(pages)==144 and [(p['id'],p['source']['master_sha256']) for p,g in pages] == [
        (s['id'],s['sha256']) for s in registry]
    geometry = ROOT/'pilot/human-review/line-geometry.json'
    data = json.loads(geometry.read_bytes())
    assert not any(p['id'].startswith('supp-') for p in data['pages'])
    if any(any((TRIAL/d).glob('supp-f*')) for d in ('level1-source','level1','generated')):
        raise FileExistsError('Existing supplement drafts')
    checkpoint = json.loads((MODEL/'model.json').read_bytes())['checkpoint']
    files = sorted(p for p in MODEL.rglob(checkpoint+'*') if p.is_file())
    files.extend(sorted(p for p in (MODEL/checkpoint).rglob('*') if p.is_file()))
    assert files
    write_json(dict(model=MODEL.name, mode='styled', files={
        p.relative_to(MODEL).as_posix():hashlib.sha256(p.read_bytes()).hexdigest()
        for p in files}), ROOT/'sources/appendix-ocr-v1.json')
    for page, geo in pages:
        pid = page['id']
        (TRIAL/'level1-source'/f'{pid}.md').write_bytes((WORK/f'{pid}.md').read_bytes())
        write_json(page, TRIAL/'level1'/f'{pid}.json')
        (TRIAL/'generated'/f'{pid}-page.md').write_text(render_page(page))
        data['pages'].append(geo)
    write_json(data, geometry)


if __name__ == '__main__':
    main()
