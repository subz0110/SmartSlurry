"""저장된 결과만으로 공개 표·그래프를 재생성한다. PLAXIS 접속이나 누락값 보완 없음."""
from pathlib import Path
import argparse
import csv
import json
import math

HERE=Path(__file__).resolve().parent
EXAMPLE=HERE.parent/'04_Analysis_Example'

def interpolate(rows,target=1.5):
    """인접 채택 계산점만 보간한다. 초기 미달/교차 없음은 외삽하지 않는다."""
    rows=sorted([r for r in rows if r.get('adopted_path',True) and r.get('fs') is not None],key=lambda r:r['head_GL_m'],reverse=True)
    if not rows:return {'status':'채택 FS 없음','H_risk_GL_m':None}
    if rows[0]['fs']<target:return {'status':'초기 목표 미충족','H_risk_GL_m':None}
    if rows[0]['fs']==target:return {'status':'초기 직접계산이 목표와 일치','H_risk_GL_m':rows[0]['head_GL_m'],'direct':True}
    pairs=[(a,b) for a,b in zip(rows,rows[1:]) if a['fs']>=target>b['fs']]
    if not pairs:return {'status':'탐색 범위에서 목표 교차 미확인','H_risk_GL_m':None}
    if len(pairs)!=1:raise ValueError('목표 교차가 여러 개입니다. 비단조 이력을 검토해야 합니다.')
    a,b=pairs[0]
    h=a['head_GL_m']+(target-a['fs'])*(b['head_GL_m']-a['head_GL_m'])/(b['fs']-a['fs'])
    return {'status':'인접 채택점 선형보간','H_risk_GL_m':h,'Ha_GL_m':a['head_GL_m'],'Fa':a['fs'],'Hb_GL_m':b['head_GL_m'],'Fb':b['fs'],'target_FS':target,'direct':False,'H_initial_GL_m':rows[0]['head_GL_m'],'initial_margin_m':rows[0]['head_GL_m']-h}

