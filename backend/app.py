import json
import os
import hmac
from pathlib import Path
from contextlib import asynccontextmanager
from fastapi import FastAPI,Request,HTTPException
from fastapi.staticfiles import StaticFiles
from .compiler import compile_project,Invalid
from .simulator import Simulator
from .storage import Storage
from .connection_service import ConnectionService
from .robot_connection import ConnectionErrorCode
from .ssh_diagnostic import inspect_control_sockets
from .motion_service import RealExecutionService
from .local_sdk import inspect_local_sdk
from orin.motion_runner import validate_ir, Rejected
from .gesture_policy import contains_gesture

ROOT=Path(__file__).resolve().parent.parent
sim=Simulator(ROOT/'data'/'execution.jsonl'); storage=Storage(ROOT/'data'); connection=ConnectionService(ROOT/'data'/'connection.jsonl')
motion=RealExecutionService(connection, ROOT/'data'/'real_execution.jsonl')
def motion_available():
    return (connection.mode == 'local' and os.getenv('GO2_ENABLE_LOCAL_MOTION') == '1'
            and os.getenv('GO2_ENABLE_MOTION') == '1' and bool(os.getenv('GO2_MOTION_TOKEN')))
@asynccontextmanager
async def lifespan(app):
    yield
    await motion.stop()
    await sim.stop()
    connection.ssh.close()
    connection.local.close()
app=FastAPI(title='Go2 Block Studio',lifespan=lifespan)
@app.middleware('http')
async def limits(request,call_next):
    if request.method in ('POST','PUT'):
        origin=request.headers.get('origin')
        if origin and origin not in ('http://localhost:8000','http://127.0.0.1:8000','http://localhost:5173','http://127.0.0.1:5173'):
            from fastapi.responses import JSONResponse
            return JSONResponse({'detail':'許可されていないOriginです'},403)
    return await call_next(request)
async def project(request):
    data=bytearray()
    async for chunk in request.stream():
        data.extend(chunk)
        if len(data)>500_000: raise HTTPException(413,'ファイルは500KB以内です')
    try:
        p=json.loads(data); result=compile_project(p); return p,result
    except (ValueError,TypeError,KeyError,AttributeError,RecursionError) as e:
        raise HTTPException(422,str(e) if isinstance(e,Invalid) else '不正なJSONデータです')
@app.get('/api/health')
def health(): return {'mode':connection.mode,'hardware':connection.mode in ('ssh','unitree','local'),'motion_enabled':motion_available()}
@app.get('/api/connection')
def connection_status(): return connection.status()
@app.post('/api/connection/mode')
async def connection_mode(request:Request):
    try:
        body=await request.json()
        if not isinstance(body,dict) or set(body)-{'mode','interface','host','user'}: raise ConnectionErrorCode('INVALID_REQUEST','接続設定が不正です')
        if sim.status in ('running','paused') or motion.active(): raise HTTPException(409,'実行中はモードを変更できません')
        return await connection.select(body.get('mode'),body.get('interface'),body.get('host'),body.get('user'))
    except ConnectionErrorCode as exc:
        connection.log('connection_error',exc.code,str(exc))
        raise HTTPException(422,{'code':exc.code,'message':str(exc)})
    except (ValueError,TypeError): raise HTTPException(422,'接続設定が不正です')
@app.post('/api/connection/disconnect')
async def connection_disconnect():
    if motion.active(): raise HTTPException(409,'実機実行中は切断できません。先に停止を要求してください')
    return await connection.disconnect()
@app.get('/api/connection/ssh-diagnostic')
def ssh_diagnostic():
    result=inspect_control_sockets()
    result['authentication'] = '状態受信で確認済み' if connection.mode=='ssh' and connection.ssh.telemetry()['connected'] else '未確認'
    return result
@app.get('/api/connection/local-diagnostic')
async def local_diagnostic():
    result = await inspect_local_sdk()
    result['dds_receiving'] = connection.mode == 'local' and connection.local.telemetry()['connected']
    return result
@app.post('/api/connection/stop-request')
async def stop_request():
    connection.request_stop()
    await motion.stop()
    await sim.stop()
    return connection.status()
@app.post('/api/compile')
async def compile(request:Request): return (await project(request))[1]
@app.post('/api/projects')
async def save(request:Request): return {'id':storage.save((await project(request))[0])}
@app.get('/api/projects')
def listing(): return storage.list()
@app.get('/api/projects/{key}')
def load(key:str):
    try: return storage.load(key)
    except (ValueError,FileNotFoundError): raise HTTPException(404,'保存データが見つかりません')
@app.post('/api/run')
async def run(request:Request):
    _,result=await project(request)
    if connection.mode != 'mock': raise HTTPException(403,'実機モードではブロック実行を禁止しています')
    if motion.active(): raise HTTPException(409,'実機プログラムを実行中です')
    if connection.stop_requested: raise HTTPException(409,'停止要求中です。リセットしてから実行してください')
    try: sim.start(result['ir'],result['steps'],result['duration'])
    except ValueError as e: raise HTTPException(409,str(e))
    return sim.snapshot()
@app.get('/api/state')
def state(): return sim.snapshot()
@app.get('/api/real-state')
def real_state():
    return {'available': motion_available(), **motion.snapshot()}
@app.post('/api/run-real')
async def run_real(request:Request):
    if not motion_available(): raise HTTPException(403,'実機実行は管理者が有効化していません')
    data=bytearray()
    async for chunk in request.stream():
        data.extend(chunk)
        if len(data)>500_000: raise HTTPException(413,'プログラムが大きすぎます')
    try:
        body=json.loads(data)
        if not isinstance(body,dict) or set(body)!={'project','approval_token'}: raise ValueError()
        token=body['approval_token']
        expected=os.getenv('GO2_MOTION_TOKEN','')
        if not isinstance(token,str) or not hmac.compare_digest(token,expected):
            raise HTTPException(403,'運営者の承認が必要です')
        result=compile_project(body['project'])
        steps,_=validate_ir(result['ir'])
        if contains_gesture(result['ir']) and os.getenv('GO2_ENABLE_GESTURES') != '1':
            raise HTTPException(403,'Sit・RiseSit・Hello・Heartの実機実行は管理者の追加許可が必要です')
    except HTTPException: raise
    except (ValueError,TypeError,KeyError,AttributeError,RecursionError) as exc:
        raise HTTPException(422,str(exc) if isinstance(exc,(Invalid,Rejected)) else '実機プログラムが不正です')
    if sim.status in ('running','paused'): raise HTTPException(409,'モックプログラムを実行中です')
    if connection.stop_requested: raise HTTPException(409,'停止要求中です。リセットしてください')
    try: return await motion.start(result['ir'],steps)
    except ValueError as exc: raise HTTPException(409,str(exc))
@app.post('/api/real-stop')
async def real_stop(): return await motion.stop()
@app.post('/api/stop')
async def stop():
    await motion.stop()
    await sim.stop()
    return sim.snapshot()
@app.post('/api/pause')
async def pause():
    try: sim.pause()
    except ValueError as e: raise HTTPException(409,str(e))
    return sim.snapshot()
@app.post('/api/resume')
async def resume():
    try: sim.resume()
    except ValueError as e: raise HTTPException(409,str(e))
    return sim.snapshot()
@app.post('/api/reset')
async def reset():
    await motion.stop()
    await sim.stop(); sim.reset(); connection.stop_requested=False; return sim.snapshot()
if (ROOT/'dist').exists(): app.mount('/',StaticFiles(directory=ROOT/'dist',html=True),name='frontend')
