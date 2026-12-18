"""Blockly variables and expressions to bounded IR. Legacy projects use compiler.py."""
import ast
import math
from .compiler import Invalid
from .ir_expr import validate_expr, ExpressionError
from .gesture_policy import GESTURE_BUDGET_SECONDS


def compile_advanced(project):
    def fail(message): raise Invalid(message)
    if set(project) != {'version','name','workspace'} or project['version'] != 1 or type(project['version']) is not int:
        fail('プロジェクト形式が不正です')
    if not isinstance(project['name'],str) or not 1 <= len(project['name'].strip()) <= 80: fail('プロジェクト名が不正です')
    ws=project['workspace']
    if set(ws)-{'blocks','variables'} or not isinstance(ws.get('blocks'),dict):fail('ワークスペース形式が不正です')
    definitions=ws.get('variables',[])
    if not isinstance(definitions,list) or len(definitions)>50:fail('変数は50個までです')
    variables={};lists=set();procedures=set()
    for item in definitions:
        if not isinstance(item,dict) or set(item)-{'id','name','type'} or not isinstance(item.get('id'),str) or not isinstance(item.get('name'),str):fail('変数定義が不正です')
        key,name=item['id'],item['name']
        if not 1<=len(key)<=100 or not 1<=len(name)<=40 or key in variables:fail('変数IDまたは名前が不正です')
        if item.get('type')=='procedure':procedures.add(key)
        else:variables[key]=name
        if item.get('type')=='list':lists.add(key)
        elif item.get('type','') not in ('',None,'procedure'):fail('未対応の変数型です')
    root=ws['blocks']
    if set(root)-{'languageVersion','blocks'} or not isinstance(root.get('blocks'),list) or len(root['blocks'])!=1 or not isinstance(root['blocks'][0],dict) or root['blocks'][0].get('type')!='go_start':
        fail('「プログラム開始」を1つ置き、すべて接続してください')
    seen=set()
    def block(raw,depth):
        if depth>40 or not isinstance(raw,dict) or set(raw)-{'type','id','x','y','fields','inputs','next'}:fail('ブロック形式または深さが不正です')
        bid=raw.get('id')
        if not isinstance(bid,str) or not 1<=len(bid)<=100 or bid in seen or len(seen)>=200:fail('ブロックIDまたは数が不正です')
        seen.add(bid)
        for key in ('x','y'):
            if key in raw and (type(raw[key]) not in (int,float) or not math.isfinite(raw[key]) or abs(raw[key])>100000):fail('座標が不正です')
        fields=raw.get('fields',{});inputs=raw.get('inputs',{})
        if not isinstance(fields,dict) or not isinstance(inputs,dict):fail('入力欄が不正です')
        return raw['type'],bid,fields,inputs
    def linked(link,depth,expression=False,in_loop=False,in_proc=False):
        if not isinstance(link,dict) or set(link)-{'block','shadow'} or not link:fail('接続先が不正です')
        target=link.get('block',link.get('shadow'))
        return expr(target,depth) if expression else statements(target,depth,in_loop,in_proc)
    def var(fields):
        ref=fields.get('VAR')
        key=ref.get('id') if isinstance(ref,dict) and set(ref)=={'id'} else ref
        if not isinstance(key,str) or key not in variables:fail('未定義の変数です')
        return key
    def expr(raw,depth):
        typ,bid,fields,inputs=block(raw,depth)
        if 'next' in raw:fail('式の接続が不正です')
        def value(key):
            if key not in inputs:fail('式の入力が不足しています')
            return linked(inputs[key],depth+1,True)
        if typ=='math_number' and set(fields)=={'NUM'} and not inputs: result=fields['NUM']
        elif typ=='text' and set(fields)=={'TEXT'} and not inputs:result=fields['TEXT']
        elif typ=='logic_boolean' and set(fields)=={'BOOL'} and not inputs:
            if fields['BOOL'] not in ('TRUE','FALSE'):fail('真偽値が不正です')
            result=fields['BOOL']=='TRUE'
        elif typ=='variables_get' and set(fields)=={'VAR'} and not inputs:result={'kind':'var','id':var(fields)}
        elif typ in ('math_arithmetic','logic_compare','logic_operation') and set(fields)=={'OP'} and set(inputs)=={'A','B'}:
            result={'kind':{'math_arithmetic':'binary','logic_compare':'compare','logic_operation':'logic'}[typ],
                    'op':fields['OP'],'left':value('A'),'right':value('B')}
        elif typ=='math_modulo' and not fields and set(inputs)=={'DIVIDEND','DIVISOR'}:
            result={'kind':'binary','op':'MODULO','left':value('DIVIDEND'),'right':value('DIVISOR')}
        elif typ in ('go_math_min','go_math_max','go_random','go_text_join','go_text_contains') and not fields and set(inputs)=={'A','B'}:
            kind={'go_math_min':'binary','go_math_max':'binary','go_random':'random','go_text_join':'text_join','go_text_contains':'text_contains'}[typ]
            result={'kind':kind,'left':value('A'),'right':value('B')}
            if typ in ('go_math_min','go_math_max'):result['op']='MIN' if typ=='go_math_min' else 'MAX'
        elif typ in ('go_text_length','go_text_char','go_to_text','go_to_number') and not fields:
            required={'go_text_length':{'VALUE'},'go_text_char':{'VALUE','INDEX'},'go_to_text':{'VALUE'},'go_to_number':{'VALUE'}}[typ]
            if set(inputs)!=required:fail('文字列入力が不正です')
            result={'kind':typ[3:],'value':value('VALUE')}
            if 'INDEX' in required:result['index']=value('INDEX')
        elif typ=='logic_negate' and not fields and set(inputs)=={'BOOL'}:result={'kind':'unary','op':'NOT','value':value('BOOL')}
        elif typ=='math_single' and set(fields)=={'OP'} and set(inputs)=={'NUM'}:
            op={'ROOT':'SQRT','ABS':'ABS','NEG':'NEG'}.get(fields['OP'])
            if op is None:fail('未対応の計算です')
            result={'kind':'unary','op':op,'value':value('NUM')}
        elif typ=='math_round' and fields.get('OP')=='ROUND' and set(inputs)=={'NUM'}:result={'kind':'unary','op':'ROUND','value':value('NUM')}
        elif typ in ('go_list_get','go_list_length','go_list_contains') and set(fields)=={'VAR'}:
            key=var(fields)
            if key not in lists:fail('リスト型の変数が必要です')
            required={'go_list_get':{'INDEX'},'go_list_length':set(),'go_list_contains':{'VALUE'}}[typ]
            if set(inputs)!=required:fail('リストの入力が不正です')
            result={'kind':typ[3:],'id':key}
            if 'INDEX' in required:result['index']=value('INDEX')
            if 'VALUE' in required:result['value']=value('VALUE')
        elif typ in ('go_battery_value','go_elapsed_value') and not fields and not inputs:
            result={'kind':'sensor','name':'battery' if typ=='go_battery_value' else 'elapsed'}
        else:fail('未対応の式です')
        try:validate_expr(result,variables)
        except ExpressionError as error:fail(str(error))
        return result
    def statements(raw,depth=0,in_loop=False,in_proc=False):
        typ,bid,fields,inputs=block(raw,depth)
        body=[];else_body=None
        if typ=='go_start':
            if depth or fields or inputs:fail('開始ブロックが不正です')
            op,args='start',({'VARS':variables,'LISTS':sorted(lists)} if variables else {})
        elif typ in ('go_stand','go_free_walk','go_sit','go_sdk_sit','go_rise_sit','go_hello','go_heart','go_stop','go_battery'):
            if fields or inputs:fail('命令入力が不正です')
            op,args=typ[3:],{}
        elif typ in ('go_move','go_turn','go_wait'):
            fixed={'go_move':{'DIRECTION','SPEED','SECONDS'},'go_turn':{'DIRECTION','SPEED','SECONDS'},'go_wait':{'SECONDS'}}[typ]
            if set(fields)!=fixed or set(inputs)-{'SPEED_VALUE','SECONDS_VALUE'} or typ=='go_wait' and 'SPEED_VALUE' in inputs:fail('動作入力が不正です')
            op,args=typ[3:],dict(fields)
            if 'DIRECTION' in args and args['DIRECTION'] not in (('left','right') if op=='turn' else ('forward','backward','left','right')):fail('方向が不正です')
            for key in ('SPEED','SECONDS'):
                if key+'_VALUE' in inputs:args[key]=linked(inputs[key+'_VALUE'],depth+1,True)
        elif typ=='go_repeat':
            if set(fields)!={'TIMES'} or set(inputs)-{'DO'}:fail('繰り返しが不正です')
            op,args='repeat',{'TIMES':fields['TIMES']}
            if 'DO' in inputs:body=linked(inputs['DO'],depth+1,in_loop=True,in_proc=in_proc)
        elif typ=='go_forever':
            if fields or set(inputs)-{'DO'}:fail('繰り返しが不正です')
            op,args='forever',{}
            if 'DO' in inputs:body=linked(inputs['DO'],depth+1,in_loop=True,in_proc=in_proc)
        elif typ in ('go_break_loop','go_stop_all','go_stop_this'):
            if fields or inputs:fail('終了命令が不正です')
            if typ=='go_break_loop' and not in_loop:fail('繰り返しの外では抜けられません')
            op,args=typ[3:],{}
        elif typ in ('go_if','go_if_else','go_repeat_until','go_wait_until'):
            allowed={'go_if':{'COND','DO'},'go_if_else':{'COND','DO','ELSE'},'go_repeat_until':{'COND','DO'},'go_wait_until':{'COND'}}[typ]
            if fields or set(inputs)-allowed or 'COND' not in inputs:fail('条件の接続が不正です')
            op,args=typ[3:],{'COND':linked(inputs['COND'],depth+1,True)}
            if 'DO' in inputs:body=linked(inputs['DO'],depth+1,in_loop=in_loop or typ=='go_repeat_until',in_proc=in_proc)
            if typ=='go_if_else':else_body=linked(inputs['ELSE'],depth+1,in_loop=in_loop,in_proc=in_proc) if 'ELSE' in inputs else []
        elif typ in ('variables_set','math_change','go_change_down','go_show_var','go_hide_var'):
            if set(fields)!={'VAR'}:fail('変数の指定が不正です')
            key=var(fields)
            if key in lists:fail('通常の変数命令にリストを指定できません')
            if typ in ('go_show_var','go_hide_var'):
                if inputs:fail('表示ブロックが不正です')
                op,args=('show_var' if typ=='go_show_var' else 'hide_var'),{'VAR':key}
            else:
                name='VALUE' if typ=='variables_set' else 'DELTA'
                if set(inputs)!={name}:fail('変数の値が不足しています')
                op={'variables_set':'set_var','math_change':'change_var','go_change_down':'decrease_var'}[typ]
                args={'VAR':key,'VALUE':linked(inputs[name],depth+1,True)}
        elif typ in ('go_list_add','go_list_insert','go_list_set','go_list_delete','go_list_clear','go_list_show','go_list_hide'):
            if set(fields)!={'VAR'}:fail('リストの指定が不正です')
            key=var(fields)
            if key not in lists:fail('リスト型の変数が必要です')
            required={'go_list_add':{'VALUE'},'go_list_insert':{'INDEX','VALUE'},'go_list_set':{'INDEX','VALUE'},
                      'go_list_delete':{'INDEX'},'go_list_clear':set(),'go_list_show':set(),'go_list_hide':set()}[typ]
            if set(inputs)!=required:fail('リストの入力が不正です')
            op,args=typ[3:],{'VAR':key}
            for key_name in required:args[key_name]=linked(inputs[key_name],depth+1,True)
        elif typ=='go_proc_def':
            if set(fields)!={'PROC','PARAM'} or set(inputs)-{'DO'}:fail('関数定義が不正です')
            ref=fields['PROC'];proc=ref.get('id') if isinstance(ref,dict) and set(ref)=={'id'} else ref
            if proc not in procedures:fail('関数名が不正です')
            param=var({'VAR':fields['PARAM']})
            if param in lists:fail('関数引数にリストは使えません')
            op,args='proc_def',{'PROC':proc,'PARAM':param}
            if 'DO' in inputs:body=linked(inputs['DO'],depth+1,in_proc=True)
        elif typ=='go_proc_call':
            if set(fields)!={'PROC'} or set(inputs)!={'ARG'}:fail('関数呼び出しが不正です')
            ref=fields['PROC'];proc=ref.get('id') if isinstance(ref,dict) and set(ref)=={'id'} else ref
            if proc not in procedures:fail('関数名が不正です')
            op,args='proc_call',{'PROC':proc,'ARG':linked(inputs['ARG'],depth+1,True)}
        elif typ in ('go_say','go_say_for','go_clear_say'):
            required={'go_say':{'MESSAGE'},'go_say_for':{'MESSAGE','SECONDS'},'go_clear_say':set()}[typ]
            if fields or set(inputs)!=required:fail('画面表示の入力が不正です')
            op,args=typ[3:],{key:linked(inputs[key],depth+1,True) for key in required}
        else:fail('未対応のブロックです')
        for key in ('SPEED','SECONDS','TIMES'):
            if key not in args:continue
            try:validate_expr(args[key],variables)
            except ExpressionError as error:fail(str(error))
            value=args[key]
            if not isinstance(value,dict):
                low,high={'SPEED':(0,1 if op=='move' else 90),'SECONDS':(0,10),'TIMES':(1,20)}[key]
                if type(value) not in (int,float) or not low<=value<=high or key=='TIMES' and value!=int(value):fail('{} の数値が範囲外です'.format(key))
        node={'id':bid,'op':op,'args':args,'body':body}
        if else_body is not None:node['else_body']=else_body
        return [node]+(linked(raw['next'],depth+1,in_loop=in_loop,in_proc=in_proc) if 'next' in raw else [])
    ir=statements(root['blocks'][0])
    proc_cost={}
    def cost(nodes,inside_procedure=False):
        steps=duration=0
        for node in nodes:
            op,args=node['op'],node['args']
            if op=='proc_def':
                if inside_procedure or args['PROC'] in proc_cost:fail('関数定義の位置または重複が不正です')
                proc_cost[args['PROC']]=cost(node['body'],True)
                steps+=1
                continue
            if op=='proc_call':
                if inside_procedure or args['PROC'] not in proc_cost:fail('再帰・未定義の関数呼び出しはできません')
                a,t=proc_cost[args['PROC']]
                steps+=1+a;duration+=t
                continue
            if op=='forever':
                a,t=cost(node['body'],inside_procedure)
                steps+=1+min(900,a*100)
                duration+=min(120,t*100)
                continue
            a,t=cost(node['body'],inside_procedure);b,u=cost(node.get('else_body',[]),inside_procedure)
            repeats=args['TIMES'] if op=='repeat' else 5 if op=='repeat_until' else 1
            steps+=1+max(a*repeats,b)
            seconds=args.get('SECONDS',0)
            maximum={'move':2,'turn':2,'wait':10,'say_for':3}.get(op,GESTURE_BUDGET_SECONDS.get(op,0))
            duration+=(seconds if type(seconds) in (int,float) else maximum)+max(t*repeats,u)+(3 if op=='wait_until' else 0)
        return steps,duration
    steps,duration=cost(ir)
    if steps>1000 or duration>120:fail('実行は1000命令・合計120秒以内です')
    code=generate(ir)
    ast.parse(code)
    return {'ir':ir,'code':code,'steps':steps,'duration':duration}


