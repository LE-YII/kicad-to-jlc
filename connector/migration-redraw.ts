/// <reference types="@jlceda/pro-api-types" />
type ActionResult={result?:Record<string,any>};
type P = Record<string, any>;
let libraryTail:Promise<any>=Promise.resolve();let libraryFinished=0;
const libraryCache=new Map<string,any>();
function libraryQuery<T>(key:string,fn:()=>Promise<T>):Promise<T>{
 const job=libraryTail.then(async()=>{
  if(libraryCache.has(key))return libraryCache.get(key);
  const delay=Math.max(0,6000-(Date.now()-libraryFinished));
  if(delay)await new Promise(resolve=>setTimeout(resolve,delay));
  try{const value=await fn();if(value)libraryCache.set(key,value);return value;}
  finally{libraryFinished=Date.now();}
 });
 libraryTail=job.catch(()=>undefined);return job;
}

function str(p:P,k:string) {if(typeof p[k]!=='string'||!p[k].trim())throw Error(`${k} required`);return p[k] as string;}
function arr(p:P,k:string):any[]{if(!Array.isArray(p[k]))throw Error(`${k} array required`);return p[k];}
async function identity(p:P){
 const project=await eda.dmt_Project.getCurrentProjectInfo();
 const doc=await eda.dmt_SelectControl.getCurrentDocumentInfo();
 if(project?.uuid!==str(p,'projectUuid')||doc?.uuid!==str(p,'documentUuid'))throw Error('Project/document identity mismatch');
}
function polygon(paths:any){const p=eda.pcb_MathPolygon.createComplexPolygon(paths);if(!p)throw Error('Invalid polygon');return p as unknown as IPCB_Polygon;}
function id(o:any):string {if(!o)throw Error('Native create returned no object');return o.getState_PrimitiveId();}
export function compatiblePadShape(shape:any){
 if(shape?.[0]==='POLYGON'&&Array.isArray(shape[1])&&shape[1].length===1&&Array.isArray(shape[1][0]))return [shape[0],shape[1][0]];
 if(shape?.[0]==='RECT')return ['RECT',shape[1],shape[2],200*shape[3]/Math.min(shape[1],shape[2])];
 return shape;
}
export function patchFootprintPads(source:string,objects:P[],made:P[]){
 const byId=new Map(made.filter(m=>objects.some(o=>o.kind==='pad'&&o.key===m.key)).map(m=>[m.id,objects.find(o=>o.key===m.key)!]));
 return source.split('\n').map(line=>{
  if(!line)return line;const [head,body]=line.split('||');const h=JSON.parse(head);const o=byId.get(h.id);
  if(h.type!=='PAD'||!o)return line;
  const v=JSON.parse(body.replace(/\|$/,''));
  if(o.pad[0]==='POLYGON'){
   const ring=compatiblePadShape(o.pad)[1];if(Array.isArray(ring[0]))throw Error('Multi-ring pad not supported by this host');
   const points=ring.filter((n:any)=>typeof n==='number');const a=o.rotation*Math.PI/180;const path:any[]=[];
   for(let i=0;i<points.length;i+=2){path.push(o.x+Math.cos(a)*points[i]-Math.sin(a)*points[i+1],o.y+Math.sin(a)*points[i]+Math.cos(a)*points[i+1]);if(i===0)path.push('L');}
   v.defaultPad={padType:'POLYGON',path};
  }else if(o.pad[0]==='RECT')v.defaultPad.radius=compatiblePadShape(o.pad)[3];
  return head+'||'+JSON.stringify(v)+(body.endsWith('|')?'|':'');
 }).join('\n');
}

export async function createNativeProject(p:P):Promise<ActionResult>{
 const friendlyName=str(p,'friendlyName'),teamUuid=p.teamUuid==='default'?undefined:str(p,'teamUuid');
 const uuid=await eda.dmt_Project.createProject(friendlyName,p.internalName||'kicad-native-rebuild',teamUuid,undefined,'Rebuilt from measured KiCad geometry via typed native drawing APIs.');
 if(!uuid)throw Error('No project UUID returned');
 return {result:{uuid,friendlyName,created:true}};
}
export async function newNativeBoard(p:P):Promise<ActionResult>{
 const project=await eda.dmt_Project.getCurrentProjectInfo();
 if(project?.uuid!==str(p,'projectUuid'))throw Error('Project identity mismatch');
 const boards=await eda.dmt_Board.getAllBoardsInfo();
 if(boards.length)throw Error('Only empty new projects are accepted');
 const boardName=await eda.dmt_Board.createBoard();
 if(!boardName)throw Error('Board creation returned no name');
 const pcbUuid=await eda.dmt_Pcb.createPcb(boardName);
 if(!pcbUuid)return {result:{partial:true,boardName,error:'PCB creation returned no UUID'}};
 return {result:{boardName,pcbUuid}};
}

