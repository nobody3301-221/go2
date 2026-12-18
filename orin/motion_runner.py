"""Fixed, bounded Go2 SportClient runner for Python 3.8 on Orin.

It accepts one JSON IR program on stdin, then heartbeat/stop messages. No Python or
shell text from the browser is executed. A fresh state subscriber is required.
"""
import argparse
import json
import math
import os
import re
import sys
import threading
import time
from collections import deque
from datetime import datetime, timezone
from backend.ir_expr import EvalContext, ExpressionError, validate_expr, check_value, BreakLoop, StopProgram, StopProcess
from backend.gesture_policy import GESTURE_BUDGET_SECONDS, GESTURE_SDK_METHOD, contains_gesture

MAX_SECONDS = 20.0
MAX_STEPS = 100
MAX_SPEED = 0.2
MAX_TURN_DEG = 30.0
HEARTBEAT_SECONDS = 1.5
STATE_SECONDS = 1.0
MOVE_INTERVAL_SECONDS = 0.1
MODE_WAIT_SECONDS = 2.0

def confirmed_walk_mode():
    value = os.getenv('GO2_CONFIRMED_FREE_WALK_MODE', '')
    if not value.isdecimal() or len(value) > 5:
        return None
    mode = int(value)
    # 1002 was also observed when walking failed. A second explicit setting
    # prevents an accidental walk permission from the mode mapping alone.
    if (confirmed_walk_field() == 'error_code' and mode == 1002
            and os.getenv('GO2_ADMIN_CONFIRMED_WALK_ERROR_CODE_1002') != '1'):
        return None
    return mode if 0 <= mode <= 65535 else None

def confirmed_walk_field():
    value = os.getenv('GO2_CONFIRMED_FREE_WALK_FIELD', 'error_code')
    return value if value in ('mode', 'error_code') else None

def confirmed_gesture_state(name):
    value = os.getenv(name, '')
    if not value.isdecimal() or len(value) > 5:
        return None
    code = int(value)
    return code if 0 <= code <= 65535 else None

class Rejected(ValueError):
    pass

def number(value, low, high):
    if type(value) not in (int, float) or not math.isfinite(value) or not low <= value <= high:
        raise Rejected('実機用の数値上限を超えました')
    return value

