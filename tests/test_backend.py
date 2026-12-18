import ast
import asyncio
import copy
import json
import pytest
from fastapi.testclient import TestClient
from backend.compiler import compile_project,Invalid
from backend.simulator import Simulator
from backend.storage import Storage
from backend.app import app

def project(block=None):
    start={'type':'go_start','id':'start'}
    if block: start['next']={'block':block}
    return {'version':1,'name':'test','workspace':{'blocks':{'languageVersion':0,'blocks':[start]}}}
def wait(seconds=0.05): return {'type':'go_wait','id':'wait','fields':{'SECONDS':seconds}}

def test_codegen():
    result=compile_project(project(wait()))
    ast.parse(result['code'])
    assert 'robot.wait(0.05)' in result['code']
    assert 'finally:' in result['code'] and 'robot.close()' in result['code']

def test_free_walk_compile_save_and_mock(tmp_path):
    block={'type':'go_free_walk','id':'mode'}
    result=compile_project(project(block))
    assert [n['op'] for n in result['ir']]==['start','free_walk']
    assert 'robot.free_walk()' in result['code']
    saved=Storage(tmp_path).save(project(block))
    assert Storage(tmp_path).load(saved)==project(block)
    async def scenario():
        sim=Simulator();sim.start(result['ir'],result['steps']);await sim.task
        assert sim.snapshot()['robot']['motion_mode']=='歩行モード（モック）'
    asyncio.run(scenario())
    for invalid in ({'X':1}, {'SECONDS':1}):
        with pytest.raises(Invalid):compile_project(project({'type':'go_free_walk','id':'bad','fields':invalid}))

@pytest.mark.parametrize('value',[-1,11,'1',True,float('nan'),float('inf')])
def test_invalid_number(value):
    with pytest.raises(Invalid): compile_project(project(wait(value)))

@pytest.mark.parametrize('value',[0,21,1.5])
def test_repeat_bounds(value):
    with pytest.raises(Invalid): compile_project(project({'type':'go_repeat','id':'repeat','fields':{'TIMES':value}}))

def test_time_limit():
    with pytest.raises(Invalid): compile_project(project({'type':'go_repeat','id':'repeat','fields':{'TIMES':20},'inputs':{'DO':{'block':wait(10)}}}))

def test_instruction_limit():
    b=wait(0)
    for i in range(3): b={'type':'go_repeat','id':str(i),'fields':{'TIMES':20},'inputs':{'DO':{'block':b}}}
    with pytest.raises(Invalid): compile_project(project(b))

def test_disconnected_duplicate_unknown():
    p=project(wait());p['workspace']['blocks']['blocks'].append(wait())
    with pytest.raises(Invalid): compile_project(p)
    b=wait();b['id']='start'
    with pytest.raises(Invalid): compile_project(project(b))
    with pytest.raises(Invalid): compile_project(project({'id':'x','type':'python_exec'}))

def test_storage(tmp_path):
    store=Storage(tmp_path); p=project(wait()); key=store.save(p)
    assert store.load(key)==p
    assert store.list()==[{'id':key,'name':'test'}]
    with pytest.raises(ValueError): store.load('../secret')

def test_run_stop_complete_reset():
    async def scenario():
        s=Simulator();s.start(compile_project(project(wait(2)))['ir'])
        await asyncio.sleep(.02)
        with pytest.raises(ValueError): s.start([])
        await s.stop();assert s.status=='stopped' and not s.robot.state['moving']
        s.reset();assert s.status=='idle' and s.elapsed==0
        s.start(compile_project(project(wait(0)))['ir']);await s.task
        assert s.status=='completed'
    asyncio.run(scenario())

def test_pause_resume_progress_and_persisted_result(tmp_path):
    async def scenario():
        log_path=tmp_path/'execution.jsonl'
        sim=Simulator(log_path)
        compiled=compile_project(project(wait(1)))
        sim.start(compiled['ir'],compiled['steps'],compiled['duration'])
        await asyncio.sleep(.1)
        sim.pause()
        paused=sim.snapshot()
        assert paused['status']=='paused' and not paused['robot']['moving']
        assert paused['total_steps']==compiled['steps']
        await asyncio.sleep(.1)
        assert sim.elapsed==paused['elapsed'] or abs(sim.elapsed-paused['elapsed'])<.01
        with pytest.raises(ValueError):sim.start(compiled['ir'])
        sim.resume()
        await asyncio.sleep(.1)
        await sim.stop()
        assert sim.status=='stopped'
        record=json.loads(log_path.read_text().splitlines()[0])
        assert record['status']=='stopped'
        assert record['total_steps']==compiled['steps']
        sim.reset()
        sim.start(compile_project(project(wait(0)))['ir'])
        await sim.task
        assert sim.snapshot()['completed_steps']==sim.snapshot()['total_steps']
        assert json.loads(log_path.read_text().splitlines()[-1])['status']=='completed'
    asyncio.run(scenario())

def test_compiler_order_and_preview_metrics():
    first=wait(2);first['id']='first'
    first['next']={'block':{'type':'go_sit','id':'second'}}
    result=compile_project(project(first))
    assert [n['id'] for n in result['ir']]==['start','first','second']
    assert result['duration']==2 and result['steps']==3
    assert result['code'].index('robot.wait')<result['code'].index('robot.sit')

def test_api():
    with TestClient(app) as c:
        assert c.get('/api/health').json()=={'mode':'mock','hardware':False,'motion_enabled':False}
        assert c.post('/api/compile',json=project(wait())).status_code==200
        for bad in [None,[],{'code':'print(123)'},project({'id':'bad','type':'go_wait','fields':{'SECONDS':-1}})]:
            assert c.post('/api/compile',json=bad).status_code==422
        assert c.post('/api/compile',content='x'*500001).status_code==413
        assert c.post('/api/run',json=project(wait(2))).status_code==200
        assert c.post('/api/run',json=project(wait())).status_code==409
        assert c.post('/api/pause').json()['status']=='paused'
        assert c.post('/api/run',json=project(wait())).status_code==409
        assert c.post('/api/resume').json()['status']=='running'
        assert c.post('/api/stop').json()['status']=='stopped'
        assert c.post('/api/reset').json()['status']=='idle'
        assert c.post('/api/run',json=project(),headers={'Origin':'https://evil.example'}).status_code==403
