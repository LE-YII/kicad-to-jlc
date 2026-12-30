from pathlib import Path
import json,subprocess,urllib.request,sys,hashlib,math
import os
CONFIG_PATH=Path(os.environ.get('KICAD_JLC_CONFIG','migration.json')).resolve()
CONFIG=json.loads(CONFIG_PATH.read_text(encoding='utf8'))
def configured_path(key):
 p=Path(CONFIG[key]);return p if p.is_absolute() else CONFIG_PATH.parent/p
ROOT=configured_path('output');ROOT.mkdir(parents=True,exist_ok=True)
CLI=CONFIG.get('cli','easyeda')
DATA=json.loads(configured_path('baseline').read_text(encoding='utf8'))
ORIGIN=CONFIG.get('origin_mm',[0,0])
DAEMON=CONFIG.get('daemon','http://127.0.0.1:60832').rstrip('/')
MM=1/.0254
L={'F.Cu':1,'B.Cu':2,'In1.Cu':15,'In2.Cu':16,'F.Silkscreen':3,'B.Silkscreen':4,'F.Mask':5,'B.Mask':6,'F.Paste':7,'B.Paste':8,'F.Fab':9,'B.Fab':10,'Edge.Cuts':11,'F.Courtyard':48,'B.Courtyard':48,'User.Drawings':13,'User.Comments':14}
def point(p,local=False):return [round((p[0]-(0 if local else ORIGIN[0]))*MM,8),round(((0 if local else ORIGIN[1])-p[1])*MM,8)]
def path(points,local=False):
 pts=[point(p,local) for p in points]
 if pts[0]!=pts[-1]:pts.append(pts[0])
 return pts[0]+['L']+[n for p in pts[1:] for n in p]
def save(name,x):
 p=ROOT/(name+'.json');p.write_text(json.dumps(x,ensure_ascii=False,indent=2),encoding='utf8');return p
def state():return json.loads((ROOT/'state.json').read_text(encoding='utf8')) if (ROOT/'state.json').exists() else {}
def window():
 health=json.load(urllib.request.urlopen(DAEMON+'/health'))
 windows=health['windows']
 if len(windows)!=1:raise RuntimeError('Expected one connected EDA window')
 return windows[0]['windowId']
def cli(args,label):
 r=subprocess.run([str(CLI),*args],capture_output=True,encoding='utf8',errors='replace',timeout=165)
 (ROOT/(label+'.stdout.json')).write_text(r.stdout,encoding='utf8')
 (ROOT/(label+'.stderr.txt')).write_text(r.stderr,encoding='utf8')
 if r.returncode:raise RuntimeError(f'{label}: {r.stderr[-1000:]}')
 env=json.loads(r.stdout)
 if env.get('ok') is False:raise RuntimeError(env)
 result=env.get('result',env)
 if result.get('partial'):raise RuntimeError(f'{label}: partial outcome: '+str({k:result[k] for k in ['error','verified','rolledBack','rollbackErrors'] if k in result})+'; see saved response')
 print(label,{k:v for k,v in result.items() if k not in ['source','footprints','components','lines','vias','fills','layers','created']},'created_count',len(result['created']) if isinstance(result.get('created'),list) else 0,flush=True)
 return result
def redraw(kind,payload,label):
 save('input-'+label,payload)
 actions={'create':'project.migration.create','new-board':'pcb.migration.new_board','footprint':'library.migration.footprint','place':'pcb.migration.place','draw':'pcb.migration.draw','inspect':'pcb.migration.inspect'}
 req=urllib.request.Request(DAEMON+'/action',data=json.dumps({'action':actions[kind],'windowId':window(),'payload':payload,'timeoutMs':150000}).encode(),headers={'Content-Type':'application/json'})
 with urllib.request.urlopen(req,timeout=155)as response:env=json.load(response)
 save(label+'.stdout',env)
 result=env.get('result',{})
 if not env.get('ok')or result.get('partial'):raise RuntimeError(label+': action incomplete; inspect saved response before retrying')
 print(label,'created',len(result['created']) if isinstance(result.get('created'),list) else result.get('created'),flush=True)
 return result

