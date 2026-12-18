import asyncio
import ast
from types import SimpleNamespace
import pytest

from backend.compiler import compile_project, Invalid
from backend.simulator import Simulator
from backend.ir_expr import EvalContext, ExpressionError
from orin.motion_runner import validate_ir, execute_program, Signals, State, Rejected


def block(typ, bid, fields=None, inputs=None, next_block=None):
    result={'type':typ,'id':bid}
    if fields is not None:result['fields']=fields
    if inputs is not None:result['inputs']=inputs
    if next_block is not None:result['next']={'block':next_block}
    return result


def link(item):return {'block':item}


def project(first, name='速度'):
    return {'version':1,'name':'advanced','workspace':{
        'variables':[{'id':'speed','name':name}],
        'blocks':{'languageVersion':0,'blocks':[block('go_start','start',next_block=first)]}}}


def number(value,bid):return block('math_number',bid,{'NUM':value})


def test_variable_expression_move_and_rename(monkeypatch):
    monkeypatch.setenv('GO2_CONFIRMED_FREE_WALK_MODE','100')
    monkeypatch.setenv('GO2_CONFIRMED_FREE_WALK_FIELD','error_code')
    getter=block('variables_get','get',{'VAR':{'id':'speed'}})
    move=block('go_move','move',{'DIRECTION':'forward','SPEED':.1,'SECONDS':.01},
               {'SPEED_VALUE':link(getter)})
    setter=block('variables_set','set',{'VAR':{'id':'speed'}},{'VALUE':link(number(.1,'num'))},move)
    compiled=compile_project(project(setter))
    assert [node['op'] for node in compiled['ir']]==['start','set_var','move']
    assert compiled['ir'][-1]['args']['SPEED']=={'kind':'var','id':'speed'}
    ast.parse(compiled['code'])
    renamed=compile_project(project(setter,'速さ'))
    assert renamed['ir'][-1]['args']==compiled['ir'][-1]['args']
    steps,_=validate_ir(compiled['ir'])
    state=State();state.high(SimpleNamespace(mode=0,error_code=100));state.low(SimpleNamespace(bms_state=SimpleNamespace(soc=58)))
    class Sport:
        def __init__(self):self.calls=[]
        def Move(self,*args):self.calls.append(('Move',args));return 0
        def StopMove(self):self.calls.append(('StopMove',));return 0
    sport=Sport()
    execute_program(compiled['ir'],sport,state,Signals(),steps)
    assert sport.calls[0]==('Move',(.1,0,0))
    assert sport.calls[-1]==('StopMove',)
    async def scenario():
        sim=Simulator();sim.start(compiled['ir'],compiled['steps'],compiled['duration']);await sim.task
        assert sim.status=='completed' and sim.snapshot()['variables']['speed']==.1
    asyncio.run(scenario())


def test_nested_condition_and_repeat_until():
    condition=block('logic_compare','cmp',{'OP':'GTE'},{'A':link(block('variables_get','get',{'VAR':{'id':'speed'}})),'B':link(number(2,'two'))})
    change=block('math_change','change',{'VAR':{'id':'speed'}},{'DELTA':link(number(1,'one'))})
    loop=block('go_repeat_until','loop',inputs={'COND':link(condition),'DO':link(change)})
    compiled=compile_project(project(loop))
    assert compiled['steps']>=3
    validate_ir(compiled['ir'])
    async def scenario():
        sim=Simulator();sim.start(compiled['ir'],compiled['steps']);await sim.task
        assert sim.status=='completed' and sim.variables['speed']==2
    asyncio.run(scenario())


def test_expression_errors_and_real_runtime_limit(monkeypatch):
    divide={'kind':'binary','op':'DIVIDE','left':1,'right':0}
    with pytest.raises(ExpressionError,match='0で割れません'):EvalContext().value(divide)
    monkeypatch.setenv('GO2_CONFIRMED_FREE_WALK_MODE','100')
    monkeypatch.setenv('GO2_CONFIRMED_FREE_WALK_FIELD','error_code')
    state=State();state.high(SimpleNamespace(mode=0,error_code=100));state.low(SimpleNamespace(bms_state=SimpleNamespace(soc=58)))
    class Sport:
        def __init__(self):self.calls=[]
        def Move(self,*args):self.calls.append('Move');return 0
        def StopMove(self):self.calls.append('StopMove');return 0
    sport=Sport()
    ir=[{'id':'start','op':'start','args':{'VARS':{'speed':'速さ'}},'body':[]},
        {'id':'set','op':'set_var','args':{'VAR':'speed','VALUE':.8},'body':[]},
        {'id':'move','op':'move','args':{'DIRECTION':'forward','SPEED':{'kind':'var','id':'speed'},'SECONDS':.01},'body':[]}]
    steps,_=validate_ir(ir)
    with pytest.raises(ExpressionError,match='許可範囲外'):execute_program(ir,sport,state,Signals(),steps)
    assert sport.calls==[]