def validate_ir(nodes):
    if not isinstance(nodes, list) or not nodes or len(nodes) > 200:
        raise Rejected('IR形式が不正です')
    ids = set()
    variables = {}
    list_ids = set()
    procedures = {}
    def walk(items, depth, inside_procedure=False, inside_loop=False):
        if depth > 40:
            raise Rejected('接続の深さが上限を超えました')
        steps = 0
        duration = 0.0
        for node in items:
            if not isinstance(node, dict) or set(node) not in ({'id', 'op', 'args', 'body'}, {'id', 'op', 'args', 'body', 'else_body'}):
                raise Rejected('命令形式が不正です')
            bid, op, args, body = node['id'], node['op'], node['args'], node['body']
            if not isinstance(bid, str) or not 1 <= len(bid) <= 100 or bid in ids:
                raise Rejected('命令IDが不正です')
            ids.add(bid)
            if len(ids) > 200:
                raise Rejected('ブロック数の上限を超えました')
            if not isinstance(args, dict) or not isinstance(body, list):
                raise Rejected('命令入力が不正です')
            if op == 'start':
                if depth or steps or body or set(args) not in (set(), {'VARS'}, {'VARS','LISTS'}):
                    raise Rejected('開始命令の位置が不正です')
                if 'VARS' in args:
                    definitions = args['VARS']
                    if not isinstance(definitions, dict) or len(definitions) > 50:
                        raise Rejected('変数定義が不正です')
                    for key, name in definitions.items():
                        if not isinstance(key,str) or not 1<=len(key)<=100 or not isinstance(name,str) or not 1<=len(name)<=40:
                            raise Rejected('変数定義が不正です')
                    variables.update(definitions)
                    if 'LISTS' in args:
                        values=args['LISTS']
                        if not isinstance(values,list) or len(values)>50 or len(set(values))!=len(values) or any(key not in variables for key in values):
                            raise Rejected('リスト定義が不正です')
                        list_ids.update(values)
                count, seconds = 0, 0
            elif op == 'repeat':
                if set(args) != {'TIMES'} or type(args['TIMES']) is not int:
                    raise Rejected('繰り返し回数が不正です')
                number(args['TIMES'], 1, 5)
                count, seconds = walk(body, depth + 1, inside_procedure, True)
                count *= args['TIMES']
                seconds *= args['TIMES']
            elif op in ('move', 'turn'):
                if set(args) != {'DIRECTION', 'SPEED', 'SECONDS'} or body:
                    raise Rejected('移動命令が不正です')
                allowed = ('forward', 'backward', 'left', 'right') if op == 'move' else ('left', 'right')
                if args['DIRECTION'] not in allowed:
                    raise Rejected('方向が不正です')
                for key, high in (('SPEED', MAX_SPEED if op == 'move' else MAX_TURN_DEG), ('SECONDS', 2)):
                    validate_expr(args[key], variables)
                    if not isinstance(args[key], dict):number(args[key], 0, high)
                seconds = 2 if isinstance(args['SECONDS'], dict) else args['SECONDS']
                count = 0
            elif op == 'wait':
                if set(args) != {'SECONDS'} or body:
                    raise Rejected('待機命令が不正です')
                validate_expr(args['SECONDS'], variables)
                seconds = 3 if isinstance(args['SECONDS'], dict) else number(args['SECONDS'], 0, 3)
                count = 0
            elif op in ('say','say_for','clear_say'):
                expected={'MESSAGE','SECONDS'} if op=='say_for' else {'MESSAGE'} if op=='say' else set()
                if set(args)!=expected or body:raise Rejected('画面表示命令が不正です')
                for key in expected:validate_expr(args[key],variables)
                seconds=3 if op=='say_for' and isinstance(args['SECONDS'],dict) else number(args['SECONDS'],0,3) if op=='say_for' else 0
                count=0
            elif op in ('if', 'if_else', 'repeat_until', 'wait_until'):
                if set(args) != {'COND'}:raise Rejected('条件命令が不正です')
                validate_expr(args['COND'], variables)
                body_count, body_seconds = walk(body, depth + 1, inside_procedure, inside_loop or op=='repeat_until') if op != 'wait_until' else (0,0)
                if op == 'wait_until' and body:raise Rejected('待機条件に処理を接続できません')
                count = body_count * (5 if op == 'repeat_until' else 1)
                seconds = body_seconds * (5 if op == 'repeat_until' else 1) + (3 if op == 'wait_until' else 0)
            elif op in ('set_var', 'change_var', 'decrease_var', 'show_var', 'hide_var'):
                if body or args.get('VAR') not in variables or args.get('VAR') in list_ids or set(args) != ({'VAR'} if op in ('show_var','hide_var') else {'VAR','VALUE'}):
                    raise Rejected('変数命令が不正です')
                if 'VALUE' in args:validate_expr(args['VALUE'], variables)
                count,seconds=0,0
            elif op in ('list_add','list_insert','list_set','list_delete','list_clear','list_show','list_hide'):
                expected={'VAR'} | ({'VALUE'} if op in ('list_add','list_insert','list_set') else set()) | ({'INDEX'} if op in ('list_insert','list_set','list_delete') else set())
                if body or set(args)!=expected or args.get('VAR') not in list_ids:raise Rejected('リスト命令が不正です')
                for key in expected-{'VAR'}:validate_expr(args[key],variables)
                count,seconds=0,0
            elif op in ('break_loop','stop_all','stop_this'):
                if args or body or op=='break_loop' and not inside_loop:raise Rejected('終了命令の位置が不正です')
                count,seconds=0,0
            elif op == 'proc_def':
                if depth != 0 or inside_procedure or set(args)!={'PROC','PARAM'} or body is None or args['PARAM'] not in variables or args['PARAM'] in list_ids:
                    raise Rejected('関数定義が不正です')
                proc=args['PROC']
                if not isinstance(proc,str) or not 1<=len(proc)<=100 or proc in procedures:raise Rejected('関数IDが不正です')
                body_count,body_seconds=walk(body,depth+1,True,False)
                procedures[proc]=(body_count,body_seconds)
                count,seconds=0,0
            elif op == 'proc_call':
                if inside_procedure or set(args)!={'PROC','ARG'} or body or args['PROC'] not in procedures:
                    raise Rejected('再帰または未定義の関数呼び出しはできません')
                validate_expr(args['ARG'],variables)
                count,seconds=procedures[args['PROC']]
            elif op in ('stand', 'free_walk', 'sit', 'stop', 'battery') or op in GESTURE_BUDGET_SECONDS:
                if args or body:
                    raise Rejected('命令入力が不正です')
                count, seconds = 0, GESTURE_BUDGET_SECONDS.get(op, 0)
            else:
                raise Rejected('未対応の命令です')
            if op == 'if_else':
                alternate = node.get('else_body')
                if not isinstance(alternate, list):raise Rejected('条件分岐が不正です')
                other_count,other_seconds=walk(alternate,depth+1,inside_procedure,inside_loop)
                count=max(count,other_count)
                seconds=max(seconds,other_seconds)
            elif 'else_body' in node:raise Rejected('余分な分岐があります')
            steps += 1 + count
            duration += seconds
            if steps > MAX_STEPS or duration > MAX_SECONDS:
                raise Rejected('実機実行は100命令・指定時間20秒以内です')
        return steps, duration
    if not isinstance(nodes[0], dict) or nodes[0].get('op') != 'start':
        raise Rejected('開始命令が必要です')
    return walk(nodes, 0)

