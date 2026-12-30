from pathlib import Path
import json, hashlib, collections
import pcbnew as k

import argparse
parser=argparse.ArgumentParser(description='Extract KiCad PCB geometry; include zone definitions without cached fills.')
parser.add_argument('board',type=Path)
parser.add_argument('--out',type=Path,default=Path('work/kicad-baseline.json'))
args=parser.parse_args()
src=args.board.resolve();args.out.parent.mkdir(parents=True,exist_ok=True)
b=k.LoadBoard(str(src))
def xy(p): return [p.x/1e6,p.y/1e6]
def shape(g):
 if not hasattr(g,'GetShape'):
  return {'shape':'text','layer':b.GetLayerName(g.GetLayer()),'text':g.GetText(),'pos':xy(g.GetPosition()),'size':xy(g.GetTextSize()),'angle':g.GetTextAngle().AsDegrees(),'width':g.GetTextThickness()/1e6,'mirror':g.IsMirrored()}
 sh=g.GetShape()
 d={'shape':str(sh),'layer':b.GetLayerName(g.GetLayer()),'width':g.GetWidth()/1e6,'start':xy(g.GetStart()),'end':xy(g.GetEnd()),'filled':g.IsSolidFill()}
 if sh in [k.SHAPE_T_CIRCLE,k.SHAPE_T_ARC]:d['center']=xy(g.GetCenter())
 if sh==k.SHAPE_T_ARC:d['arcmid']=xy(g.GetArcMid())
 if sh==k.SHAPE_T_POLY:
  ps=g.GetPolyShape();d['poly']=[]
  if ps.OutlineCount()!=1 or ps.HoleCount(0):raise RuntimeError('Unsupported polygon contours/holes')
  if ps.OutlineCount():
   c=ps.COutline(0);d['poly']=[xy(c.CPoint(i)) for i in range(c.PointCount())]
 return d
def pad(p):
 custom=[]
 if p.GetShape()==k.PAD_SHAPE_CUSTOM:
  ps=p.GetCustomShapeAsPolygon()
  if ps.OutlineCount()!=1 or ps.HoleCount(0):raise RuntimeError('Unsupported custom pad contours/holes')
  for i in range(ps.OutlineCount()):
   c=ps.COutline(i);custom.append([xy(c.CPoint(j)) for j in range(c.PointCount())])
 return {'custom':custom,'id':str(p.m_Uuid.AsString()),'num':p.GetNumber(),'net':p.GetNetname(),'pos':xy(p.GetPosition()),'size':xy(p.GetSize()),'angle':p.GetOrientationDegrees(),
 'shape':str(p.GetShape()),'roundrect':p.GetRoundRectCornerRadius()/1e6,'drill':xy(p.GetDrillSize()),'drillShape':str(p.GetDrillShape()),'attr':str(p.GetAttribute()),'offset':xy(p.GetOffset()),
 'layers':[b.GetLayerName(l) for l in p.GetLayerSet().Seq()], 'maskMargin':p.GetSolderMaskExpansion(k.F_Mask)/1e6,'pasteMargin':xy(p.GetSolderPasteMargin(k.F_Paste)),'pasteRatio':p.GetLocalSolderPasteMarginRatio()}

footprints=[]
for f in b.GetFootprints():
 print('extract',f.GetReference(),flush=True)
 canonical=k.FOOTPRINT(f)
 canonical.SetPosition(k.VECTOR2I(0,0))
 if canonical.GetLayer()==k.B_Cu:canonical.Flip(k.VECTOR2I(0,0),False)
 canonical.SetOrientationDegrees(0)
 footprints.append({'ref':f.GetReference(),'value':f.GetValue(),'uuid':f.m_Uuid.AsString(),'footprint':f.GetFPID().GetLibItemName(),'pos':xy(f.GetPosition()),'angle':f.GetOrientationDegrees(),'layer':b.GetLayerName(f.GetLayer()),'locked':f.IsLocked(),
  'pads':[pad(p) for p in f.Pads()],'localPads':[pad(p) for p in canonical.Pads()],
  'graphics':[shape(g) for g in f.GraphicalItems() if hasattr(g,'GetShape')],
  'localGraphics':[shape(g) for g in canonical.GraphicalItems() if hasattr(g,'GetShape')],
  'properties':{x.GetName():x.GetText() for x in f.GetFields()}})