def read_action(action,payload,label):
 if action not in ['pcb.migration.inspect','project.migration.source']:raise RuntimeError('Read-only action required')
 req=urllib.request.Request(DAEMON+'/action',data=json.dumps({'action':action,'windowId':window(),'payload':payload,'timeoutMs':120000}).encode(),headers={'Content-Type':'application/json'})
 with urllib.request.urlopen(req,timeout=125) as response:env=json.load(response)
 save(label+'.stdout',env)
 if not env.get('ok'):raise RuntimeError(env)
 return env['result']
def graphics(g,local=False,key=''):
 layer=L.get(g['layer']);sh=g['shape'];width=g['width']*MM
 if layer is None:raise RuntimeError('Unmapped graphics layer: '+g['layer'])
 if sh=='0' and layer not in (1,2,15,16):return [{'kind':'polyline','key':key,'layer':layer,'path':point(g['start'],local)+['L']+point(g['end'],local),'width':width}]
 if sh=='0':return [{'kind':'line','key':key,'layer':layer,'start':point(g['start'],local),'end':point(g['end'],local),'width':width}]
 if sh=='1':
  a,b=g['start'],g['end'];pts=[a,[a[0],b[1]],b,[b[0],a[1]]]
  return [{'kind':'fill' if g['filled'] else 'polyline','key':key,'layer':layer,'paths':[path(pts,local)],'path':path(pts,local),'width':width}]
 if sh=='3':
  c=point(g['center'],local);e=point(g['end'],local);r=math.dist(c,e)
  return [{'kind':'fill' if g['filled'] else 'polyline','key':key,'layer':layer,'paths':[['CIRCLE',*c,r]],'path':['CIRCLE',*c,r],'width':width}]
 if sh=='4':
  return [{'kind':'fill' if g['filled'] else 'polyline','key':key,'layer':layer,'paths':[path(g['poly'],local)],'path':path(g['poly'],local),'width':width}]
 if sh=='text':
  x,y=point(g['pos'],local);return [{'kind':'text','key':key,'layer':layer,'x':x,'y':y,'text':g['text'],'size':g['size'][1]*MM,'width':width,'rotation':g['angle'],'mirror':g['mirror']}]
 if sh=='2':
  a,e,c,m=[point(g[n],local) for n in ['start','end','center','arcmid']]
  start,end,mid=[math.atan2(p[1]-c[1],p[0]-c[0]) for p in [a,e,m]]
  positive=(end-start)%(2*math.pi)
  angle=positive if (mid-start)%(2*math.pi)<positive else positive-2*math.pi
  return [{'kind':'arc','key':key,'layer':layer,'start':a,'end':e,'angle':angle*180/math.pi,'width':width}]
 raise RuntimeError('Unhandled graphics '+sh)
def pad_objects(p,index):
 if any(abs(v)>1e-9 for v in p.get('offset',[0,0])):raise RuntimeError('Offset pads require an explicit adapter')
 copper=[x for x in p['layers'] if x in ['F.Cu','B.Cu']]
 if not copper:
  # The source contains one custom mask-only window; preserve it as a mask fill.
  a=math.radians(p['angle']);out=[]
  for i,pts in enumerate(p['custom']):
   xy=[[p['pos'][0]+math.cos(a)*v[0]+math.sin(a)*v[1],p['pos'][1]-math.sin(a)*v[0]+math.cos(a)*v[1]] for v in pts]
   out.append({'kind':'fill','key':f'mask-{index}-{i}','layer':L[next(x for x in p['layers'] if 'Mask' in x)],'paths':[path(xy,True)],'width':0})
  return out
 x,y=point(p['pos'],True);w,h=[d*MM for d in p['size']]
 if p['shape']=='0':shape=['ELLIPSE',w,h]
 elif p['shape']=='2':shape=['OVAL',w,h]
 elif p['shape'] in ['1','4']:shape=['RECT',w,h,p['roundrect']*MM if p['shape']=='4' else 0]
 elif p['shape']=='6':shape=['POLYGON',[path(poly,True) for poly in p['custom']]]
 else:raise RuntimeError('Unsupported pad '+str(p))
 dx,dy=p['drill'];hole=None;holeAngle=0
 if dx:
  if abs(dx-dy)<1e-6:hole=['ROUND',dx*MM]
  else:hole=['SLOT',min(dx,dy)*MM,max(dx,dy)*MM];holeAngle=90 if dy>dx else 0
 layer=12 if p['attr'] in ['0','3'] else L[copper[0]]
 expansion={'topSolderMask':p['maskMargin']*MM,'bottomSolderMask':p['maskMargin']*MM,'topPasteMask':p['pasteMargin'][0]*MM,'bottomPasteMask':p['pasteMargin'][0]*MM}
 if not any('Paste' in x for x in p['layers']):expansion.update(topPasteMask=-max(w,h),bottomPasteMask=-max(w,h))
 return [{'kind':'pad','key':f'pad-{index}','num':p['num'],'layer':layer,'x':x,'y':y,'rotation':p['angle'],'pad':shape,'hole':hole,'holeRotation':holeAngle,'plated':p['attr']!='3','expansion':expansion}]
