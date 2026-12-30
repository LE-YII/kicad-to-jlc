"""Read system library silks, fit to KiCad local pad centres. Never import copper."""
import json, math, zipfile, cmath
from pathlib import Path


def library(path):
    with zipfile.ZipFile(path) as z:
        data = z.read(next(n for n in z.namelist() if n.endswith('.elibu'))).decode('utf8')
    result = {}
    group = None
    for line in data.split('\n'):
        if not line.strip(): continue
        head, body = line.split('||', 1)
        kind = json.loads(head)['type']
        v = json.loads(body.strip().removesuffix('|') or 'null')
        if kind == 'DOCHEAD':
            group = []
            if v['docType']=='FOOTPRINT': result[v['uuid']] = group
        elif v and group is not None:
            group.append((kind,v))
    return result


def align(local, official, tolerance=.16):
    if len(local)<2 or len(local)!=len(official): raise ValueError('pad count')
    src = {str(v['num']):complex(v['centerX'],v['centerY'])*.0254 for v in official}
    dst = {p['num']:complex(p['pos'][0],-p['pos'][1]) for p in local}
    if src.keys()!=dst.keys() or '' in dst or len(dst)!=len(local):raise ValueError('pad numbering')
    scores=[]
    for rot in range(4):
        offsets=[dst[n]-src[n]*1j**rot for n in dst]
        centre=sum(offsets)/len(offsets)
        scores.append((max(abs(v-centre)for v in offsets),rot,centre))
    scores.sort(key=lambda x:x[0]);err,r,delta=scores[0]
    if err>tolerance or scores[1][0]<=tolerance:raise ValueError('pad alignment')
    return r,delta,err


def match(f, group):
    pads=[p for p in f['localPads'] if any(l.endswith('.Cu')for l in p['layers'])]
    r,delta,err=align(pads,[v for k,v in group if k=='PAD'])
    def pt(x,y):
        p=complex(x,y)*.0254*1j**r+delta
        return [round(p.real,6),round(-p.imag,6)]
    silk=[]
    for k,v in group:
        if v.get('layerId')!=3 or k in ('ATTR','ACTIVE_LAYER'):continue
        if k!='POLY' or v.get('polyType')!='NORMAL':raise ValueError('unsupported silk primitive')
        p=v['path'];w=round(v['width']*.0254,6)
        if p[0]=='CIRCLE':
            x,y=pt(*p[1:3]);radius=round(p[3]*.0254,6)
            if any(o['shape']=='3' and math.dist(o['center'],[x,y])<.01 for o in silk):continue
            g=dict(shape='3',center=[x,y],start=[x,y],end=[x+radius,y])
        elif len(p)==5 and p[2]=='L':g=dict(shape='0',start=pt(*p[:2]),end=pt(*p[-2:]))
        elif len(p)==6 and p[2]=='ARC' and 0<abs(p[3])<180:
            u=complex(*p[:2]);b=complex(*p[-2:]);theta=math.radians(p[3]);c=(u+b)/2+1j*(b-u)/2/math.tan(theta/2);m=c+(u-c)*cmath.exp(.5j*theta)
            g=dict(shape='2',start=pt(u.real,u.imag),end=pt(b.real,b.imag),arcmid=pt(m.real,m.imag),center=pt(c.real,c.imag))
        else:raise ValueError('unsupported silk path')
        silk.append(dict(g,width=w,layer='F.Silkscreen',filled=False))
    if not silk:raise ValueError('no silk')
    return silk,r,err


def candidates(board, devices, footprints):
    """Return reviewable candidates only. Never infer orientation from the body."""
    index = {}
    for device in devices:
        part = device['otherProperty'].get('Supplier Part')
        if part:
            index.setdefault(part, set()).add(device['footprintUuid'])
    rows = {}
    for f in board['footprints']:
        ref = f['ref']
        if ref in rows:
            raise ValueError('duplicate reference: ' + ref)
        part = f['properties'].get('Supplier Part')
        row = rows[ref] = dict(part=part, action='keep')
        options = index.get(part, set())
        if len(options) != 1:
            row['reason'] = 'missing or ambiguous supplier part'
            continue
        uid = row['footprintUuid'] = next(iter(options))
        if uid not in footprints:
            row['reason'] = 'missing footprint in archive'
            continue
        try:
            shapes, rotation, error = match(f, footprints[uid])
        except ValueError as exc:
            row['reason'] = str(exc)
            continue
        row.update(action='review', rotation=rotation*90, maxErrorMm=error, graphics=shapes)
    return dict(sourceSha256=board['sha256'], components=rows)


def main():
    import argparse
    parser = argparse.ArgumentParser(description='Generate a read-only LCSC silk review plan')
    for name in ('baseline', 'devices', 'archive', 'output'):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    plan = candidates(json.loads(args.baseline.read_text(encoding='utf-8-sig')),
                      json.loads(args.devices.read_text(encoding='utf-8-sig')), library(args.archive))
    with args.output.open('x', encoding='utf8') as out:
        json.dump(plan, out, indent=2, ensure_ascii=False, allow_nan=False)


if __name__ == '__main__':
    main()
