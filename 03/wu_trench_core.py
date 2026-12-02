"""Wu soil properties / Miao slurry-supported trench workflow, isolated outputs."""
from pathlib import Path
from datetime import datetime
import sys,json,math,time,hashlib,re,traceback
W=Path(__file__).resolve().parent

from plxscripting.easy import new_server
ROOT=W/'runs'
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def val(o,k,default=None):
 try:return getattr(o,k).value
 except Exception:return default
def staged(prop,ph,default=None):
 while True:
  x=prop[ph];v=x if isinstance(x,(bool,int,float,str)) else getattr(x,'value',None)
  if v is not None:return v
  if ph.Name.value=='InitialPhase':return default
  ph=ph.PreviousPhase
def say(s):print(datetime.now().strftime('%H:%M:%S'),s,flush=True)
class Study:
 def __init__(self,g,srv,pw,case):
  self.g,self.srv,self.pw,self.case=g,srv,pw,str(case)
  self.cfg=json.loads((W/'wu_trench_config.json').read_text(encoding='utf8'));self.c=self.cfg['cases'][self.case]
  assert self.cfg['guide_choice']=='same_as_Miao_confirmed'
  self.folder=ROOT/f'Case{case}';self.folder.mkdir(parents=True,exist_ok=True)
  self.model=self.folder/f'Wu2023_Case{case}_BentoniteTrench.p2dx';self.state=self.folder/'checkpoint.json'
  self.D=self.c['depth_m'];self.b=self.c['width_m'];self.h=self.b/2
  self.S=json.loads(self.state.read_text(encoding='utf8')) if self.state.exists() else {'case':self.case,'parameters':self.c,'stage':'new','levels':[],'calculations':[],'automatic_resume_allowed':False}
 def write(self):
  self.S['updated']=datetime.now().isoformat();p=self.state.with_suffix('.tmp');p.write_text(json.dumps(self.S,ensure_ascii=False,indent=2),encoding='utf8');p.replace(self.state)
  (W/'active_wu_trench_run.json').write_text(json.dumps({'case':self.case,'folder':str(self.folder),'model':str(self.model),'state':str(self.state),'stage':self.S['stage'],'no_second_Input_login':True,'automatic_resume_allowed':self.S.get('automatic_resume_allowed',False)},ensure_ascii=False,indent=2),encoding='utf8')
 def stopcheck(self):
  if (ROOT/'PAUSE_REQUEST').exists():
   self.S.update(stage='paused_by_user',automatic_resume_allowed=False);self.write();raise InterruptedError('User pause; no automatic resume')
 def batch(self,cmds):
  for i in range(0,len(cmds),80):self.srv.call_and_handle_commands(*cmds[i:i+80])
 def assign(self,pn,pairs):
  groups={}
  for ref,v in pairs:groups.setdefault(f'{v:.13g}',[]).append(ref)
  cmds=[]
  for value,refs in groups.items():
   for i in range(0,len(refs),60):
    group=refs[i:i+60];target=group[0] if len(group)==1 else '('+' '.join(group)+')'
    cmds.append(f'set {target} {pn} {value}')
  self.batch(cmds)
 # Plastic은 정상강도 하중 제어, Safety는 강도저감 제어이므로 설정을 구분한다.
 def settings(self,ph,safety=False,steps=80):
  pn=ph.Name.value;cmds=[f'set {pn}.DeformCalcType "{"Safety" if safety else "Plastic"}"',f'set {pn}.Deform.UseDefaultIterationParams False']
  controls={k:v for k,v in self.cfg['solver'].items() if not safety or k in ['MaxIterations','UseLineSearch','ToleratedError']}
  cmds += [f'set {pn}.Deform.{k} {v}' for k,v in controls.items()]
  cmds += [f'set {pn}.Deform.IgnoreSuction True',f'set {pn}.Deform.MaxSteps {steps if safety else 500}',f'set {pn}.MaxStepsStored {steps if safety else 20}',f'set {pn}.UseCompressionForResultFiles True']
  if safety:cmds.append(f'set {pn}.Deform.ResetDisplacementsToZero True')
  self.batch(cmds)
 # 새 모델: 지층·재료 → 트렌치 → 가이드월·접촉면 → 하중선 → 메시 → 초기 단계.
 def build(self):
  assert not self.model.exists() and self.S['stage']=='new','Do not rebuild existing project'
  g=self.g;self.srv.new();self.S['stage']='building';self.write()
  say(f'Case{self.case} building D{self.D} b{self.b}')
  g.setproperties('Title',f'Wu2023 C{self.case} slurry trench D{self.D} b{self.b}','ModelType','Plane strain','ElementType','15-Noded','UnitForce','kN','UnitLength','m','UnitTime','day','WaterWeight',9.81)
  g.SoilContour.initializerectangular(*self.c['domain']);g.borehole(0);mats=[]
  for i,r in enumerate(self.c['layers']):
   g.soillayer(0);layer=g.Soillayers[-1];layer.Zones[0].Bottom=-r['bottom_m'] if i<4 else -2*self.D
   mat=g.soilmat('Identification',f'Wu_C{self.case}_L{i+1}','SoilModel','Mohr-Coulomb','DrainageType','Drained','gammaUnsat',r['gammaUnsat'],'gammaSat',r['gammaSat'],'ERef',r['E_kPa'],'nu',r['nu'],'cRef',r['cRef'],'phi',r['phi'],'psi',0.,'K0Determination','Manual','K0Primary',r['K0'],'TensionCutOff',True,'TensileStrength',0.)
   g.setmaterial(layer.Soil,mat);mats.append(mat)
   for k,v in [('ERef',r['E_kPa']),('gammaUnsat',r['gammaUnsat']),('gammaSat',r['gammaSat']),('cRef',r['cRef']),('phi',r['phi']),('nu',r['nu']),('psi',0.),('K0Primary',r['K0']),('K0Secondary',r['K0'])]:assert abs(getattr(mat,k).value-v)<1e-7
  self.S['material_echoes']=[str(g.echo(m)) for m in mats];g.gotostructures()
  self.S['segments']=[]
  bounds=sorted(set([0.]+self.c['excavation_depths_m']))
  for top,bot in zip(bounds,bounds[1:]):
   g.polygon((-self.h,-top),(self.h,-top),(self.h,-bot),(-self.h,-bot));poly=g.Polygons[-1]
   mi=next(i for i,r in enumerate(self.c['layers']) if (top+bot)/2<r['bottom_m'])
   g.setmaterial(poly.Soil,mats[mi]);self.S['segments'].append({'feature':poly.Soil.Name.value,'top':top,'bottom':bot,'material':mats[mi].Identification.value})
  rc=g.soilmat('Identification','RC_Guidewall_Volume_Elastic','SoilModel','Linear Elastic','DrainageType','Non-porous','gammaUnsat',25.,'ERef',30000000.,'nu',.2)
  r=self.c['layers'][0]
  iface=g.soilmat('Identification','Guide_Interface_R080','SoilModel','Mohr-Coulomb','DrainageType','Drained','gammaUnsat',r['gammaUnsat'],'gammaSat',r['gammaSat'],'ERef',r['E_kPa'],'nu',r['nu'],'cRef',r['cRef'],'phi',r['phi'],'psi',0.,'InterfaceStrengthDetermination','Manual','Rinter',.8)
  self.S['guide_features']=[]
  for side in [-1,1]:
   pts=[(side*self.h,0),(side*(self.h+.6),0),(side*(self.h+.3),-1.5),(side*self.h,-1.5)]
   g.polygon(*pts);poly=g.Polygons[-1];g.setmaterial(poly.Soil,rc);self.S['guide_features'].append(poly.Soil.Name.value)
   for a,b in [(pts[1],pts[2]),(pts[2],pts[3])]:g.posinterface(a,b)
  for it in g.Interfaces[:]:g.setmaterial(it,iface)
  breaks=sorted(set([i/100 for i in range(151)]+[float(i) for i in range(2,int(self.D)+1)]+bounds))
  geometry=[];cmds=[]
  for x,side in [(-self.h,-1),(self.h,1)]:
   for top,bot in zip(breaks,breaks[1:]):cmds.append(f'lineload ({x} {-top}) ({x} {-bot})');geometry.append({'kind':'wall','sign':side,'top':top,'bottom':bot})
  for depth in self.c['excavation_depths_m']:cmds.append(f'lineload ({-self.h} {-depth}) ({self.h} {-depth})');geometry.append({'kind':'floor','top':depth,'bottom':depth})
  self.batch(cmds);sources=list(g.LineLoads[:]);assert len(sources)==len(geometry)
  self.S['load_sources']=[dict(r,source=load.Name.value) for r,load in zip(geometry,sources)]
  self.batch([f'set {r["source"]}.Distribution "Linear"' for r in self.S['load_sources']])
  g.save(str(self.model));self.S['stage']='meshing';self.write();g.gotomesh();self.S['mesh_log']=str(g.mesh(self.cfg['mesh_factor']));say(self.S['mesh_log']);g.save(str(self.model))
  g.gotoflow();wl=g.waterlevel((-2*self.D,-11),(2*self.D,-11));self.S['waterlevel']=wl.Name.value
  g.gotostages();ini=g.InitialPhase;ini.Deform.IgnoreSuction=True;assert ini.PorePresCalcType.value==0
  ini.UseCompressionForResultFiles=True;self.S['initial']=ini.Name.value;g.Water.GlobalWaterLevel[ini]=wl
  soils=[]
  for s in g.Soils[:]:
   try:v=s.Active[ini].value
   except:continue
   if v is not None:soils.append(s)
  self.S['all_soils']=[s.Name.value for s in soils];self.S['concrete_clusters']=[]
  for s in soils:g.activate(s,ini);g.setwaterlevel(s.WaterConditions,ini,wl);s.ApplyStrengthReduction[ini]=True
  def generated(feature):return [s for s in soils if ('_'+feature+'_') in ('_'+s.Name.value+'_')]
  for feature in self.S['guide_features']:
   matches=generated(feature);assert len(matches)==1,(feature,len(matches));s=matches[0];s.Material[ini]=mats[0];self.S['concrete_clusters'].append(s.Name.value)
  for seg in self.S['segments']:
   matches=generated(seg['feature']);assert len(matches)==1,(seg,len(matches));seg['name']=matches[0].Name.value
  self.S['loads']=[]
  for load in g.LineLoads[:]:
   matches=[r for r in self.S['load_sources'] if load.Name.value.startswith(r['source']+'_')];assert len(matches)==1
   r=dict(matches[0],name=load.Name.value)
   coords={k:float(v) for k,v in re.findall(r'\b(x1|y1|x2|y2):\s*([-+\d.eE]+)',str(g.echo(load.Parent.Geometry)))};assert len(coords)==4
   r.update(top=-coords['y1'],bottom=-coords['y2']);self.S['loads'].append(r)
  for it in g.Interfaces[:]:g.deactivate(it,ini)
  for k,v in {'XMin':'Normally fixed','XMax':'Normally fixed','YMin':'Fully fixed','YMax':'Free'}.items():getattr(g.Deformations,'Boundary'+k)[ini]=v
  # Preload each inactive line once; later stages explicitly replace active pressures.
  pairs=[]
  for r in self.S['loads']:
   self.batch([f'deactivate {r["name"]} {ini.Name.value}'])
   values=[r['sign']*12.2625*r['top'],r['sign']*12.2625*r['bottom'],0,0] if r['kind']=='wall' else [0,0,-12.2625*r['bottom'],-12.2625*r['bottom']]
   pairs.extend((r['name']+'.'+k,v) for k,v in zip(['qx_start','qx_end','qy_start','qy_end'],values))
  self.assign(ini.Name.value,pairs)
  eq=g.phase(ini);eq.Identification=f'Wu_C{self.case}_Preconstruction_Equilibrium';self.settings(eq);self.S['equilibrium']=eq.Name.value
  ins=g.phase(eq);ins.Identification=f'Wu_C{self.case}_Guide_Installation';self.settings(ins);self.S['installation']=ins.Name.value
  for name in self.S['concrete_clusters']:
   s=getattr(g,name);s.Material[ins]=rc;s.WaterConditions.Conditions[ins]='Dry';s.ApplyStrengthReduction[ins]=False
  for it in g.Interfaces[:]:g.activate(it,ins);it.ApplyStrengthReduction[ins]=True
  for ph in g.Phases[:]:ph.ShouldCalculate=False
  assert len(g.Plates[:] or [])==0,'Completed diaphragm walls forbidden'
  g.save(str(self.model));self.S['stage']='ready';self.S['model_sha256']=sha(self.model);self.write()
 # 안정액 압력 p=γ max(H-y,0). 좌우는 바깥쪽, 바닥은 하향. 과거 저면 하중은 해제한다.
 # 제거 토체는 inactive와 Dry를 함께 적용하고 주변 지반의 지정 간극수압은 유지한다.
 def apply(self,ph,depth,drop):
  self.stopcheck();g=self.g;pn=ph.Name.value;self.S['stage']='applying_soil_water_loads';self.write();cmds=[];trench={s['name']:s for s in self.S['segments']}
  g.Water.GlobalWaterLevel[ph]=getattr(g,self.S['waterlevel'])
  for name in self.S['all_soils']:
   if name in self.S['concrete_clusters']:
    rc=next(m for m in g.Materials[:] if m.Identification.value=='RC_Guidewall_Volume_Elastic')
    cmds.extend([f'activate {name} {pn}',f'set {name}.Material {pn} {rc.Name.value}',f'set {name}.WaterConditions.Conditions {pn} "Dry"',f'set {name}.ApplyStrengthReduction {pn} False'])
    continue
   if name in trench and trench[name]['bottom']<=depth+1e-8:
    cmds.extend([f'deactivate {name} {pn}',f'set {name}.WaterConditions.Conditions {pn} "Dry"'])
   else:cmds.extend([f'activate {name} {pn}',f'setwaterlevel {name}.WaterConditions {pn} {self.S["waterlevel"]}',f'set {name}.ApplyStrengthReduction {pn} True'])
  self.batch(cmds);pairs=[];cmds=[];rows=[];integral=0.;floorforce=0.
  for r in self.S['loads']:
   active=r['bottom']<=depth+1e-8 if r['kind']=='wall' else abs(r['bottom']-depth)<1e-8
   cmds.append(f'{"activate" if active else "deactivate"} {r["name"]} {pn}')
   if not active:continue
   values=[r['sign']*12.2625*max(r['top']-drop,0),r['sign']*12.2625*max(r['bottom']-drop,0),0,0] if r['kind']=='wall' else [0,0,-12.2625*max(depth-drop,0),-12.2625*max(depth-drop,0)]
   pairs.extend((r['name']+'.'+k,v) for k,v in zip(['qx_start','qx_end','qy_start','qy_end'],values));rows.append(dict(r,values=values))
   if r['kind']=='wall' and r['sign']==1:integral+=(values[0]+values[1])/2*(r['bottom']-r['top'])
   if r['kind']=='floor':floorforce+=-values[2]*self.b
  self.batch(cmds);self.assign(pn,pairs)
  assert abs(integral-12.2625/2*max(depth-drop,0)**2)<1e-5
  assert abs(floorforce-12.2625*max(depth-drop,0)*self.b)<1e-5
  dry=[]
  for seg in self.S['segments']:
   s=getattr(g,seg['name']);removed=seg['bottom']<=depth+1e-8
   assert bool(staged(s.Active,ph,False))==(not removed)
   if removed:assert staged(s.WaterConditions.Conditions,ph)==5;dry.append(s.Name.value)
  removed_names=set(dry)
  for name in self.S['all_soils']:
   s=getattr(g,name)
   if name in self.S['concrete_clusters']:
    assert staged(s.Active,ph,False) and staged(s.WaterConditions.Conditions,ph)==5
    assert staged(s.ApplyStrengthReduction,ph,True) is False
   elif name not in removed_names:
    assert staged(s.WaterConditions.Conditions,ph) in [0,1]
    assert s.WaterConditions.Level[ph].Name.value==self.S['waterlevel']
  # Representative actual pressures on both sides and floor; all loads on final GL0.
  sample=[]
  for sign in [-1,1]:
   group=[r for r in rows if r['kind']=='wall' and r['sign']==sign]
   if group:sample.extend([group[0],group[len(group)//2],group[-1]])
  sample.extend(r for r in rows if r['kind']=='floor')
  for r in rows if depth==self.D and drop==0 else sample:
   load=getattr(g,r['name']);assert staged(load.Active,ph,False)
   for k,v in zip(['qx_start','qx_end','qy_start','qy_end'],r['values']):assert abs(staged(getattr(load,k),ph,0)-v)<1e-6
  for r in self.S['loads']:
   if r['kind']=='floor':assert bool(staged(getattr(g,r['name']).Active,ph,False))==(abs(r['bottom']-depth)<1e-8)
  self.S.setdefault('load_audits',{})[pn]={'depth':depth,'drop':drop,'head_GL_m':-drop,'one_wall_resultant_kN_m':integral,'floor_resultant_kN_m':floorforce,'removed_soils_inactive_and_Dry':dry,'manual_slurry_actual_samples_verified':len(sample),'full_prescribed_load_readback':depth==self.D and drop==0,'expected_floor_pressure_kPa':12.2625*max(depth-drop,0),'external_water_load_numeric_verified':False}
  self.write()
 # 지정 단계 하나만 계산하고 원시 결과·로그·부하도달률을 저장한다. 실패를 FS로 바꾸지 않는다.
 def calc(self,ph):
  self.stopcheck();g=self.g
  if ph.DeformCalcType.value==7:
   assert ph.PorePresCalcType.value==1 and ph.PreviousPhase.PorePresCalcType.value==0,'Safety must inherit fixed parent pressures, not solve flow'
  else:assert ph.PorePresCalcType.value==0,'No flow analysis permitted'
  for p in g.Phases[:]:p.ShouldCalculate=False
  self.S.update(stage='calculating',active_phase=ph.Name.value,active_identification=ph.Identification.value);self.write()
  ph.ShouldCalculate=True;start=time.monotonic();say('CALCULATING '+ph.Identification.value)
  try:g.calculate()
  finally:
   # Always retain actual calculation state and do not queue automatic repeats.
   ph.ShouldCalculate=False;g.save(str(self.model))
  row={'phase':ph.Name.value,'identification':ph.Identification.value,'result':val(ph,'CalculationResult'),'log':val(ph,'LogInfo'),'mstage':val(ph.Reached,'SumMstage'),'raw_msf':val(ph.Reached,'SumMsf'),'seconds':time.monotonic()-start}
  self.S['calculations'].append(row);self.S['model_sha256']=sha(self.model);self.write();say(json.dumps(row));self.stopcheck();return row
 def ok(self,r):return r['result']==1 and (r['phase']=='InitialPhase' or r.get('mstage') is None or r['mstage']>=.999)
 def output(self,ph,preview=False):
  port=int(self.g.preview(ph) if preview else self.g.view(ph));_,o=new_server('localhost',port,password=self.pw,request_timeout=180)
  assert self.model.stem in str(o.GeneralInfo.Filename.value),'Wrong Output model'
  op=next(p for p in o.Phases[:] if p.Name.value==ph.Name.value);return o,op
 # 실제 출력 정수압을 대조한다. 외부 물하중을 얻지 못한 경우 수치 검증 완료로 기록하지 않는다.
 def pressure_audit(self,ph,preview=False):
  o,op=self.output(ph,preview)
  def field(key,where='stresspoint'):
   v=o.getresults(op,getattr(o.ResultTypes.Soil,key),where)
   if isinstance(v,str):raise RuntimeError(key+': '+v)
   return list(map(float,v))
  x,y=field('X'),field('Y');p=field('PSteady' if preview else 'PActive')
  initial=ph.Name.value in [self.S['initial'],self.S['equilibrium']]
  ids=[i for i,(xx,yy) in enumerate(zip(x,y)) if initial or not(-1.5<yy<0 and self.h<abs(xx)<self.h+.6+.2*yy)]
  if len(p)==len(y):pairs=[(y[i],p[i]) for i in ids]
  elif len(p)==len(ids):pairs=[(y[i],v) for i,v in zip(ids,p)]
  else:raise RuntimeError(f'Pore coordinate mismatch {len(x)} / {len(p)} / {len(ids)}')
  # Preview may retain unused suction; actual PActive must be zero above the head.
  errors=[abs(abs(pp)-9.81*max(-11-yy,0)) for yy,pp in pairs if not preview or yy<=-11]
  assert errors and max(errors)<1e-5,('Wrong hydrostatic pore pressure',max(errors) if errors else None)
  audit={'phase':ph.Name.value,'preview':preview,'hydrostatic_max_error_kPa':max(errors),'porous_points':len(pairs),'groundwater_GL_m':-11.,'flow_calculated':False}
  depth=self.S.get('load_audits',{}).get(ph.Name.value,{}).get('depth',0.)
  if depth:
   residual=[(xx,yy) for xx,yy in zip(x,y) if abs(xx)<self.h-1e-7 and -depth+1e-7<yy<-1e-7]
   assert not residual,'Residual active soil points inside excavated trench';audit['active_soil_points_in_excavated_trench']=0
   # Numeric result is preferred. Missing WaterLoad output is not numeric proof of zero.
   arrays={};missing={}
   for key in ['X','Y','WaterLoadX','WaterLoadY']:
    try:
     data=o.getresults(op,getattr(o.ResultTypes.WaterLoad,key),'node')
     if isinstance(data,str):missing[key]=data
     else:arrays[key]=list(map(float,data))
    except Exception as ex:missing[key]=str(ex)
   if missing:
    audit['external_water_traction']={'method':'Inactive+Dry for all removed clusters; official Reference Manual7.10.2.6: water explicitly deactivated independent of soil','numeric_available':False,'maximum_kPa':None,'missing_output':missing}
   else:
    assert len(set(len(v) for v in arrays.values()))==1
    q=[math.hypot(qx,qy) for xx,yy,qx,qy in zip(arrays['X'],arrays['Y'],arrays['WaterLoadX'],arrays['WaterLoadY']) if (abs(abs(xx)-self.h)<1e-6 and -depth-1e-6<yy<1e-6) or (abs(yy+depth)<1e-6 and abs(xx)<=self.h+1e-6)]
    maximum=max(q,default=0.);assert maximum<1e-7,'Duplicate native water traction on slurry boundary'
    audit['external_water_traction']={'numeric_available':True,'maximum_kPa':maximum,'nodes_on_trench':len(q)}
  if not preview and ph.Name.value!=self.S['initial']:audit['max_total_displacement_m']=max(field('Utot','node'))
  self.S.setdefault('pressure_audits',{})[ph.Name.value+('_preview' if preview else '')]=audit;self.write();say('PRESSURE AUDIT '+json.dumps(audit));return audit
 # 성공 Plastic의 별도 분기. 마지막 10개 ΣMsf의 범위 2% 이내는 경험적 선별 기준이다.
 # 기본 80단계, 필요 시 한 번만 240단계로 연장하며 엄밀한 수렴 증명은 아니다.
 def safety(self,row):
  if row.get('safety_done'):return row
  g=self.g;parent=getattr(g,row['plastic'])
  if row.get('safety'):ph=getattr(g,row['safety'])
  else:
   ph=g.phase(parent);ph.Identification=f'Wu_C{self.case}_Safety_GL{-row["drop"]:.2f}_{row["plastic"]}';self.settings(ph,True)
   row['safety']=ph.Name.value;self.write()
  def history():
   o,op=self.output(ph);hist=[]
   for step in list(op.Steps[:])[-10:]:
    v=val(step.Reached,'SumMsf')
    if v is not None:hist.append({'step':step.Name.value,'msf':float(v)})
   t=[x['msf'] for x in hist];stable=len(t)==10 and min(t)>1 and (max(t)-min(t))/max(abs(t[-1]),1e-12)<=.02
   return hist,stable
  result=next((r for r in reversed(self.S['calculations']) if r['phase']==ph.Name.value),None)
  if result is None:result=self.calc(ph)
  hist,stable=history()
  if result['result']==1 and not stable and result.get('raw_msf',0)>1 and ph.Deform.MaxSteps.value<240:
   row['extension_reason']='last10 heuristic not passed; one80->240 step extension, no material changes';self.settings(ph,True,240);result=self.calc(ph);hist,stable=history()
  tail=[x['msf'] for x in hist]
  row.update(safety_done=True,safety_result=result['result'],safety_log=result['log'],raw_msf=result['raw_msf'],history=hist,screen_pass=stable,fs=result['raw_msf'] if stable and result['result']==1 else None,tail_min=min(tail) if tail else None,tail_max=max(tail) if tail else None)
  self.write();say(f'LEVEL Case{self.case} GL{-row["drop"]:.2f} FS={row["fs"]} raw={row["raw_msf"]}')
  return row
 # 다음 수위의 부모는 Safety가 아닌 정상강도 Plastic이다. 같은 수위도 부모 경로를 구분한다.
 def level(self,drop,parent,baseline=False):
  g=self.g
  row=next((r for r in self.S['levels'] if abs(r['drop']-drop)<1e-8 and r['parent']==parent),None)
  if row is not None:ph=getattr(g,row['plastic'])
  elif baseline:ph=getattr(g,parent)
  else:
   ph=g.phase(getattr(g,parent));ph.Identification=f'Wu_C{self.case}_Sequential_GL{-drop:.2f}';self.settings(ph);self.apply(ph,self.D,drop)
  if row is None:
   row={'drop':drop,'head_GL_m':-drop,'parent':parent,'plastic':ph.Name.value,'adopted_path':True};self.S['levels'].append(row);self.write()
  r=next((r for r in reversed(self.S['calculations']) if r['phase']==ph.Name.value and self.ok(r)),None)
  if r is None:r=self.calc(ph)
  row.update(plastic_ok=self.ok(r),plastic_result=r);self.write()
  if row['plastic_ok']:
   if ph.Name.value not in self.S.get('pressure_audits',{}):self.pressure_audit(ph)
   self.safety(row)
  else:row['fs']=None;self.S['physical_Hfail']='not_established';self.failure_review(ph)
  return row
 def failure_review(self,ph):
  review={'phase':ph.Name.value,'meaning':'Native computation did not complete target load. Physical instability and numerical sensitivity unresolved; not an FS1 crossing. No material adjustment or automatic retry.'}
  try:
   o,op=self.output(ph);steps=[]
   for step in list(op.Steps[:])[-10:]:steps.append({'step':step.Name.value,'SumMstage':val(step.Reached,'SumMstage'),'SumMsf':val(step.Reached,'SumMsf'),'RelativeStiffness':val(step.Reached,'RelativeStiffness'),'GlobalError':val(step.Reached,'GlobalError')})
   review['last_steps']=steps;review['deform_settings']=str(self.g.echo(ph.Deform))
   for k in ['Utot','X','Y']:
    data=o.getresults(op,getattr(o.ResultTypes.Soil,k),'node')
    if not isinstance(data,str):review[k+'_summary']={'min':min(map(float,data)),'max':max(map(float,data))}
  except Exception as ex:review['readback_limitation']=str(ex)
  self.S['failure_review']=review;self.write()
 # 0.10 m 탐색 → 교차 시 상측 Plastic에서 0.01 m 연속 경로 → 인접 채택점 선형보간.
 # coarse 하측점은 원시 이력에 보존하되 최종 곡선에서 제외한다. 첫 Plastic 실패에서 종료한다.
 def run(self,resume=False):
  g=self.g;assert self.S['stage']=='ready' or (resume and self.S['stage']=='error_requires_review'),'Only ready or explicitly reviewed technical recovery'
  if Path(g.Project.Filename.value)!=self.model:self.srv.open(str(self.model))
  self.S['automatic_resume_allowed']=True;self.write()
  try:
   if self.S['initial']+'_preview' not in self.S.get('pressure_audits',{}):self.pressure_audit(getattr(g,self.S['initial']),preview=True)
   for key in ['initial','equilibrium','installation']:
    result=next((r for r in reversed(self.S['calculations']) if r['phase']==self.S[key] and self.ok(r)),None)
    if result is None:result=self.calc(getattr(g,self.S[key]))
    if not self.ok(result):self.S.update(stage='stopped_setup_failure',stop_reason=key+'_failure',automatic_resume_allowed=False);self.failure_review(getattr(g,self.S[key]));return
    if self.S[key] not in self.S.get('pressure_audits',{}):self.pressure_audit(getattr(g,self.S[key]))
   parent=self.S['installation'];self.S.setdefault('construction',[])
   for depth in self.c['excavation_depths_m']:
    label=f'Wu_C{self.case}_Excavate_{depth:g}m'
    existing=[p for p in g.Phases[:] if p.Identification.value==label];assert len(existing)<=1
    ph=existing[0] if existing else g.phase(getattr(g,parent));ph.Identification=label
    r=next((r for r in reversed(self.S['calculations']) if r['phase']==ph.Name.value and self.ok(r)),None)
    if not any(r['phase']==ph.Name.value for r in self.S['construction']):self.S['construction'].append({'phase':ph.Name.value,'depth_m':depth,'parent':parent})
    if r is None:self.settings(ph);self.apply(ph,depth,0.);self.write();r=self.calc(ph)
    if not self.ok(r):self.S.update(stage='stopped_excavation_failure',stop_reason='first_Plastic_failure',physical_Hfail='not_established',automatic_resume_allowed=False);self.failure_review(ph);return
    if ph.Name.value not in self.S.get('pressure_audits',{}):self.pressure_audit(ph)
    parent=ph.Name.value
   self.S['base']=parent;row=self.level(0.,parent,True);previous=row;drop=0.;step=.1;risk=False
   if row.get('raw_msf') is not None and row['raw_msf']<=1:self.S['stop_reason']='baseline_raw_Safety_le1'
   elif row.get('fs') is None:self.S['stop_reason']='baseline_Safety_not_verified'
   else:
    if row['fs']<1.5:self.S['Hrisk_status']='GL0_below_target_no_verified_safe_level'
    for _ in range(200):
     if drop>=1.5:self.S['stop_reason']='bounded_search_GL_minus1p5';break
     if drop>0 and previous.get('fs') is not None and 1.5<=previous['fs']<=1.55 and not risk:step=.01
     target=round(min(drop+step,1.5),2);row=self.level(target,previous['plastic'])
     if not row['plastic_ok']:
      self.S.update(stop_reason='first_normal_strength_calculation_failure',numeric_boundary_GL_m=[previous['head_GL_m'],row['head_GL_m']],physical_Hfail='not_established');break
     if row.get('raw_msf') is not None and row['raw_msf']<=1:self.S['stop_reason']='raw_Safety_le1_not_verified_physical_FS1';break
     if row.get('fs') is None:self.S['stop_reason']='Safety_result_not_verified_inspect_before_further_levels';break
     cross=previous.get('fs') is not None and previous['fs']>=1.5>row['fs']
     if not risk and step>.01 and cross:
      row.update(adopted_path=False,role='exploratory_coarse_crossing_replaced_by_fine_continuous_path');step=.01;self.write();continue
     if not risk and cross:
      fraction=(1.5-previous['fs'])/(row['fs']-previous['fs']);self.S.update(Hrisk_GL_m=-(drop+fraction*(target-drop)),Hrisk_bracket_GL_m=[previous['head_GL_m'],row['head_GL_m']],Hrisk_note='linear interpolation of provisional FS; not physical precision or design approval');risk=True;step=.1
     previous=row;drop=target
   self.S.update(stage='calculations_complete',automatic_resume_allowed=False)
  except InterruptedError:self.S.update(stage='paused_by_user',automatic_resume_allowed=False)
  except Exception:self.S.update(stage='error_requires_review',exception=traceback.format_exc(),automatic_resume_allowed=False);raise
  finally:
   for ph in g.Phases[:]:ph.ShouldCalculate=False
   g.save(str(self.model));self.S['model_sha256']=sha(self.model);self.write()