def emit(event):
    print(json.dumps(event, ensure_ascii=False), flush=True)

class Signals:
    def __init__(self):
        self.stop = threading.Event()
        self.last_heartbeat = time.monotonic()
    def read(self):
        while True:
            line = sys.stdin.buffer.readline(256)
            if not line:
                self.stop.set()
                return
            try:
                item = json.loads(line)
                if item == {'kind': 'heartbeat'}:
                    self.last_heartbeat = time.monotonic()
                elif item == {'kind': 'stop'}:
                    self.stop.set()
            except (ValueError, TypeError):
                self.stop.set()
                return
    def check(self, last_state):
        if self.stop.is_set():
            raise Rejected('停止要求またはSSH切断')
        if time.monotonic() - self.last_heartbeat > HEARTBEAT_SECONDS:
            raise Rejected('監視信号が途絶えました')
        if last_state is None or time.monotonic() - last_state > STATE_SECONDS:
            raise Rejected('機体状態が古くなりました')

class State:
    def __init__(self):
        self.last_high = None
        self.mode = None
        self.error_code = None
        self.high_received_at = None
        self.last_low = None
        self.battery = None
        self.lock = threading.Lock()
        self.sequence = 0
        self.changes = deque(maxlen=128)
    def high(self, message):
        with self.lock:
            observed = time.monotonic()
            self.last_high = observed
            previous = (self.mode, self.error_code)
            value = getattr(message, 'mode', None)
            self.mode = value if type(value) is int else None
            code = getattr(message, 'error_code', None)
            self.error_code = code if type(code) is int else None
            self.high_received_at = datetime.now(timezone.utc).isoformat()
            self.sequence += 1
            if self.sequence == 1 or previous != (self.mode, self.error_code):
                height = getattr(message, 'body_height', None)
                self.changes.append({'kind': 'state_change', 'sequence': self.sequence,
                                     'mode': self.mode, 'error_code': self.error_code,
                                     'previous_mode': previous[0], 'previous_error_code': previous[1],
                                     'body_height': height if type(height) in (int, float) and math.isfinite(height) and 0 <= height <= 2 else None,
                                     'received_at': self.high_received_at,
                                     'observed_monotonic': round(observed, 6)})
    def low(self, message):
        battery = getattr(getattr(message, 'bms_state', None), 'soc', None)
        with self.lock:
            self.last_low = time.monotonic()
            self.battery = battery if type(battery) is int and 0 <= battery <= 100 else None
    def snapshot(self):
        with self.lock:
            return self.last_high, self.last_low, self.battery
    def mode_snapshot(self):
        with self.lock:
            field = confirmed_walk_field()
            return (self.mode if field == 'mode' else self.error_code if field == 'error_code' else None), self.last_high, self.high_received_at
    def status_snapshot(self):
        with self.lock:
            return self.mode, self.error_code, self.last_high, self.high_received_at
    def drain_changes(self):
        with self.lock:
            changes = list(self.changes)
            self.changes.clear()
            return changes