def preflight():
 if CONFIG.get('placement','device') not in ('device','footprint'):raise RuntimeError('Invalid placement mode')
 if DATA.get('schema')!=2:raise RuntimeError('Re-extract with schema 2: old baselines omit copper pours')
 if CONFIG.get('board') and hashlib.sha256(configured_path('board').read_bytes()).hexdigest()!=DATA['sha256']:
  raise RuntimeError('KiCad PCB changed; re-extract into a fresh output directory')
 layers=[x for x in DATA['layers'] if x.endswith('.Cu')]
 if set(layers) not in ({'F.Cu','B.Cu'},{'F.Cu','B.Cu','In1.Cu','In2.Cu'}):raise RuntimeError('Unsupported stackup: '+str(layers))
 seen=set()
 for f in DATA['footprints']:
  if not f['ref'] or f['ref'] in seen:raise RuntimeError('Empty or duplicate reference: '+f['ref'])
  seen.add(f['ref']);nets={}
  for pad in f['pads']:
   n=pad['num']
   if (not n and pad['net']) or nets.setdefault(n,pad['net'])!=pad['net']:raise RuntimeError('Ambiguous pad net: '+f['ref']+'.'+n)
 for z in DATA['zones']:
  if any(z['holes']) or len(z['polygons'])!=1:raise RuntimeError('Zone cutouts/multiple contours need manual mapping: '+z['id'])
  if z['keepout'] and z['disallowPads']:raise RuntimeError('Pad keepout unsupported')
  if not z['keepout'] and (z['fillMode']!='0' or not z['net'] or z['priority']!=0):raise RuntimeError('Only named, priority-zero solid pours supported')
 return len(layers)

def plan():
 preflight()
 footprints={};mapping={}
 for f in DATA['footprints']:
  objects=[]
  for i,p in enumerate(f['localPads']):objects+=pad_objects(p,i)
  for i,g in enumerate(f['localGraphics']):objects+=graphics(g,True,f'g-{i}')
  name='K2J_'+hashlib.sha256(json.dumps(objects,sort_keys=True).encode()).hexdigest()[:12]
  footprints[name]={'name':name,'objects':objects};mapping[f['ref']]=name
 save('native-plan',{'footprints':footprints,'mapping':mapping,'sha256':DATA['sha256'],'transform':{'mm_to_mil':MM,'origin_kicad_mm':ORIGIN,'y':'reversed'}})
 print('plan',len(footprints),'unique footprints',sum(len(x['objects']) for x in footprints.values()),'native library primitives')