async function drawOne(o:P):Promise<string>{
 switch(o.kind){
  case 'pad':return id(await eda.pcb_PrimitivePad.create(o.layer,o.num,o.x,o.y,o.rotation,compatiblePadShape(o.pad),o.net||'',o.hole||null,o.holeOffsetX||0,o.holeOffsetY||0,o.holeRotation||0,o.plated,0,undefined,o.expansion||null,undefined,false));
  case 'line':return id(await eda.pcb_PrimitiveLine.create(o.net||'',o.layer,...o.start as [number,number],...o.end as [number,number],o.width,false));
  case 'pour':return id(await eda.pcb_PrimitivePour.create(o.net,o.layer,polygon(o.paths),'solid' as EPCB_PrimitivePourFillMethod,false,o.name,o.order,0.2,false));
  case 'via':return id(await eda.pcb_PrimitiveVia.create(o.net,o.x,o.y,o.drill,o.diameter,undefined,null,null,false));
  case 'polyline':return id(await eda.pcb_PrimitivePolyline.create(o.net||'',o.layer,eda.pcb_MathPolygon.createPolygon(o.path)!,o.width,o.locked||false));
  case 'arc':return id(await eda.pcb_PrimitiveArc.create(o.net||'',o.layer,...o.start as [number,number],...o.end as [number,number],o.angle,o.width,undefined,o.locked||false));
  case 'fill':return id(await eda.pcb_PrimitiveFill.create(o.layer,polygon(o.paths),o.net||'',0 as EPCB_PrimitiveFillMode,o.width||0,o.locked||false));
  case 'region':return id(await eda.pcb_PrimitiveRegion.create(o.layer,polygon(o.paths),o.rules,o.name,0,false));
  case 'text':return id(await eda.pcb_PrimitiveString.create(o.layer,o.x,o.y,o.text,'default',o.size,o.width,5 as EPCB_PrimitiveStringAlignMode,o.rotation||0,false,0,o.mirror||false,false));
  default:throw Error(`Unsupported primitive kind ${o.kind}`);
 }
}

/** Create a new personal footprint, draw its primitives, and persist native source. */
export async function redrawFootprint(p:P):Promise<ActionResult>{
 const name=str(p,'name');if(!/^K2J_[a-f0-9]{12}$/.test(name))throw Error('Expected a geometry-hash footprint name');
 const objects=arr(p,'objects');if(objects.length>300)throw Error('Footprint batch limit 300');
 const libraryUuid=await eda.lib_LibrariesList.getPersonalLibraryUuid();if(!libraryUuid)throw Error('Personal library unavailable');
 const found=await libraryQuery('footprint:'+libraryUuid+':'+name,()=>eda.lib_Footprint.search(name,libraryUuid,undefined,100,1));
 const exact=found.filter(f=>f.name===name);
 if(p.resumeUuid||p.repairUuid){if(exact.length!==1||exact[0].uuid!==(p.resumeUuid||p.repairUuid))throw Error('Resume/repair UUID must match the unique named footprint');}
 else if(exact.length)throw Error('Footprint already exists; inspect it before retrying');
 const uuid=p.resumeUuid||p.repairUuid||await eda.lib_Footprint.create(libraryUuid,name,undefined,'Geometry reconstructed from the KiCad PCB; original dimensions preserved.');
 if(!uuid)throw Error('Footprint creation returned no UUID');
 const tab=await eda.lib_Footprint.openInEditor(uuid,libraryUuid);if(!tab)throw Error(`Created footprint ${uuid} but editor open failed`);
 const doc=await eda.dmt_SelectControl.getCurrentDocumentInfo();
 if(p.resumeUuid){
  const groups=await Promise.all([eda.pcb_PrimitivePad.getAll(),eda.pcb_PrimitiveLine.getAll(),eda.pcb_PrimitiveFill.getAll(),eda.pcb_PrimitiveArc.getAll(),eda.pcb_PrimitivePolyline.getAll(),eda.pcb_PrimitiveRegion.getAll()]);
  if(groups.some(g=>g.length))throw Error('Only an empty task-created footprint can resume');
  // This host includes the default hidden Footprint attribute in String.getAll().
  const source=await eda.sys_FileManager.getDocumentSource();
  if(!source)throw Error('Resume footprint source unreadable');
  for(const line of source.split('\n').filter(Boolean)){
   const [head,body]=line.split('||');const type=JSON.parse(head).type;
   if(type==='TEXT'||type==='STRING')throw Error('Resume footprint contains text geometry');
   if(type==='ATTR'){const a=JSON.parse(body.replace(/\|$/,''));if(a.key!=='Footprint'||a.value!==name||a.keyVisible||a.valueVisible)throw Error('Resume footprint has non-default attributes');}
  }
 }
 const made:any[]=[];
 try{
  if(p.repairUuid){
   const pads=await eda.pcb_PrimitivePad.getAll();
   for(const o of objects.filter(o=>o.kind==='pad')){const q=pads.find(q=>String(q.getState_PadNumber())===o.num&&Math.abs(q.getState_X()-o.x)<.001&&Math.abs(q.getState_Y()-o.y)<.001);if(!q)throw Error('Repair pad geometry mismatch');made.push({key:o.key,id:q.getState_PrimitiveId()});}
  }else for(const o of objects)made.push({key:o.key,id:await drawOne(o.kind==='pad'&&o.pad[0]==='POLYGON'?{...o,pad:['RECT',.01,.01,0]}:o)});
  let source=await eda.sys_FileManager.getDocumentSource();if(!source)throw Error('Native footprint source unreadable');
  const patched=patchFootprintPads(source,objects,made);
  if(patched!==source){if(!await eda.sys_FileManager.setDocumentSource(patched))throw Error('Native pad-source adapter failed');source=await eda.sys_FileManager.getDocumentSource();if(!source)throw Error('Adapted pad source unreadable');}
  const updated=await eda.lib_Footprint.updateDocumentSource(uuid,libraryUuid,source);
  if(updated!==true)throw Error('Footprint source persistence failed');
  await eda.pcb_Document.save();
  return {result:{uuid,libraryUuid,name,documentUuid:doc?.uuid,created:made,source,persisted:true}};
 }catch(e){return {result:{partial:true,uuid,libraryUuid,name,documentUuid:doc?.uuid,created:made,error:String(e)}};}
}