def generate(nodes):
    variables=nodes[0]['args'].get('VARS',{})
    lists=set(nodes[0]['args'].get('LISTS',[]))
    def proc_name(key):return 'proc_'+key.encode('utf-8').hex()
    def value(item):
        if not isinstance(item,dict):return repr(item)
        kind=item['kind']
        if kind=='var':return 'vars[{}]'.format(repr(item['id']))
        if kind=='list_get':return 'vars[{}][int({})-1]'.format(repr(item['id']),value(item['index']))
        if kind=='list_length':return 'len(vars[{}])'.format(repr(item['id']))
        if kind=='list_contains':return '({} in vars[{}])'.format(value(item['value']),repr(item['id']))
        if kind=='sensor':return 'robot.battery()' if item['name']=='battery' else 'elapsed()'
        if kind in ('text_join','text_contains','random'):
            left,right=value(item['left']),value(item['right'])
            if kind=='text_join':return '({} + {})'.format(left,right)
            if kind=='text_contains':return '({} in {})'.format(right,left)
            return 'random.uniform({}, {})'.format(left,right)
        if kind in ('text_length','text_char','to_text','to_number'):
            item_value=value(item['value'])
            return {'text_length':'len({})','to_text':'str({})','to_number':'float({})','text_char':'({})[int({})-1]' }[kind].format(item_value,*([value(item['index'])] if kind=='text_char' else []))
        if kind=='unary':
            inner=value(item['value'])
            return {'NOT':'(not {})','ABS':'abs({})','ROUND':'round({})','SQRT':'math.sqrt({})','NEG':'(-{})'}[item['op']].format(inner)
        left,right=value(item['left']),value(item['right'])
        if kind=='binary':
            op={'ADD':'+','MINUS':'-','MULTIPLY':'*','DIVIDE':'/','MODULO':'%','POWER':'**'}.get(item['op'])
            return ('{}({}, {})'.format(item['op'].lower(),left,right) if op is None else '({} {} {})'.format(left,op,right))
        op={'EQ':'==','NEQ':'!=','GT':'>','LT':'<','GTE':'>=','LTE':'<=','AND':'and','OR':'or'}[item['op']]
        return '({} {} {})'.format(left,op,right)
    def emit(items,level,in_proc=False):
        lines=[];pad='    '*level
        for node in items:
            op,args=node['op'],node['args']
            if op=='start':continue
            if op in ('repeat','repeat_until'):
                lines.append(pad+'for _ in range({}):'.format(int(args['TIMES']) if op=='repeat' else 5))
                if op=='repeat_until':lines.append(pad+'    if {}: break'.format(value(args['COND'])))
                lines.extend(emit(node['body'],level+1,in_proc) or [pad+'    pass'])
            elif op=='forever':
                lines.append(pad+'while True:')
                lines.extend(emit(node['body'],level+1,in_proc) or [pad+'    pass'])
            elif op=='break_loop':lines.append(pad+'break')
            elif op=='stop_all':lines.append(pad+'raise SystemExit')
            elif op=='stop_this':lines.append(pad+('return' if in_proc else 'raise SystemExit'))
            elif op in ('if','if_else'):
                lines.append(pad+'if {}:'.format(value(args['COND'])))
                lines.extend(emit(node['body'],level+1,in_proc) or [pad+'    pass'])
                if op=='if_else':
                    lines.append(pad+'else:')
                    lines.extend(emit(node['else_body'],level+1,in_proc) or [pad+'    pass'])
            elif op=='wait_until':lines.append(pad+'robot.wait_until(lambda: {})'.format(value(args['COND'])))
            elif op in ('move','turn'):lines.append(pad+'robot.{}({}, {}, {})'.format(op,repr(args['DIRECTION']),value(args['SPEED']),value(args['SECONDS'])))
            elif op=='wait':lines.append(pad+'robot.wait({})'.format(value(args['SECONDS'])))
            elif op=='battery':lines.append(pad+'print(robot.battery())')
            elif op in ('set_var','change_var','decrease_var'):
                operator={'set_var':'=','change_var':'+=','decrease_var':'-='}[op]
                lines.append(pad+'vars[{}] {} {}'.format(repr(args['VAR']),operator,value(args['VALUE'])))
            elif op=='show_var':lines.append(pad+'print(vars[{}])'.format(repr(args['VAR'])))
            elif op=='hide_var':lines.append(pad+'pass  # 変数表示を隠す')
            elif op=='proc_def':
                ref=repr(args['PARAM'])
                lines.extend([pad+'def {}(argument):'.format(proc_name(args['PROC'])),
                              pad+'    old = vars[{}]'.format(ref),
                              pad+'    vars[{}] = argument'.format(ref),pad+'    try:'])
                lines.extend(emit(node['body'],level+2,True) or [pad+'        pass'])
                lines.extend([pad+'    finally:',pad+'        vars[{}] = old'.format(ref)])
            elif op=='proc_call':lines.append(pad+'{}({})'.format(proc_name(args['PROC']),value(args['ARG'])))
            elif op=='say':lines.append(pad+'print({})'.format(value(args['MESSAGE'])))
            elif op=='say_for':
                lines.append(pad+'print({})'.format(value(args['MESSAGE'])))
                lines.append(pad+'robot.wait({})'.format(value(args['SECONDS'])))
            elif op=='clear_say':lines.append(pad+"print('')")
            elif op.startswith('list_'):
                ref='vars[{}]'.format(repr(args['VAR']))
                if op=='list_add':lines.append(pad+ref+'.append({})'.format(value(args['VALUE'])))
                elif op=='list_insert':lines.append(pad+ref+'.insert(int({})-1, {})'.format(value(args['INDEX']),value(args['VALUE'])))
                elif op=='list_set':lines.append(pad+ref+'[int({})-1] = {}'.format(value(args['INDEX']),value(args['VALUE'])))
                elif op=='list_delete':lines.append(pad+'del '+ref+'[int({})-1]'.format(value(args['INDEX'])))
                elif op=='list_clear':lines.append(pad+ref+'.clear()')
                elif op=='list_show':lines.append(pad+'print('+ref+')')
                else:lines.append(pad+'pass  # リスト表示を隠す')
            else:lines.append(pad+'robot.{}()'.format(op))
        return lines
    return '\n'.join(['# Go2 Block Studio — mock only','import math','import random','import time','from go2_runtime import MockRobot','','robot = MockRobot()','started = time.monotonic()','elapsed = lambda: time.monotonic() - started','vars = '+repr({key:([] if key in lists else 0) for key in variables}),'try:']+(emit(nodes,1) or ['    pass'])+['finally:','    robot.stop()','    robot.close()',''])