def parts(s):
 plan=json.loads((ROOT/'native-plan.json').read_text(encoding='utf8'));out=[]
 for f in DATA['footprints']:
  a=s['footprints'][plan['mapping'][f['ref']]];x,y=point(f['pos'])
  out.append({**a,'ref':f['ref'],'padCount':sum(any(l.endswith('.Cu') for l in p['layers']) for p in f['pads']),'value':f['value'],'uniqueId':f['uuid'],'layer':L[f['layer']],'x':x,'y':y,'rotation':f['angle'],'locked':f['locked'],'properties':{**f['properties'],'SourceFootprint':f['footprint']},'nets':{p['num']:p['net'] for p in f['pads'] if p['num']}})
 return out
def board_objects():
 objects=[]
 # Rebuild a single true-arc board outline from the measured Edge.Cuts chain.
 edges=[g for g in DATA['drawings'] if g['layer']=='Edge.Cuts'];remaining=edges[:];g=remaining.pop(0);start=g['start'];current=g['end']
 outline=point(start)
 def append_edge(g,reverse=False):
  obj=graphics(g,False)[0];end=point(g['start'] if reverse else g['end'])
  if obj['kind']=='arc':outline.extend(['ARC',-obj['angle'] if reverse else obj['angle'],*end])
  else:outline.extend(['L',*end])
 append_edge(g)
 while remaining:
  options=[(math.dist(current,e[k]),i,k) for i,e in enumerate(remaining) for k in ['start','end']]
  dist,i,k=min(options)
  if dist>.002:raise RuntimeError('Open source board outline: '+str(dist))
  g=remaining.pop(i);rev=k=='end';append_edge(g,rev);current=g['start'] if rev else g['end']
 if math.dist(current,start)>.002:raise RuntimeError('Source outline did not close')
 objects.append({'kind':'polyline','key':'board-outline','layer':11,'path':outline,'width':.05*MM,'locked':True})
 for i,g in enumerate(DATA['drawings']):
  if g['layer']!='Edge.Cuts':objects+=graphics(g,False,f'board-drawing-{i}')
 for t in DATA['tracks']:
  if t['type']!='PCB_TRACK':raise RuntimeError('Unhandled curved track '+t['type'])
  objects.append({'kind':'line','key':t['id'],'net':t['net'],'layer':L[t['layer']],'start':point(t['start']),'end':point(t['end']),'width':t['width']*MM})
 for v in DATA['vias']:
  if v['top']!='F.Cu' or v['bottom']!='B.Cu':raise RuntimeError('Blind via requires explicit mapping')
  x,y=point(v['pos']);objects.append({'kind':'via','key':v['id'],'net':v['net'],'x':x,'y':y,'drill':v['drill']*MM,'diameter':v['diameter']*MM})
 for z in DATA['zones']:
  if z['keepout']:
   rules=[]
   if z['disallowTracks']:rules.append(5)
   # SDK runtime enum is 3 (omitted from its .d.ts); this host does not persist
   # a separate VIA prohibition. Final verification reports that limitation.
   if z['disallowVias']:rules.append(3)
   if z['disallowCopper']:rules.extend([6,7,8])
   for layer in z['layers']:objects.append({'kind':'region','key':z['id']+'-'+layer,'layer':L[layer],'paths':[path(p) for p in z['polygons']],'rules':rules,'name':'source-keepout-'+z['id'][:8]})
  else:
   for layer in z['layers']:
    objects.append(dict(kind='pour',key=z['id']+'-'+layer,layer=L[layer],net=z['net'],paths=[path(z['polygons'][0])],name='K2J_'+z['id'][:8]+'_'+layer,order=1+sum(o['kind']=='pour' for o in objects)))
 # Handle rectangular and rounded non-electrical paste-only aperture pads.
 # Keep their original geometry as native paste-layer fills, not copper pads.
 for f in DATA['footprints']:
  for i,p in enumerate(f['pads']):
   if not any('Paste' in l for l in p['layers']) or any(l in ['F.Cu','B.Cu'] for l in p['layers']):continue
   if p['shape'] not in ('1','4'):raise RuntimeError('Unhandled paste aperture shape')
   cx,cy=point(p['pos']);w,h=[v*MM for v in p['size']];r=p['roundrect']*MM;a=math.radians(p['angle'])
   def q(x,y):return [round(cx+math.cos(a)*x-math.sin(a)*y,8),round(cy+math.sin(a)*x+math.cos(a)*y,8)]
   if p['shape']=='1':
    aperture=q(-w/2,-h/2)+['L']+q(w/2,-h/2)+q(w/2,h/2)+q(-w/2,h/2)+q(-w/2,-h/2)
   else:aperture=q(-w/2+r,-h/2)+['L']+q(w/2-r,-h/2)+['ARC',90]+q(w/2,-h/2+r)+['L']+q(w/2,h/2-r)+['ARC',90]+q(w/2-r,h/2)+['L']+q(-w/2+r,h/2)+['ARC',90]+q(-w/2,h/2-r)+['L']+q(-w/2,-h/2+r)+['ARC',90]+q(-w/2+r,-h/2)
   objects.append({'kind':'fill','key':f'paste-aperture-{f["ref"]}-{i}','layer':L[next(l for l in p['layers'] if 'Paste' in l)],'paths':[aperture],'width':0})
 return objects