def test_list_append_get_and_size_limit():
    get=block('go_list_get','get',{'VAR':{'id':'items'}},{'INDEX':link(number(1,'index'))})
    set_value=block('variables_set','set',{'VAR':{'id':'speed'}},{'VALUE':link(get)})
    show=block('go_list_show','show',{'VAR':{'id':'items'}},next_block=set_value)
    add=block('go_list_add','add',{'VAR':{'id':'items'}},{'VALUE':link(number(7,'seven'))},show)
    p=project(add)
    p['workspace']['variables'].append({'id':'items','name':'番号','type':'list'})
    compiled=compile_project(p)
    assert compiled['ir'][0]['args']['LISTS']==['items']
    validate_ir(compiled['ir'])
    async def scenario():
        sim=Simulator();sim.start(compiled['ir'],compiled['steps']);await sim.task
        assert sim.status=='completed' and sim.variables['items']==[7]
        assert sim.variables['speed']==7 and sim.visible_variables['items']==[7]
    asyncio.run(scenario())
    context=EvalContext({'items':list(range(100))})
    with pytest.raises(ExpressionError,match='100件'):context.list_action('list_add',{'VAR':'items','VALUE':1})


def test_one_argument_function_call_and_recursion_rejection():
    param_get=block('variables_get','param_get',{'VAR':{'id':'arg'}})
    body=block('variables_set','body_set',{'VAR':{'id':'speed'}},{'VALUE':link(param_get)})
    call=block('go_proc_call','call',{'PROC':{'id':'routine'}},{'ARG':link(number(2,'argument'))})
    definition=block('go_proc_def','definition',{'PROC':{'id':'routine'},'PARAM':{'id':'arg'}},{'DO':link(body)},call)
    p=project(definition)
    p['workspace']['variables'].extend([{'id':'routine','name':'移動前','type':'procedure'}, {'id':'arg','name':'引数'}])
    compiled=compile_project(p)
    assert [node['op'] for node in compiled['ir']]==['start','proc_def','proc_call']
    validate_ir(compiled['ir'])
    ast.parse(compiled['code'])
    async def scenario():
        sim=Simulator();sim.start(compiled['ir'],compiled['steps']);await sim.task
        assert sim.status=='completed' and sim.variables['speed']==2 and sim.variables['arg']==0
    asyncio.run(scenario())
    nested_call=block('go_proc_call','inner',{'PROC':{'id':'routine'}},{'ARG':link(number(1,'nested_arg'))})
    recursive=block('go_proc_def','recursive',{'PROC':{'id':'routine'},'PARAM':{'id':'arg'}},{'DO':link(nested_call)})
    p['workspace']['blocks']['blocks'][0]['next']={'block':recursive}
    with pytest.raises(Invalid,match='再帰'):compile_project(p)


def test_mock_forever_can_stop_and_real_rejects_it():
    forever=block('go_forever','forever',inputs={'DO':link(block('go_show_var','show',{'VAR':{'id':'speed'}}))})
    compiled=compile_project(project(forever))
    with pytest.raises(Rejected):validate_ir(compiled['ir'])
    async def scenario():
        sim=Simulator();sim.start(compiled['ir'],compiled['steps'])
        await asyncio.sleep(.04)
        await sim.stop()
        assert sim.status=='stopped'
    asyncio.run(scenario())


def test_if_else_break_and_stop_all():
    stop=block('go_stop_all','stop')
    else_branch=block('variables_set','else_set',{'VAR':{'id':'speed'}},{'VALUE':link(number(5,'five'))})
    condition=block('logic_boolean','false',{'BOOL':'FALSE'})
    branch=block('go_if_else','branch',inputs={'COND':link(condition),'DO':link(stop),'ELSE':link(else_branch)})
    compiled=compile_project(project(branch))
    validate_ir(compiled['ir'])
    async def scenario():
        sim=Simulator();sim.start(compiled['ir'],compiled['steps']);await sim.task
        assert sim.status=='completed' and sim.variables['speed']==5
    asyncio.run(scenario())


def test_text_math_type_and_python38_compatibility():
    from pathlib import Path
    ast.parse(Path('orin/motion_runner.py').read_text(encoding='utf-8'),feature_version=(3,8))
    ast.parse(Path('backend/ir_expr.py').read_text(encoding='utf-8'),feature_version=(3,8))
    context=EvalContext()
    assert context.value({'kind':'text_join','left':'Go','right':'2'})=='Go2'
    assert context.value({'kind':'text_contains','left':'Go2','right':'2'}) is True
    assert context.value({'kind':'text_char','value':'Go2','index':2})=='o'
    assert context.value({'kind':'binary','op':'MODULO','left':7,'right':3})==1
    assert 1<=context.value({'kind':'random','left':1,'right':2})<=2
    with pytest.raises(ExpressionError,match='文字列が必要'):context.value({'kind':'text_join','left':1,'right':'x'})


def test_screen_message_compiles_and_runs_without_sdk_calls():
    show=block('go_say','show',inputs={'MESSAGE':link(block('text','text',{'TEXT':'こんにちは'}))})
    compiled=compile_project(project(show))
    validate_ir(compiled['ir'])
    assert 'こんにちは' in compiled['code']
    async def scenario():
        sim=Simulator();sim.start(compiled['ir'],compiled['steps']);await sim.task
        assert sim.status=='completed' and sim.display_text=='こんにちは'
    asyncio.run(scenario())