async function checkStack(p:P){
 await identity(p);
 if(p.copperLayers!==await eda.pcb_Layer.getTheNumberOfCopperLayers())throw Error('Set PCB copper layer count to match KiCad before writing');
}
export async function placeNative(p:P):Promise<ActionResult>{
 await checkStack(p);const parts=arr(p,'parts');if(parts.length>20)throw Error('Placement batch limit 20');
 const made:any[]=[];const existing=await eda.pcb_PrimitiveComponent.getAll();
 try{for(const o of parts){
  if(existing.some(c=>c.getState_UniqueId()===o.uniqueId))throw Error(`Component ${o.ref} already exists; read before retry`);
  const comp=await (async()=>{
  if(p.placement==='footprint'){
   const fp=await eda.lib_Footprint.get(o.uuid,o.libraryUuid);
   if(!fp||fp.uuid!==o.uuid)throw Error('Footprint unavailable: '+o.ref);
   await identity(p);
   return eda.pcb_PrimitiveComponent.create(fp,o.layer,o.x,o.y,o.rotation,o.locked||false);
  }
  // The installed 0.2.53 API does not initialize componentData for FOOTPRINT refs.
  // Use a native personal Device associated with the exact task-created footprint.
  const deviceName='K2JD_'+o.uuid;
  const matches=(await libraryQuery('device-search:'+o.libraryUuid+':'+deviceName,()=>eda.lib_Device.search(deviceName,o.libraryUuid,undefined,undefined,100,1))).filter(d=>d.name===deviceName);
  if(matches.length>1)throw Error('Duplicate migration device');
  let deviceUuid:string|undefined=matches[0]?.uuid;
  if(!deviceUuid)deviceUuid=await eda.lib_Device.create(o.libraryUuid,deviceName,undefined,{symbolType:2 as ELIB_SymbolType,footprint:{uuid:o.uuid,libraryUuid:o.libraryUuid}},'PCB-only geometry wrapper for the measured KiCad source footprint.');
  if(!deviceUuid)throw Error('Native Device creation returned no UUID');
  const device=await libraryQuery('device:'+o.libraryUuid+':'+deviceUuid,()=>eda.lib_Device.get(deviceUuid!,o.libraryUuid));
  if(device?.association?.footprint?.uuid!==o.uuid)throw Error('Device footprint association mismatch');
  await identity(p);
  return eda.pcb_PrimitiveComponent.create({libraryUuid:o.libraryUuid,uuid:deviceUuid},o.layer,o.x,o.y,o.rotation,o.locked||false);
  })();
  const pid=id(comp);made.push({key:o.ref,id:pid});
  const props=o.properties||{};
  const supplier=props['Supplier Part']?{supplierId:props['Supplier Part'],supplier:props.Supplier,manufacturer:props.Manufacturer,manufacturerId:props['Manufacturer Part']}:{};
  if(!await eda.pcb_PrimitiveComponent.modify(pid,{designator:o.ref,name:o.value,uniqueId:o.uniqueId,...supplier,otherProperty:props}))throw Error('Component metadata failed: '+o.ref);
  const pads=await eda.pcb_PrimitiveComponent.getAllPinsByPrimitiveId(pid);if(!pads)throw Error('Component pads unavailable');
  for(const pad of pads){const num=String(pad.getState_PadNumber());const net=o.nets[num]||'';await eda.pcb_PrimitivePad.modify(pad.getState_PrimitiveId(),{net});}
  const check=await eda.pcb_PrimitiveComponent.getAllPinsByPrimitiveId(pid);
  if(!check||check.length!==o.padCount||check.some(q=>(q.getState_Net()||'')!==(o.nets[String(q.getState_PadNumber())]||'')))throw Error('Pad count/net mismatch: '+o.ref);
 }
 const ids=new Set(made.map(x=>x.id));
 for(const attr of await eda.pcb_PrimitiveAttribute.getAll()){
  if(ids.has(attr.getState_ParentPrimitiveId())&&(attr.getState_ValueVisible()||attr.getState_KeyVisible()))await eda.pcb_PrimitiveAttribute.modify(attr.getState_PrimitiveId(),{keyVisible:false,valueVisible:false});
 }
 return {result:{created:made}};}catch(e){return {result:{partial:true,created:made,error:String(e)}};}
}