def geometry_key(objects):
 # Legacy plans encoded silk strokes as lines; compare their actual drawing semantics.
 normalized=[]
 for o in objects:
  o=dict(o)
  if o['kind']=='line' and o['layer'] not in (1,2,15,16):
   o.update(kind='polyline',path=o.pop('start')+['L']+o.pop('end'))
  normalized.append(o)
 return json.dumps(normalized,sort_keys=True)

def reuse_verified(previous,s):
 if s.get('placedBatches') or s.get('drawnBatches'):raise RuntimeError('Cannot alter bindings after placement')
 read=lambda path:json.loads(path.read_text(encoding='utf8'))
 old=read(previous/'native-plan.json')['footprints'];ids=read(previous/'state.json')['footprints']
 cache={geometry_key(old[k]['objects']):v for k,v in ids.items() if k in old and v.get('uuid') and v.get('libraryUuid')}
 matches={}
 for name,f in read(ROOT/'native-plan.json')['footprints'].items():
  key=geometry_key(f['objects'])
  if key in cache and name not in s.get('footprints',{}):matches[name]=cache[key]
 s.setdefault('footprints',{}).update(matches);save('state',s)
 print('Reused local bindings:',len(matches),'(not a live library verification)')

def batch(kind,s,items,count,idx):
 target={'projectUuid':s['projectUuid'],'documentUuid':s['documentUuid']}
 label=f'{kind}-{idx:02}'
 pending=ROOT/(label+'.pending')
 if pending.exists() or (ROOT/(label+'.stdout.json')).exists():raise RuntimeError('Prior batch attempt: inspect before retrying '+label)
 if not s.get('placedBatches') and not s.get('drawnBatches'):
  info=read_action('pcb.migration.inspect',target,'prewrite')
  if info.get('migrationSchema')!=2 or info.get('copperLayers')!=count:raise RuntimeError('Connector schema or copper layer count mismatch')
  if any(info.get(k) for k in ['components','lines','vias','fills','pours']):raise RuntimeError('Target must be empty')
 pending.touch(exist_ok=False)
 key='parts' if kind=='place' else 'objects'
 result=redraw(kind,{**target,key:items,'placement':CONFIG.get('placement','device'),'copperLayers':count},label)
 if len(result.get('created',[]))!=len(items):raise RuntimeError('Partial batch: '+label)
 s.setdefault('placedBatches' if kind=='place' else 'drawnBatches',[]).append(idx)
 save('state',s);pending.unlink()

