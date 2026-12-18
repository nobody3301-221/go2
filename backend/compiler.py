"""Strict Blockly JSON -> bounded IR -> readable Python. No code execution."""
import ast
import math
from .gesture_policy import GESTURE_BUDGET_SECONDS

class Invalid(ValueError):
    pass

def compile_project(project):
    if isinstance(project, dict) and isinstance(project.get('workspace'), dict):
        workspace = project['workspace']
        if 'variables' in workspace or _has_advanced(workspace.get('blocks')):
            from .advanced_compiler import compile_advanced
            return compile_advanced(project)
    def fail(message):
        raise Invalid(message)
    if not isinstance(project, dict) or set(project) != {'version', 'name', 'workspace'} or type(project['version']) is not int or project['version'] != 1:
        fail('プロジェクト形式またはバージョンが不正です')
    if not isinstance(project['name'], str) or not 1 <= len(project['name'].strip()) <= 80:
        fail('プロジェクト名は1〜80文字です')
    ws = project['workspace']
    if not isinstance(ws, dict) or set(ws) != {'blocks'}:
        fail('ワークスペース形式が不正です')
    root = ws['blocks']
    if not isinstance(root, dict) or set(root) - {'languageVersion', 'blocks'}:
        fail('ブロック形式が不正です')
    blocks = root.get('blocks')
    if not isinstance(blocks, list) or len(blocks) != 1 or blocks[0].get('type') != 'go_start':
        fail('「プログラム開始」を1つ置き、すべてのブロックを接続してください')
    ids = set()
    def walk(b, depth=0):
        if depth > 40 or len(ids) >= 200: fail('ブロックは200個、接続の深さは40段までです')
        if not isinstance(b, dict) or set(b) - {'type','id','x','y','fields','inputs','next'}: fail('未対応のブロック属性です')
        for coord in ('x','y'):
            if coord in b and (type(b[coord]) not in (int,float) or not math.isfinite(b[coord]) or abs(b[coord])>100000): fail('ブロック座標が不正です')
        bid = b.get('id')
        if not isinstance(bid,str) or not 1 <= len(bid) <= 100 or bid in ids: fail('ブロックIDが不正または重複しています')
        ids.add(bid)
        typ = b.get('type')
        specs = {'go_start':{},'go_stand':{},'go_free_walk':{},'go_sit':{},'go_sdk_sit':{},'go_rise_sit':{},'go_hello':{},'go_heart':{},'go_stop':{},'go_wait':{'SECONDS':(0,10)},'go_move':{'DIRECTION':['forward','backward','left','right'],'SECONDS':(0,10),'SPEED':(0,1)},'go_turn':{'DIRECTION':['left','right'],'SECONDS':(0,10),'SPEED':(0,90)},'go_repeat':{'TIMES':(1,20)},'go_battery':{}}
        if typ not in specs or (typ == 'go_start' and depth): fail('未対応のブロック、または開始ブロックの位置が不正です')
        fields = b.get('fields',{})
        if not isinstance(fields,dict) or set(fields) != set(specs[typ]): fail('入力欄が不足または不正です')
        for key, rule in specs[typ].items():
            v = fields[key]
            if isinstance(rule,list):
                if v not in rule: fail('方向が不正です')
            elif type(v) not in (int,float) or not math.isfinite(v) or not rule[0] <= v <= rule[1] or (key=='TIMES' and v != int(v)):
                fail(f'{key} の数値が範囲外です')
        inputs = b.get('inputs',{})
        if not isinstance(inputs,dict) or set(inputs) - ({'DO'} if typ=='go_repeat' else set()): fail('ブロック接続が不正です')
        def child(link):
            if not isinstance(link,dict) or set(link) != {'block'}: fail('接続先が不正です')
            return walk(link['block'],depth+1)
        body = child(inputs['DO']) if 'DO' in inputs else []
        node = {'id':bid,'op':typ[3:],'args':fields,'body':body}
        return [node] + (child(b['next']) if 'next' in b else [])
    ir = walk(blocks[0])
    def cost(nodes):
        count, seconds = 0,0
        for n in nodes:
            c,t = cost(n['body']); times = n['args'].get('TIMES',1)
            count += 1+c*times
            seconds += n['args'].get('SECONDS',0)+GESTURE_BUDGET_SECONDS.get(n['op'],0)+t*times
        return count,seconds
    steps,duration = cost(ir)
    if steps > 1000 or duration > 120: fail('実行は1000命令・合計120秒以内にしてください')
    code = generate(ir)
    ast.parse(code)
    return {'ir':ir,'code':code,'steps':steps,'duration':duration}

def _has_advanced(root):
    if not isinstance(root, dict): return False
    def inspect(value):
        if isinstance(value, dict):
            if value.get('type') in ('go_if','go_if_else','go_repeat_until','go_wait_until','go_forever','go_break_loop','go_stop_all','go_stop_this','go_show_var','go_hide_var','variables_set','math_change','go_change_down','go_proc_def','go_proc_call','go_say','go_say_for','go_clear_say') or str(value.get('type','')).startswith('go_list_'):
                return True
            if any(key in value for key in ('SPEED_VALUE','SECONDS_VALUE')): return True
            return any(inspect(item) for item in value.values())
        if isinstance(value, list): return any(inspect(item) for item in value)
        return False
    return inspect(root)

def generate(nodes):
    def emit(items,level):
        lines=[]; pad='    '*level
        for n in items:
            op,a=n['op'],n['args']
            if op=='start': continue
            if op=='repeat':
                lines.append(pad+f"for _ in range({int(a['TIMES'])}):")
                lines.extend(emit(n['body'],level+1) or [pad+'    pass'])
            elif op in ('move','turn'):
                lines.append(pad+f"robot.{op}({a['DIRECTION']!r}, {a['SPEED']}, {a['SECONDS']})")
            elif op=='wait': lines.append(pad+f"robot.wait({a['SECONDS']})")
            elif op=='battery': lines.append(pad+'print(robot.battery())')
            else: lines.append(pad+f'robot.{op}()')
        return lines
    return '\n'.join(['# Go2 Block Studio — mock only','from go2_runtime import MockRobot','','robot = MockRobot()','try:']+(emit(nodes,1) or ['    pass'])+['finally:','    robot.stop()','    robot.close()',''])
