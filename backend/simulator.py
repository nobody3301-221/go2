"""Bounded mock-only IR runner. Never executes generated Python or real robot commands."""
import asyncio
import json
import time
from datetime import datetime, timezone
from pathlib import Path
from .adapter import RobotAdapter
from .robot_connection import MockRobotAdapter
from .ir_expr import EvalContext, ExpressionError, check_value, BreakLoop, StopProgram, StopProcess

class Simulator:
    def __init__(self, log_path=None, adapter_factory=MockRobotAdapter):
        self.log_path = Path(log_path) if log_path else None
        self.adapter_factory = adapter_factory
        self.task = None
        self.reset()

    def reset(self):
        self.robot: RobotAdapter = self.adapter_factory()
        self.status = 'idle'
        self.current = None
        self.elapsed = 0.0
        self.logs = []
        self.completed_steps = 0
        self.total_steps = 0
        self.estimated_duration = 0.0
        self.variables = {}
        self.variable_names = {}
        self.visible_variables = {}
        self.display_text = ''
        self.pause_event = asyncio.Event()
        self.pause_event.set()

    def snapshot(self):
        return dict(status=self.status, current=self.current, elapsed=round(self.elapsed, 2),
                    robot=self.robot.snapshot(), logs=self.logs[-200:],
                    completed_steps=self.completed_steps, total_steps=self.total_steps,
                    estimated_duration=self.estimated_duration,
                    variables=dict(self.variables), variable_names=dict(self.variable_names),
                    visible_variables=dict(self.visible_variables), display_text=self.display_text)

    def log(self, message):
        self.logs.append(dict(time=round(self.elapsed, 2), message=message))

    def _persist(self):
        if not self.log_path:
            return
        try:
            self.log_path.parent.mkdir(parents=True, exist_ok=True)
            record = {'time': datetime.now(timezone.utc).isoformat(), **self.snapshot()}
            with self.log_path.open('a', encoding='utf-8') as stream:
                stream.write(json.dumps(record, ensure_ascii=False) + '\n')
        except OSError:
            self.log('実行ログの保存に失敗しました')

    async def stop(self):
        if self.task and not self.task.done():
            self.task.cancel()
            try:
                await self.task
            except asyncio.CancelledError:
                pass
        self.robot.apply('stop', {})

    def pause(self):
        if self.status != 'running':
            raise ValueError('実行中のプログラムがありません')
        self.status = 'paused'
        self.pause_event.clear()
        self.robot.apply('stop', {})
        self.log('一時停止しました')

    def resume(self):
        if self.status != 'paused':
            raise ValueError('一時停止中のプログラムがありません')
        self.status = 'running'
        self.pause_event.set()
        self.log('再開しました')

    def start(self, ir, steps=None, duration=0):
        if self.task and not self.task.done():
            raise ValueError('すでに実行中です')
        self.reset()
        self.total_steps = steps if steps is not None else self._count(ir)
        self.estimated_duration = duration
        self.status = 'running'
        self.task = asyncio.create_task(self.run(ir))

    @classmethod
    def _count(cls, nodes):
        return sum(1 + max(cls._count(n['body']) * n['args'].get('TIMES', 5 if n['op']=='repeat_until' else 1),
                           cls._count(n.get('else_body', []))) for n in nodes)

    async def run(self, ir):
        started=time.monotonic()
        context=EvalContext(sensor=lambda name: self.robot.snapshot()['battery'] if name=='battery' else None,
                            clock=lambda:time.monotonic()-started)
        procedures={}
        async def execute(nodes,in_procedure=False):
            for node in nodes:
                if self.completed_steps>=1000:raise ExpressionError('命令数が1000を超えました')
                await self.pause_event.wait()
                self.current = node['id']
                op, args = node['op'], node['args']
                self.log(op)
                if op == 'repeat':
                    for _ in range(int(args['TIMES'])):
                        try:await execute(node['body'],in_procedure)
                        except BreakLoop:break
                elif op == 'repeat_until':
                    for _ in range(5):
                        await self.pause_event.wait()
                        if context.boolean(args['COND']):break
                        try:await execute(node['body'],in_procedure)
                        except BreakLoop:break
                    else:raise ExpressionError('条件が5回以内に成立しませんでした')
                elif op == 'forever':
                    while True:
                        await self.pause_event.wait()
                        await asyncio.sleep(0.01)
                        try:await execute(node['body'],in_procedure)
                        except BreakLoop:break
                elif op in ('if','if_else'):
                    await execute(node['body'] if context.boolean(args['COND']) else node.get('else_body',[]),in_procedure)
                elif op == 'break_loop':raise BreakLoop()
                elif op == 'stop_all':raise StopProgram()
                elif op == 'stop_this':raise StopProcess() if in_procedure else StopProgram()
                elif op == 'proc_def':procedures[args['PROC']]=(args['PARAM'],node['body'])
                elif op == 'proc_call':
                    if args['PROC'] not in procedures:raise ExpressionError('関数が未定義です')
                    param,body=procedures[args['PROC']]
                    argument=context.value(args['ARG']);old=context.variables[param]
                    context.variables[param]=argument
                    try:await execute(body,True)
                    except StopProcess:pass
                    finally:context.variables[param]=old
                elif op == 'wait_until':
                    deadline=time.monotonic()+3
                    while not context.boolean(args['COND']):
                        await self.pause_event.wait()
                        if time.monotonic()>=deadline:raise ExpressionError('条件待機が3秒を超えました')
                        await asyncio.sleep(0.05)
                elif op == 'start':
                    context.variables={key:([] if key in args.get('LISTS',[]) else 0) for key in args.get('VARS',{})}
                    self.variables=context.variables
                    self.variable_names=dict(args.get('VARS',{}))
                elif op in ('set_var','change_var','decrease_var'):
                    value=context.value(args['VALUE'])
                    if op=='set_var':context.variables[args['VAR']]=value
                    else:
                        current=context.variables[args['VAR']]
                        if type(current) not in (int,float) or type(value) not in (int,float):raise ExpressionError('増減には数値が必要です')
                        context.variables[args['VAR']]=check_value(current+(value if op=='change_var' else -value))
                    if args['VAR'] in self.visible_variables:
                        self.visible_variables[args['VAR']]=context.variables[args['VAR']]
                        self.log('変数 {} = {}'.format(self.variable_names.get(args['VAR'],args['VAR']),context.variables[args['VAR']]))
                elif op in ('show_var','hide_var'):
                    if op=='show_var':
                        self.visible_variables[args['VAR']]=context.variables[args['VAR']]
                        self.log('変数 {} = {}'.format(self.variable_names.get(args['VAR'],args['VAR']),context.variables[args['VAR']]))
                    else:
                        self.visible_variables.pop(args['VAR'],None)
                        self.log('変数 {} の表示を隠しました'.format(self.variable_names.get(args['VAR'],args['VAR'])))
                elif op.startswith('list_'):
                    value=context.list_action(op,args)
                    if op=='list_show' or args['VAR'] in self.visible_variables and op!='list_hide':
                        self.visible_variables[args['VAR']]=value
                        self.log('リスト {} = {}'.format(self.variable_names.get(args['VAR'],args['VAR']),value))
                    elif op=='list_hide':self.visible_variables.pop(args['VAR'],None)
                elif op in ('say','say_for'):
                    value=str(context.value(args['MESSAGE']))
                    if len(value)>200:raise ExpressionError('表示文字は200文字以内です')
                    self.display_text=value
                    self.log('画面表示: '+value)
                    if op=='say_for':
                        remaining=context.number(args['SECONDS'],0,10)
                        while remaining>0:
                            await self.pause_event.wait()
                            dt=min(.05,remaining);await asyncio.sleep(dt);remaining-=dt;self.elapsed+=dt
                        self.display_text=''
                elif op=='clear_say':self.display_text=''
                else:
                    resolved=dict(args)
                    if op in ('move','turn'):
                        resolved['SPEED']=context.number(args['SPEED'],0,1 if op=='move' else 90)
                        resolved['SECONDS']=context.number(args['SECONDS'],0,10)
                    elif op=='wait':resolved['SECONDS']=context.number(args['SECONDS'],0,10)
                    remaining = resolved.get('SECONDS', 0.12)
                    self.robot.apply(op, resolved)
                    while remaining > 0:
                        await self.pause_event.wait()
                        dt = min(0.05, remaining)
                        started = time.monotonic()
                        await asyncio.sleep(dt)
                        # Pause can happen during sleep. Do not apply movement after pause.
                        actual = min(dt, max(0, time.monotonic() - started))
                        if self.status == 'paused':
                            self.robot.apply('stop', {})
                            continue
                        self.robot.apply(op, resolved, actual)
                        self.elapsed += actual
                        remaining -= actual
                    self.robot.apply('stop', {})
                    if op == 'battery':
                        self.log('バッテリー: {}%'.format(self.robot.snapshot()['battery']))
                self.completed_steps += 1
        try:
            await asyncio.wait_for(execute(ir), 130)
            self.status = 'completed'
            self.log('実行完了')
        except (StopProgram, StopProcess):
            self.status='completed'
            self.log('終了ブロックで処理を終了しました')
        except asyncio.CancelledError:
            self.status = 'stopped'
            self.log('停止しました')
            raise
        except Exception as exc:
            self.status = 'error'
            self.log('シミュレーション実行エラー: {}'.format(str(exc)[:120]))
        finally:
            self.current = None
            self.robot.apply('stop', {})
            self._persist()