def export(state_path,out,config_path=None):
    # 이 함수는 저장 기록을 읽기만 한다. 실패/미채택 FS를 만들거나 평활화하지 않는다.
    state_path=Path(state_path);out=Path(out)
    if state_path.resolve().is_relative_to(out.resolve()):
        raise ValueError('결과 원장이 출력 폴더 안에 있습니다. 별도 출력 위치를 지정하세요.')
    state=json.loads(state_path.read_text(encoding='utf8'))
    cfg=json.loads(Path(config_path or HERE/'wu_trench_config.json').read_text(encoding='utf8'))
    out.mkdir(parents=True,exist_ok=True)
    target=cfg['search']['FS_target']
    result=interpolate(state['levels'],target)
    if state.get('Hrisk_GL_m') is not None and result['H_risk_GL_m'] is not None:
        if not math.isclose(state['Hrisk_GL_m'],result['H_risk_GL_m'],abs_tol=1e-12,rel_tol=0):raise ValueError('원장 보간값과 불일치')
    adopted=sorted([r for r in state['levels'] if r.get('adopted_path',True) and r.get('fs') is not None],key=lambda r:r['head_GL_m'],reverse=True)
    headers=['수위_GL_m','FS_직접계산','채택경로','Plastic_단계','부모_Plastic','Plastic_result','Plastic_log','Mstage','Safety_단계','Safety_result','Safety_log','원시_SumMsf','말기10_선별통과','분류']
    def row(r):
        p=r.get('plastic_result',{})
        role='채택 직접계산' if r in adopted else ('탐색참고_최종곡선제외' if not r.get('adopted_path',True) else '실패또는미채택_FS없음')
        return [r['head_GL_m'],r.get('fs'),r.get('adopted_path',True),r.get('plastic'),r.get('parent'),p.get('result'),p.get('log'),p.get('mstage'),r.get('safety'),r.get('safety_result'),r.get('safety_log'),r.get('raw_msf'),r.get('screen_pass'),role]
    allrows=[row(r) for r in state['levels']]
    rows=[row(r) for r in adopted]
    def table(name,head,body):
        with (out/name).open('w',encoding='utf-8-sig',newline='') as f:
            writer=csv.writer(f);writer.writerow(head);writer.writerows(body)
    table('FS_adopted.csv',headers,rows)
    table('FS_all_trials.csv',headers,allrows)
    calc_keys=['phase','identification','result','log','mstage','raw_msf','seconds']
    table('calculation_history.csv',calc_keys,[[r.get(k) for k in calc_keys] for r in state['calculations']])
    layerkeys=['layer','top_m','bottom_m','classification','N','gammaUnsat','gammaSat','E_kPa','nu','cRef','phi','psi','K0','source']
    layers=cfg['cases']['1']['layers']
    table('soil_properties.csv',layerkeys,[[r.get(k) for k in layerkeys] for r in layers])
    (out/'interpolation.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
    # 보간점은 직접 계산점과 다른 별 모양으로 표시한다.
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    from matplotlib import font_manager
    available={f.name for f in font_manager.fontManager.ttflist}
    for font in ['Malgun Gothic','NanumGothic','Noto Sans CJK KR','AppleGothic']:
        if font in available:plt.rcParams['font.family']=font;break
    plt.rcParams['axes.unicode_minus']=False
    fig,ax=plt.subplots(figsize=(9,5),layout='constrained')
    ax.plot([r['head_GL_m'] for r in adopted],[r['fs'] for r in adopted],'o-',label='채택 경로 직접 계산 FS')
    exploratory=[r for r in state['levels'] if not r.get('adopted_path',True) and r.get('fs') is not None]
    if exploratory:ax.scatter([r['head_GL_m'] for r in exploratory],[r['fs'] for r in exploratory],marker='x',c='gray',label='coarse 탐색 참고 (곡선 제외)')
    ax.axhline(target,c='#c27a00',ls='--',label=f'프로젝트 목표 FS={target}')
    h=result['H_risk_GL_m']
    if h is not None:
        ax.scatter([h],[target],marker='*',s=150,c='#d34d45',label='보간 H_risk (미계산 수위)',zorder=5)
        ax.axvline(h,c='#d34d45',ls=':')
        ax.annotate(f'H_risk ~ GL {h:.6f} m',xy=(h,target),xytext=(h-.04,target+.22),arrowprops={'arrowstyle':'->'},fontsize=9)
    failed=[r for r in state['levels'] if not r.get('plastic_ok',False)]
    for i,r in enumerate(failed):ax.axvline(r['head_GL_m'],c='#9a3939',ls='--',label='첫 Plastic 실패 목표 (FS 없음)' if i==0 else None)
    ax.set(xlabel='안정액 수위 H (GL, m)',ylabel='안전율 FS',title='Wu 기반 Case 1 · D27 m / 폭0.7 m / GW -11 m')
    ax.invert_xaxis();ax.grid(alpha=.25);ax.legend(fontsize=8)
    fig.savefig(out/'FS_vs_head.png',dpi=180);plt.close(fig)
    import openpyxl
    from openpyxl.chart import ScatterChart,Series,Reference
    from openpyxl.styles import Font
    wb=openpyxl.Workbook();wb.remove(wb.active)
    for name,head,body in [('채택FS',headers,rows),('전체시도',headers,allrows),('지반물성',layerkeys,[[r.get(k) for k in layerkeys] for r in layers]),('계산이력',calc_keys,[[r.get(k) for k in calc_keys] for r in state['calculations']])]:
        ws=wb.create_sheet(name);ws.append(head)
        for r in body:ws.append(r)
        ws.freeze_panes='A2';ws.auto_filter.ref=ws.dimensions
        for c in ws[1]:c.font=Font(bold=True)
        for col in ws.columns:ws.column_dimensions[col[0].column_letter].width=min(48,max(14,max(len(str(c.value or '')) for c in col)+2))
    ws=wb.create_sheet('보간_요약');ws.append(['항목','값'])
    for k,v in result.items():ws.append([k,v])
    ws.append(['종료 이유',state.get('stop_reason')]);ws.append(['물리 붕괴수위','미확정']);ws.append(['보간수위 별도 PLAXIS계산',False])
    ws.column_dimensions['A'].width=38;ws.column_dimensions['B'].width=70
    ws=wb['채택FS'];chart=ScatterChart();chart.title='안정액 수위–FS';chart.x_axis.title='H (GL m)';chart.y_axis.title='FS'
    series=Series(Reference(ws,min_col=2,min_row=2,max_row=ws.max_row),Reference(ws,min_col=1,min_row=2,max_row=ws.max_row),title='직접계산')
    series.marker.symbol='circle';series.marker.size=5;series.smooth=False;chart.series.append(series)
    aux=wb.create_sheet('그래프보조');aux.append(['H_목표선','목표_FS','H_보간','FS_목표교점'])
    heads=[r['head_GL_m'] for r in state['levels']]
    aux.append([max(heads),target,h,target if h is not None else None]);aux.append([min(heads),target])
    series=Series(Reference(aux,min_col=2,min_row=2,max_row=3),Reference(aux,min_col=1,min_row=2,max_row=3),title='목표선');series.smooth=False;chart.series.append(series)
    if h is not None:
        series=Series(Reference(aux,min_col=4,min_row=2,max_row=2),Reference(aux,min_col=3,min_row=2,max_row=2),title='보간점_직접계산아님');series.marker.symbol='star';series.marker.size=10;series.graphicalProperties.line.noFill=True;chart.series.append(series)
    ws.add_chart(chart,'P2');wb.properties.creator='';wb.properties.lastModifiedBy='';wb.save(out/'analysis_results.xlsx')
    return result

def main():
    p=argparse.ArgumentParser(description='기존 기록 오프라인 후처리; PLAXIS 계산 없음')
    p.add_argument('--state',type=Path,default=EXAMPLE/'results/checkpoint_public.json')
    p.add_argument('--out',type=Path,default=HERE/'runs/offline_review')
    p.add_argument('--config',type=Path,default=HERE/'wu_trench_config.json')
    args=p.parse_args();result=export(args.state,args.out,args.config);print(json.dumps(result,ensure_ascii=False,indent=2))

if __name__=='__main__':main()