def emit_changes(state):
    for change in state.drain_changes():
        emit(change)

def mode_event(state, phase, expected=None):
    emit_changes(state)
    raw_mode, raw_code, seen, received_at = state.status_snapshot()
    field = confirmed_walk_field()
    mode = raw_mode if field == 'mode' else raw_code if field == 'error_code' else None
    emit({'kind': 'mode', 'phase': phase, 'mode': mode, 'expected': expected,
          'field': field, 'raw_mode': raw_mode, 'error_code': raw_code,
          'age_seconds': round(time.monotonic() - seen, 2) if seen is not None else None,
          'received_at': received_at, 'event_monotonic': round(time.monotonic(), 6)})

def stop_event(state, phase, reason, code=None):
    if state is not None:
        emit_changes(state)
    raw_mode, raw_code, seen, received_at = state.status_snapshot() if state is not None else (None, None, None, None)
    field = confirmed_walk_field()
    mode = raw_mode if field == 'mode' else raw_code if field == 'error_code' else None
    emit({'kind': 'stop_diagnostic', 'phase': phase, 'reason': reason, 'mode': mode,
          'field': field, 'raw_mode': raw_mode, 'error_code': raw_code,
          'sdk_code': code if type(code) is int else None,
          'age_seconds': round(time.monotonic() - seen, 2) if seen is not None else None,
          'received_at': received_at, 'halt_confirmed': False})

def call(client, name, *args):
    emit({'kind': 'diagnostic', 'phase': 'command_before', 'method': name})
    try:
        code = getattr(client, name)(*args)
    except Exception as exc:
        emit({'kind': 'diagnostic', 'phase': 'command_exception', 'method': name,
              'error_type': type(exc).__name__})
        sdk_code = getattr(exc, 'code', None)
        if type(sdk_code) is not int:
            sdk_code = getattr(exc, 'error_code', None)
        emit({'kind': 'sdk', 'method': name, 'code': sdk_code if type(sdk_code) is int else None})
        raise
    emit({'kind': 'sdk', 'method': name, 'code': code if type(code) is int else None})
    emit({'kind': 'diagnostic', 'phase': 'command_after', 'method': name})
    if type(code) is not int or code != 0:
        raise Rejected('SDKが命令を拒否しました: {} code={}'.format(name, code))
    return code

def final_stop(client, state=None, reason='program_end'):
    stop_event(state, 'before', reason)
    emit({'kind': 'diagnostic', 'phase': 'command_before', 'method': 'StopMove'})
    try:
        code = client.StopMove()
        emit({'kind': 'sdk', 'method': 'StopMove', 'code': code if type(code) is int else None})
        emit({'kind': 'diagnostic', 'phase': 'command_after', 'method': 'StopMove'})
        stop_event(state, 'after', reason, code)
        if type(code) is int and code == 0:
            return True, ''
        return False, '最終停止要求が失敗しました: code={}'.format(code)
    except Exception as exc:
        emit({'kind': 'diagnostic', 'phase': 'command_exception', 'method': 'StopMove',
              'error_type': type(exc).__name__})
        stop_event(state, 'after', reason)
        return False, '最終停止要求が失敗しました: {}'.format(type(exc).__name__)

def stop_move(client, state, reason):
    stop_event(state, 'before', reason)
    try:
        emit({'kind': 'diagnostic', 'phase': 'command_before', 'method': 'StopMove'})
        code = client.StopMove()
        emit({'kind': 'sdk', 'method': 'StopMove', 'code': code if type(code) is int else None})
        emit({'kind': 'diagnostic', 'phase': 'command_after', 'method': 'StopMove'})
        stop_event(state, 'after', reason, code)
        if type(code) is not int or code != 0:
            raise Rejected('SDKが命令を拒否しました: StopMove code={}'.format(code))
        return code
    except Rejected:
        raise
    except Exception as exc:
        emit({'kind': 'diagnostic', 'phase': 'command_exception', 'method': 'StopMove',
              'error_type': type(exc).__name__})
        stop_event(state, 'after', reason)
        raise

