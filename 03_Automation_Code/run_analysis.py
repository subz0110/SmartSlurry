"""새 실행 폴더에만 모델을 만드는 공개 진입점. 저장된 대표 모델은 읽거나 계산하지 않는다."""
from pathlib import Path
import argparse, getpass, os, json

def main():
    parser=argparse.ArgumentParser(description='Wu 기반 Case 1 새 모델 구축 및 선택적 계산')
    parser.add_argument('--run-name',required=True,help='영문·숫자·밑줄로 된 새 작업명')
    parser.add_argument('--port',type=int,default=10000,help='사용자가 켠 Input Remote Scripting 포트')
    parser.add_argument('--calculate',action='store_true',help='생략하면 구축·저장까지만 수행')
    args=parser.parse_args()
    import re
    if not re.fullmatch(r'[A-Za-z0-9_]+',args.run_name):parser.error('작업명은 영문·숫자·밑줄만 허용합니다.')
    import wu_trench_core as core
    core.ROOT=Path(__file__).resolve().parent/'runs'/args.run_name
    # 기존 실행과 대표 모델의 덮어쓰기를 방지한다. 오류 실행도 새 이름으로 검토 후 실행한다.
    core.ROOT.mkdir(parents=True,exist_ok=False)
    lock=Path(__file__).resolve().parent/'controller.lock'
    fd=os.open(lock,os.O_CREAT|os.O_EXCL|os.O_WRONLY)
    os.close(fd)
    study=None
    try:
        password=getpass.getpass('PLAXIS Remote Scripting 비밀번호: ')
        server,g=core.new_server('localhost',args.port,password=password,request_timeout=86400)
        # 연결된 Input의 미저장 작업은 사용자가 미리 저장해야 한다. build()는 새 프로젝트를 연다.
        study=core.Study(g,server,password,'1')
        study.build()
        if args.calculate:study.run()
        print('저장 완료:',study.S['stage'])
    finally:
        if study is not None:
            for phase in study.g.Phases[:]:phase.ShouldCalculate=False
            study.g.save(str(study.model))
        lock.unlink(missing_ok=True)

if __name__=='__main__':main()