def main():
 mode=sys.argv[1]
 if mode!='inspect':
  count=preflight()
  fingerprint=hashlib.sha256(json.dumps([DATA,ORIGIN,CONFIG.get('placement','device'),2],sort_keys=True).encode()).hexdigest()
  stamp=ROOT/'source-lock.json'
  if stamp.exists():
   if json.loads(stamp.read_text(encoding='utf8'))['fingerprint']!=fingerprint:raise RuntimeError('Source/config changed; choose fresh output')
  elif state():raise RuntimeError('Unversioned state: inspect only; choose a fresh output')
  elif mode!='plan':raise RuntimeError('Run plan first')
  if mode=='plan':
   objects=board_objects();plan();save('board-objects',objects)
   save('source-lock',dict(fingerprint=fingerprint,sha256=DATA['sha256']))
   save('conversion',dict(source=DATA['sourceName'],sha256=DATA['sha256'],kicad=DATA['kicadVersion'],layers={x:L[x] for x in DATA['layers'] if x.endswith('.Cu')},zones=DATA['zones'],counts={k:sum(o['kind']==k for o in objects) for k in sorted(set(o['kind']for o in objects))},manual=['DRC rules and pour clearance/thermals','schematic not transferred','silkscreen and designators','BOM and 3D binding','rebuild pours and verify connectivity']))
   return
 s=state()
 if mode=='reuse-verified':return reuse_verified(Path(sys.argv[2]),s)
 if mode=='verify':
  from readback import compare
  result=read_action('pcb.migration.inspect',{'projectUuid':s['projectUuid'],'documentUuid':s['documentUuid']},'readback')
  errors=compare(DATA,result,L,point,MM)
  save('verification',dict(sha256=DATA['sha256'],errors=errors,documentUuid=s['documentUuid']))
  if errors:raise RuntimeError('Readback mismatch: '+str(errors[:5]))
  print('Passed: references, UUIDs, sides, pad locations/nets, via count, copper layer count and pour nets. Not a DRC.')
  return
 if mode=='init':
  if s.get('projectUuid'):raise RuntimeError('Project already created')
  r=redraw('create',{'friendlyName':CONFIG['project_name'],'teamUuid':CONFIG.get('team','default'),'internalName':CONFIG.get('internal_name') or 'k2j-'+DATA['sha256'][:16]},'create-project')
  s['projectUuid']=r['uuid'];save('state',s)
  return
 if mode=='footprint':
  if int(sys.argv[2])<0:raise RuntimeError('Invalid footprint index')
  p=json.loads((ROOT/'native-plan.json').read_text(encoding='utf8'))
  idx=int(sys.argv[2]);name=list(p['footprints'])[idx]
  if name in s.get('footprints',{}):raise RuntimeError('Footprint already completed')
  r=redraw('footprint',p['footprints'][name],f'footprint-{idx:02}')
  s.setdefault('footprints',{})[name]={'uuid':r['uuid'],'libraryUuid':r['libraryUuid'],'documentUuid':r['documentUuid']};save('state',s)
  return
 if mode=='new-board':
  if s.get('documentUuid'):raise RuntimeError('PCB already exists')
  r=redraw('new-board',{'projectUuid':s['projectUuid']},'new-board');s['documentUuid']=r['pcbUuid'];save('state',s);return
 if mode=='inspect':
  label=sys.argv[2] if len(sys.argv)>2 else 'inspect'
  result=read_action('pcb.migration.inspect',{'projectUuid':s['projectUuid'],'documentUuid':s['documentUuid']},label)
  print(label,{k:len(v) for k,v in result.items() if isinstance(v,list)},flush=True);return
 if mode=='place':
  idx=int(sys.argv[2]);selected=parts(s)[idx*10:(idx+1)*10]
  if idx<0 or not selected:raise RuntimeError('Invalid placement batch')
  if idx in s.get('placedBatches',[]):raise RuntimeError('Already placed')
  batch('place',s,selected,count,idx);return
 if mode=='draw':
  if set(s.get('placedBatches',[]))!=set(range(math.ceil(len(DATA['footprints'])/10))):raise RuntimeError('Finish placing components first')
  idx=int(sys.argv[2]);objects=board_objects();selected=objects[idx*75:(idx+1)*75]
  if idx<0 or not selected:raise RuntimeError('No objects')
  if idx in s.get('drawnBatches',[]):raise RuntimeError('Already drawn')
  batch('draw',s,selected,count,idx);return
 if mode=='draw-plan':
  objects=board_objects();save('board-objects',objects);print('objects',len(objects),'batches',math.ceil(len(objects)/75));return
 raise RuntimeError(mode)
if __name__=='__main__':main()