def execute_program(ir, client, state, signals, steps, gesture_client=None):
    done = 0
    started = time.monotonic()
    walk_ready = True
    seated_by_program = False
    context = EvalContext(sensor=lambda name: state.snapshot()[2] if name=='battery' else state.status_snapshot()[0 if name=='motion_mode' else 1],
                          clock=lambda: time.monotonic()-started)
    visible_variables = set()
    procedures = {}
    def check():
        emit_changes(state)
        high, low, battery = state.snapshot()
        signals.check(high)
        if low is None or time.monotonic() - low > STATE_SECONDS or battery is None or battery < 20:
            raise Rejected('バッテリー状態が不足または古くなりました')
        if time.monotonic() - started > MAX_SECONDS + 5:
            raise Rejected('Orin側の実行時間上限を超えました')
    def require_walk(expected, phase):
        check()
        observed, seen, _ = state.mode_snapshot()
        if expected is None or seen is None or time.monotonic() - seen > STATE_SECONDS or observed != expected:
            mode_event(state, phase, expected)
            if phase == 'move_rejected':
                raise Rejected('歩行可能モードを確認できないため移動を拒否しました')
            raise Rejected('動作中に歩行可能状態を確認できなくなりました。後続の移動を中断します')
    def wait(seconds, walk_mode=None):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            if walk_mode is None:check()
            else:require_walk(walk_mode, 'move_mode_lost')
            time.sleep(min(0.05, end - time.monotonic()))
        if walk_mode is not None:require_walk(walk_mode, 'move_mode_lost')
    def gesture(op):
        """Monitor a blocking SDK call; real execution uses a separate stop client."""
        result = {}
        finished = threading.Event()
        method = GESTURE_SDK_METHOD[op]
        budget = GESTURE_BUDGET_SECONDS[op]
        began = time.monotonic()
        def invoke():
            try:
                call(gesture_client or client, method)
            except Exception as exc:
                result['error'] = exc
            finally:
                finished.set()
        worker = threading.Thread(target=invoke, daemon=True)
        emit({'kind':'diagnostic','phase':'gesture_started','method':method})
        worker.start()
        try:
            while not finished.wait(0.05):
                check()
                if time.monotonic() - began > budget:
                    raise Rejected('{} の応答が実行時間上限を超えました'.format(method))
            check()
            if time.monotonic() - began > budget:
                raise Rejected('{} の応答が実行時間上限を超えました'.format(method))
            if 'error' in result:
                raise result['error']
            emit({'kind':'diagnostic','phase':'gesture_sdk_response_unconfirmed','method':method})
        except Exception:
            if worker.is_alive():
                try:
                    stop_move(client, state, 'gesture_interrupted')
                except Exception:
                    pass  # Preserve the original error; final_stop records another attempt.
                finished.wait(0.2)
            raise
        return began
    def await_gesture_state(op, began, expected, field):
        deadline = time.monotonic() + 1.0
        while time.monotonic() < deadline:
            check()
            raw_mode, raw_code, seen, _ = state.status_snapshot()
            observed = raw_code if field == 'error_code' else raw_mode
            if seen is not None and seen > began and observed == expected:
                emit({'kind':'diagnostic','phase':'gesture_dds_observed_unconfirmed',
                      'method':GESTURE_SDK_METHOD[op]})
                return
            time.sleep(0.05)
        raise Rejected('{} 後の確認済みDDS状態を受信できません。後続命令を中断しました'.format(GESTURE_SDK_METHOD[op]))
    def walk(items, in_procedure=False):
        nonlocal done, walk_ready, seated_by_program
        for node in items:
            check()
            op, args = node['op'], node['args']
            emit({'kind': 'current', 'id': node['id'], 'op': op, 'done': done, 'total': steps})
            if op == 'repeat':
                for _ in range(args['TIMES']):
                    try:walk(node['body'],in_procedure)
                    except BreakLoop:break
            elif op == 'repeat_until':
                for _ in range(5):
                    check()
                    if context.boolean(args['COND']):break
                    try:walk(node['body'],in_procedure)
                    except BreakLoop:break
                else:raise Rejected('条件が5回以内に成立しませんでした')
            elif op in ('if','if_else'):
                walk(node['body'] if context.boolean(args['COND']) else node.get('else_body',[]),in_procedure)
            elif op == 'break_loop':raise BreakLoop()
            elif op == 'stop_all':raise StopProgram()
            elif op == 'stop_this':raise StopProcess() if in_procedure else StopProgram()
            elif op == 'proc_def':
                procedures[args['PROC']]=(args['PARAM'],node['body'])
            elif op == 'proc_call':
                if args['PROC'] not in procedures:raise Rejected('関数が未定義です')
                param,body=procedures[args['PROC']]
                argument=context.value(args['ARG'])
                old=context.variables[param]
                context.variables[param]=argument
                try:walk(body,True)
                except StopProcess:pass
                finally:context.variables[param]=old
            elif op == 'wait_until':
                deadline=time.monotonic()+3
                while not context.boolean(args['COND']):
                    check()
                    if time.monotonic() >= deadline:raise Rejected('条件待機が3秒を超えました')
                    time.sleep(0.05)
            elif op == 'start':
                context.variables={key:([] if key in args.get('LISTS',[]) else 0) for key in args.get('VARS',{})}
                for key,name in args.get('VARS',{}).items():
                    emit({'kind':'variable','id':key,'name':name,'value':context.variables[key],'visible':False})
            elif op in ('set_var','change_var','decrease_var'):
                value=context.value(args['VALUE'])
                if op=='set_var':context.variables[args['VAR']]=value
                else:
                    current=context.variables[args['VAR']]
                    if type(current) not in (int,float) or type(value) not in (int,float):raise Rejected('増減には数値が必要です')
                    context.variables[args['VAR']]=check_value(current+(value if op=='change_var' else -value))
                emit({'kind':'variable','id':args['VAR'],'value':context.variables[args['VAR']],
                      'visible':args['VAR'] in visible_variables})
            elif op in ('show_var','hide_var'):
                if op=='show_var':visible_variables.add(args['VAR'])
                else:visible_variables.discard(args['VAR'])
                emit({'kind':'variable','id':args['VAR'],'value':context.variables[args['VAR']],'visible':op=='show_var'})
            elif op.startswith('list_'):
                if op=='list_show':visible_variables.add(args['VAR'])
                elif op=='list_hide':visible_variables.discard(args['VAR'])
                value=context.list_action(op,args)
                emit({'kind':'variable','id':args['VAR'],'value':value,
                      'visible':args['VAR'] in visible_variables})
            elif op == 'stand':
                mode_event(state, 'stand_before')
                try:
                    call(client, 'StandUp')
                finally:
                    mode_event(state, 'stand_after_request')
                mode_event(state, 'stand_sdk_response_unconfirmed')
            elif op == 'sit':
                call(client, 'StandDown')
            elif op in GESTURE_BUDGET_SECONDS:
                if os.getenv('GO2_ENABLE_GESTURES') != '1':
                    raise Rejected('新しい姿勢・ジェスチャー命令は管理者の追加許可が必要です')
                if gesture_client is None and client.__class__.__module__.startswith('unitree_sdk2py'):
                    raise Rejected('独立した停止用SDKクライアントがありません')
                if op == 'rise_sit':
                    if not seated_by_program:
                        raise Rejected('このプログラムで確認した座位からのみRiseSitを実行できます')
                    expected = confirmed_gesture_state('GO2_CONFIRMED_RISE_SIT_ERROR_CODE')
                    if expected is None:
                        raise Rejected('RiseSit後の状態コードが管理者未確認です')
                    if expected == confirmed_gesture_state('GO2_CONFIRMED_SIT_ERROR_CODE'):
                        raise Rejected('座位と立位をDDSで区別できないためRiseSitを拒否しました')
                else:
                    expected = confirmed_walk_mode()
                    if expected is None or not walk_ready:
                        raise Rejected('歩行状態を再確認してから姿勢・ジェスチャー命令を実行してください')
                    require_walk(expected, 'move_rejected')
                    if op == 'sdk_sit':
                        expected = confirmed_gesture_state('GO2_CONFIRMED_SIT_ERROR_CODE')
                        if expected is None:
                            raise Rejected('Sit後の状態コードが管理者未確認です')
                        if expected == confirmed_walk_mode():
                            raise Rejected('座位と歩行状態をDDSで区別できないためSitを拒否しました')
                began = gesture(op)
                walk_ready = False
                await_gesture_state(op, began, expected,
                                    'error_code' if op in ('sdk_sit','rise_sit') else confirmed_walk_field())
                if op == 'sdk_sit': seated_by_program = True
                elif op == 'rise_sit': seated_by_program = False
            elif op == 'free_walk':
                expected = confirmed_walk_mode()
                if expected is None:
                    raise Rejected('管理者が確認した歩行モード番号が未設定です')
                mode_event(state, 'before', expected)
                requested_at = time.monotonic()
                try:
                    call(client, 'FreeWalk')
                finally:
                    mode_event(state, 'free_walk_after_request', expected)
                mode_event(state, 'sdk_response_unconfirmed', expected)
                deadline = time.monotonic() + MODE_WAIT_SECONDS
                while time.monotonic() < deadline:
                    check()
                    observed, seen, _ = state.mode_snapshot()
                    if seen is not None and seen > requested_at and observed == expected:
                        mode_event(state, 'confirmed', expected)
                        walk_ready = True
                        break
                    time.sleep(0.05)
                else:
                    observed, seen, _ = state.mode_snapshot()
                    if seen is not None and seen > requested_at and time.monotonic() - seen <= STATE_SECONDS and observed != expected:
                        mode_event(state, 'mismatch', expected)
                        raise Rejected('歩行可能モードをDDSで確認できません。設定値={}、DDS受信値={}が一致しません。後続の移動を中断しました'.format(expected, observed))
                    mode_event(state, 'timeout', expected)
                    raise Rejected('歩行可能モードをDDSで確認できません。新しい一致するDDS状態を受信できず、後続の移動を中断しました')
            elif op in ('move', 'turn'):
                expected = confirmed_walk_mode()
                if expected is None:
                    raise Rejected('管理者が確認した歩行モード番号が未設定のため移動できません')
                if not walk_ready:
                    raise Rejected('姿勢・ジェスチャー後に歩行モードを再確認してください')
                require_walk(expected, 'move_rejected')
                mode_event(state, 'move_before', expected)
                if op == 'move':
                    speed = context.number(args['SPEED'], 0, MAX_SPEED)
                    direction = args['DIRECTION']
                    vx = speed * (1 if direction == 'forward' else -1) if direction in ('forward', 'backward') else 0
                    vy = speed * (1 if direction == 'left' else -1) if direction in ('left', 'right') else 0
                    vyaw = 0
                else:
                    vx = vy = 0
                    vyaw = math.radians(context.number(args['SPEED'], 0, MAX_TURN_DEG)) * (1 if args['DIRECTION'] == 'left' else -1)
                deadline = time.monotonic() + context.number(args['SECONDS'], 0, 2)
                try:
                    while time.monotonic() < deadline:
                        require_walk(expected, 'move_mode_lost')
                        call(client, 'Move', vx, vy, vyaw)
                        mode_event(state, 'move_sdk_response_unconfirmed', expected)
                        require_walk(expected, 'move_mode_lost')
                        wait(min(MOVE_INTERVAL_SECONDS, max(0, deadline - time.monotonic())), expected)
                    require_walk(expected, 'move_mode_lost')
                finally:
                    mode_event(state, 'move_after', expected)
                    original_error = sys.exc_info()[0] is not None
                    try:
                        stop_move(client, state, 'movement_end')
                    except Exception:
                        if not original_error:
                            raise
            elif op == 'wait':
                wait(context.number(args['SECONDS'], 0, 3))
            elif op in ('say','say_for'):
                value=str(context.value(args['MESSAGE']))
                if len(value)>200:raise Rejected('表示文字は200文字以内です')
                emit({'kind':'display','text':value})
                if op=='say_for':
                    wait(context.number(args['SECONDS'],0,3))
                    emit({'kind':'display','text':''})
            elif op=='clear_say':emit({'kind':'display','text':''})
            elif op == 'stop':
                stop_move(client, state, 'explicit_block')
            elif op == 'battery':
                emit({'kind': 'battery', 'value': state.snapshot()[2]})
            done += 1
            emit({'kind': 'progress', 'done': done, 'total': steps})
    try:walk(ir)
    except (StopProgram, StopProcess):pass

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--interface', required=True)
    args = parser.parse_args()
    if not re.fullmatch(r'[A-Za-z0-9_.:-]{1,32}', args.interface):
        raise SystemExit('invalid interface')
    first = sys.stdin.buffer.readline(100001)
    if len(first) > 100000:
        raise SystemExit('program too large')
    try:
        request = json.loads(first)
        if not isinstance(request, dict) or set(request) != {'kind', 'ir'} or request['kind'] != 'start':
            raise Rejected('開始要求が不正です')
        steps, duration = validate_ir(request['ir'])
        if contains_gesture(request['ir']) and os.getenv('GO2_ENABLE_GESTURES') != '1':
            raise Rejected('新しい姿勢・ジェスチャー命令は管理者の追加許可が必要です')
    except (ValueError, TypeError, KeyError) as exc:
        emit({'kind': 'result', 'status': 'rejected', 'message': str(exc), 'stop_command_sent': False, 'halt_confirmed': False})
        return
    signals = Signals()
    reader = threading.Thread(target=signals.read, daemon=True)
    reader.start()
    state = State()
    client = None
    gesture_client = None
    stop_sent = False
    status = 'error'
    message = ''
    program_completed = False
    stop_error = ''
    phase = 'sdk_import'
    try:
        from unitree_sdk2py.core.channel import ChannelFactoryInitialize, ChannelSubscriber
        from unitree_sdk2py.idl.unitree_go.msg.dds_ import SportModeState_, LowState_
        from unitree_sdk2py.go2.sport.sport_client import SportClient
        phase = 'dds_init'
        ChannelFactoryInitialize(0, args.interface)
        high = ChannelSubscriber('rt/sportmodestate', SportModeState_)
        high.Init(state.high, 10)
        low = ChannelSubscriber('rt/lf/lowstate', LowState_)
        low.Init(state.low, 10)
        phase = 'sdk_client_init'
        client = SportClient()
        client.SetTimeout(1.0)
        client.Init()
        if contains_gesture(request['ir']):
            # Blocking gesture RPCs have their own client; the short-timeout
            # client remains available for monitored StopMove requests.
            gesture_client = SportClient()
            gesture_client.SetTimeout(11.0)
            gesture_client.Init()
        phase = 'execute'
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            high_at, low_at, battery = state.snapshot()
            if high_at is not None and low_at is not None and battery is not None:
                break
            time.sleep(0.05)
        execute_program(request['ir'], client, state, signals, steps, gesture_client)
        program_completed = True
        status = 'completed'
    except (Rejected, ExpressionError) as exc:
        status = 'stopped' if signals.stop.is_set() else 'error'
        message = str(exc)
    except Exception as exc:
        emit({'kind': 'diagnostic', 'phase': 'dds_exception' if phase == 'dds_init' else
              'sdk_init_exception' if phase in ('sdk_import', 'sdk_client_init') else
              'python_exception', 'error_type': type(exc).__name__})
        message = '{}: Orin側で例外が発生しました'.format(type(exc).__name__)
    finally:
        if client is not None:
            stop_sent, stop_error = final_stop(client, state,
                                               'program_end' if program_completed else 'abnormal_end')
            if stop_error:
                status = 'error'
                message = '{} {}'.format(message, stop_error).strip()
        emit({'kind': 'result', 'status': status, 'message': message,
              'stop_command_sent': stop_sent, 'halt_confirmed': False,
              'program_completed': program_completed,
              'stop_request_failed': bool(stop_error)})

if __name__ == '__main__':
    main()