tracks=[];vias=[]
for t in b.GetTracks():
 if isinstance(t,k.PCB_VIA):
  vias.append({'id':t.m_Uuid.AsString(),'pos':xy(t.GetPosition()),'diameter':t.GetWidth(k.F_Cu)/1e6,'drill':t.GetDrillValue()/1e6,'net':t.GetNetname(),'top':b.GetLayerName(t.TopLayer()),'bottom':b.GetLayerName(t.BottomLayer())})
 else:tracks.append({'id':t.m_Uuid.AsString(),'start':xy(t.GetStart()),'end':xy(t.GetEnd()),'width':t.GetWidth()/1e6,'net':t.GetNetname(),'layer':b.GetLayerName(t.GetLayer()),'type':t.GetClass()})
zones=[]
for z in b.Zones():

 ps=z.Outline(); polys=[]
 for i in range(ps.OutlineCount()):
  c=ps.COutline(i); polys.append([[p.x/1e6,p.y/1e6] for p in [c.CPoint(j) for j in range(c.PointCount())]])
 zones.append({'id':z.m_Uuid.AsString(),'net':z.GetNetname(),'layers':[b.GetLayerName(l) for l in z.GetLayerSet().Seq()],'keepout':z.GetIsRuleArea(),'polygons':polys,'priority':z.GetAssignedPriority(),'holes':[[[xy(ps.CHole(i,h).CPoint(j)) for j in range(ps.CHole(i,h).PointCount())] for h in range(ps.HoleCount(i))] for i in range(ps.OutlineCount())],'fillMode':str(z.GetFillMode()),'clearance':z.GetLocalClearance()/1e6,'minThickness':z.GetMinThickness()/1e6,
  'hatchThickness':z.GetHatchThickness()/1e6,'hatchGap':z.GetHatchGap()/1e6,'hatchAngle':z.GetHatchOrientation().AsDegrees(),
  'padConnection':str(z.GetPadConnection()),'thermalGap':z.GetThermalReliefGap()/1e6,'thermalSpoke':z.GetThermalReliefSpokeWidth()/1e6,
  'disallowTracks':z.GetDoNotAllowTracks(),'disallowVias':z.GetDoNotAllowVias(),'disallowPads':z.GetDoNotAllowPads(),'disallowCopper':z.GetDoNotAllowZoneFills()})
data={'schema':2,'kicadVersion':k.GetBuildVersion(),'sourceName':src.name,'sha256':hashlib.sha256(src.read_bytes()).hexdigest(),'unit':'mm','axis':'KiCad y-down','layers':[b.GetLayerName(l) for l in b.GetEnabledLayers().Seq()],
 'footprints':footprints,'tracks':tracks,'vias':vias,'zones':zones,'drawings':[shape(g) for g in b.GetDrawings()]}
args.out.write_text(json.dumps(data,ensure_ascii=False,indent=2,default=str),encoding='utf8')
print(json.dumps({'footprints':len(footprints),'pads':sum(len(f['pads']) for f in footprints),'tracks':len(tracks),'vias':len(vias),'zones':len(zones),'padShapes':dict(collections.Counter(p['shape'] for f in footprints for p in f['pads'])),'padAttrs':dict(collections.Counter(p['attr'] for f in footprints for p in f['pads'])),'graphics':dict(collections.Counter(p['shape'] for f in footprints for p in f['graphics'])),'drawings':data['drawings']},ensure_ascii=False,indent=2))