export async function drawNative(p:P):Promise<ActionResult>{
 await checkStack(p);const objects=arr(p,'objects');
 if(objects.length>100)throw Error('Drawing batch limit 100');
 const made:any[]=[];try{for(const o of objects)made.push({key:o.key,id:await drawOne(o)});return {result:{created:made}};}
 catch(e){return {result:{partial:true,created:made,error:String(e)}};}
}

export async function inspectNative(p:P):Promise<ActionResult>{
 await identity(p);const components=[];
 for(const c of await eda.pcb_PrimitiveComponent.getAll()){
  const pads=await eda.pcb_PrimitiveComponent.getAllPinsByPrimitiveId(c.getState_PrimitiveId());
  components.push({id:c.getState_PrimitiveId(),ref:c.getState_Designator(),uniqueId:c.getState_UniqueId(),x:c.getState_X(),y:c.getState_Y(),rotation:c.getState_Rotation(),layer:c.getState_Layer(),pads:(pads||[]).map(q=>({id:q.getState_PrimitiveId(),num:q.getState_PadNumber(),net:q.getState_Net(),x:q.getState_X(),y:q.getState_Y(),rotation:q.getState_Rotation(),pad:q.getState_Pad(),hole:q.getState_Hole(),plated:q.getState_Metallization()}))});
 }
 const lines=(await eda.pcb_PrimitiveLine.getAll()).map(q=>({id:q.getState_PrimitiveId(),layer:q.getState_Layer(),net:q.getState_Net(),start:[q.getState_StartX(),q.getState_StartY()],end:[q.getState_EndX(),q.getState_EndY()],width:q.getState_LineWidth()}));
 const vias=(await eda.pcb_PrimitiveVia.getAll()).map(q=>({id:q.getState_PrimitiveId(),net:q.getState_Net(),x:q.getState_X(),y:q.getState_Y(),drill:q.getState_HoleDiameter(),diameter:q.getState_Diameter()}));
 const fills=(await eda.pcb_PrimitiveFill.getAll()).map(q=>({id:q.getState_PrimitiveId(),layer:q.getState_Layer(),net:q.getState_Net(),paths:q.getState_ComplexPolygon().getSource()}));
 const pours=(await eda.pcb_PrimitivePour.getAll()).map(q=>({layer:q.getState_Layer(),net:q.getState_Net()}));
 return {result:{migrationSchema:2,components,lines,vias,fills,pours,copperLayers:await eda.pcb_Layer.getTheNumberOfCopperLayers(),layers:await eda.pcb_Layer.getAllLayers()}};
}

export async function readSource(p: P): Promise<ActionResult> {
  const uuid = str(p, 'documentUuid');
  const before = await eda.dmt_SelectControl.getCurrentDocumentInfo();
  if (before?.uuid !== uuid) throw new Error('Document identity mismatch');
  const source = await eda.sys_FileManager.getDocumentSource();
  const footprints = await eda.sys_FileManager.getDocumentFootprintSources();
  const after = await eda.dmt_SelectControl.getCurrentDocumentInfo();
  if (after?.uuid !== uuid || typeof source !== 'string') throw new Error('Source unavailable/document changed');
  return {result: {documentUuid: uuid, source, footprints}};
}
