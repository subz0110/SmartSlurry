"""공개 코드 구문과 저장 결과의 핵심 수치 검증. PLAXIS에는 접속하지 않는다."""
from pathlib import Path
import ast,json,math,csv
from postprocess import interpolate

def main():
    here=Path(__file__).resolve().parent
    for path in here.glob('*.py'):ast.parse(path.read_text(encoding='utf8'),filename=path.name)
    cfg=json.loads((here/'wu_trench_config.json').read_text(encoding='utf8'))
    state=json.loads((here.parent/'04_Analysis_Example/results/checkpoint_public.json').read_text(encoding='utf8'))
    assert state['stage']=='calculations_complete'
    assert not state['automatic_resume_allowed']
    assert cfg['cases']['1']==state['parameters']
    result=interpolate(state['levels'],1.5)
    assert math.isclose(result['H_risk_GL_m'],-0.17739288402633518,abs_tol=1e-12,rel_tol=0)
    assert math.isclose(result['initial_margin_m'],0.17739288402633518,abs_tol=1e-12,rel_tol=0)
    selected=[r for r in state['levels'] if r.get('adopted_path',True) and r.get('fs') is not None]
    assert len(selected)==12
    assert all(r['plastic_ok'] and r['screen_pass'] and r['safety_result']==1 for r in selected)
    exploratory=[r for r in state['levels'] if not r.get('adopted_path',True)]
    assert len(exploratory)==1 and exploratory[0]['drop']==.2
    failed=[r for r in state['levels'] if not r['plastic_ok']]
    assert len(failed)==1 and failed[0]['drop']==.48 and failed[0].get('fs') is None
    assert failed[0]['plastic_result']['result']==2 and str(failed[0]['plastic_result']['log'])=='103'
    # Safety가 다음 정상강도 부모로 쓰이지 않았는지 기록에서 확인한다.
    safety_names={r['safety'] for r in state['levels'] if r.get('safety')}
    assert all(r['parent'] not in safety_names for r in state['levels'])
    assert interpolate([{'head_GL_m':0.,'fs':1.4}])['H_risk_GL_m'] is None
    assert interpolate([{'head_GL_m':0.,'fs':1.7},{'head_GL_m':-.1,'fs':1.6}])['H_risk_GL_m'] is None
    assert interpolate([{'head_GL_m':0.,'fs':1.6},{'head_GL_m':-.1,'fs':None}])['H_risk_GL_m'] is None
    print('PASS: Python 구문 / 입력 일치 / 채택12점 / 탐색·실패 구분 / 보간 / 부모 경로 / 예외 처리')

if __name__=='__main__':main()
