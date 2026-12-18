import * as Blockly from 'blockly';
import * as Ja from 'blockly/msg/ja';
import {pythonGenerator,Order} from 'blockly/python';
Blockly.setLocale(Object.fromEntries(Object.entries(Ja).filter(([,v])=>typeof v === 'string')) as Record<string,string>);
const number=(name:string,value:number,min:number,max:number,precision?:number)=>({type:'field_number',name,value,min,max,precision});
const direction=(turn=false)=>({type:'field_dropdown',name:'DIRECTION',options:turn?[['左','left'],['右','right']]:[['前進','forward'],['後退','backward'],['左移動','left'],['右移動','right']]});
const listField=()=>({type:'field_variable',name:'VAR',variable:'リスト',variableTypes:['list'],defaultType:'list'});
const procedureField=()=>({type:'field_variable',name:'PROC',variable:'手順',variableTypes:['procedure'],defaultType:'procedure'});
const procedureName=(id:string)=>'proc_'+Array.from(String(id)).map(char=>char.charCodeAt(0).toString(16)).join('_');
const defs=[
 {type:'go_start',message0:'▶ プログラム開始',colour:42,nextStatement:null},
 ...[['stand','立ち上がる'],['free_walk','歩行モードに切り替える'],['sit','伏せる（StandDown）'],['sdk_sit','座る（Sit）'],['rise_sit','座位から立つ（RiseSit）'],['hello','手を振る（Hello）'],['heart','ハート（Heart）'],['stop','停止']].map(([id,label])=>({type:`go_${id}`,message0:label,colour:205,previousStatement:null,nextStatement:null})),
 {type:'go_move',message0:'%1 速度 %2 または計算 %3 m/s  %4 または計算 %5 秒',args0:[direction(),number('SPEED',0.1,0,1),{type:'input_value',name:'SPEED_VALUE',check:'Number'},number('SECONDS',1,0,10),{type:'input_value',name:'SECONDS_VALUE',check:'Number'}],colour:205,previousStatement:null,nextStatement:null},
 {type:'go_turn',message0:'%1 旋回 %2 または計算 %3 °/s  %4 または計算 %5 秒',args0:[direction(true),number('SPEED',20,0,90),{type:'input_value',name:'SPEED_VALUE',check:'Number'},number('SECONDS',1,0,10),{type:'input_value',name:'SECONDS_VALUE',check:'Number'}],colour:205,previousStatement:null,nextStatement:null},
 {type:'go_wait',message0:'%1 または計算 %2 秒 待つ',args0:[number('SECONDS',1,0,10),{type:'input_value',name:'SECONDS_VALUE',check:'Number'}],colour:285,previousStatement:null,nextStatement:null},
 {type:'go_repeat',message0:'%1 回 繰り返す',args0:[number('TIMES',3,1,20,1)],message1:'%1',args1:[{type:'input_statement',name:'DO'}],colour:285,previousStatement:null,nextStatement:null},
 {type:'go_if',message0:'もし %1 なら',args0:[{type:'input_value',name:'COND',check:'Boolean'}],message1:'%1',args1:[{type:'input_statement',name:'DO'}],colour:285,previousStatement:null,nextStatement:null},
 {type:'go_if_else',message0:'もし %1 なら',args0:[{type:'input_value',name:'COND',check:'Boolean'}],message1:'%1',args1:[{type:'input_statement',name:'DO'}],message2:'そうでなければ %1',args2:[{type:'input_statement',name:'ELSE'}],colour:285,previousStatement:null,nextStatement:null},
 {type:'go_repeat_until',message0:'%1 になるまで繰り返す（最大5回）',args0:[{type:'input_value',name:'COND',check:'Boolean'}],message1:'%1',args1:[{type:'input_statement',name:'DO'}],colour:285,previousStatement:null,nextStatement:null},
 {type:'go_wait_until',message0:'%1 になるまで待つ（最大3秒）',args0:[{type:'input_value',name:'COND',check:'Boolean'}],colour:285,previousStatement:null,nextStatement:null},
 {type:'go_forever',message0:'ずっと繰り返す（モック専用）',message1:'%1',args1:[{type:'input_statement',name:'DO'}],colour:285,previousStatement:null,nextStatement:null},
 ...[['break_loop','繰り返しを抜ける'],['stop_all','すべて終了'],['stop_this','この処理を終了']].map(([id,label])=>({type:`go_${id}`,message0:label,colour:285,previousStatement:null,nextStatement:null})),
 ...[['show_var','変数 %1 を表示'],['hide_var','変数 %1 を隠す']].map(([id,label])=>({type:`go_${id}`,message0:label,args0:[{type:'field_variable',name:'VAR',variable:'item'}],colour:330,previousStatement:null,nextStatement:null})),
 {type:'go_change_down',message0:'変数 %1 を %2 だけ減らす',args0:[{type:'field_variable',name:'VAR',variable:'item'},{type:'input_value',name:'DELTA',check:'Number'}],colour:330,previousStatement:null,nextStatement:null},
 {type:'go_battery_value',message0:'バッテリー残量',colour:160,output:'Number'},
 {type:'go_elapsed_value',message0:'開始からの秒数',colour:160,output:'Number'},
 ...[['math_min','小さい方'],['math_max','大きい方'],['random','範囲内の乱数']].map(([id,label])=>({type:`go_${id}`,message0:`%1 と %2 の${label}`,args0:[{type:'input_value',name:'A',check:'Number'},{type:'input_value',name:'B',check:'Number'}],colour:80,output:'Number'})),
 {type:'go_text_join',message0:'%1 と %2 をつなぐ',args0:[{type:'input_value',name:'A'},{type:'input_value',name:'B'}],colour:160,output:'String'},
 {type:'go_text_length',message0:'%1 の文字数',args0:[{type:'input_value',name:'VALUE',check:'String'}],colour:160,output:'Number'},
 {type:'go_text_contains',message0:'%1 に %2 を含む',args0:[{type:'input_value',name:'A',check:'String'},{type:'input_value',name:'B',check:'String'}],colour:160,output:'Boolean'},
 {type:'go_text_char',message0:'%1 の %2 文字目',args0:[{type:'input_value',name:'VALUE',check:'String'},{type:'input_value',name:'INDEX',check:'Number'}],colour:160,output:'String'},
 {type:'go_to_text',message0:'%1 を文字にする',args0:[{type:'input_value',name:'VALUE'}],colour:160,output:'String'},
 {type:'go_to_number',message0:'%1 を数値にする',args0:[{type:'input_value',name:'VALUE',check:'String'}],colour:160,output:'Number'},
 {type:'go_say',message0:'画面に %1 を表示',args0:[{type:'input_value',name:'MESSAGE'}],colour:315,previousStatement:null,nextStatement:null},
 {type:'go_say_for',message0:'画面に %1 を %2 秒表示',args0:[{type:'input_value',name:'MESSAGE'},{type:'input_value',name:'SECONDS',check:'Number'}],colour:315,previousStatement:null,nextStatement:null},
 {type:'go_clear_say',message0:'画面のメッセージを消す',colour:315,previousStatement:null,nextStatement:null},
 {type:'go_list_add',message0:'リスト %1 に %2 を追加',args0:[listField(),{type:'input_value',name:'VALUE'}],colour:35,previousStatement:null,nextStatement:null},
 {type:'go_list_insert',message0:'リスト %1 の位置 %2 に %3 を挿入',args0:[listField(),{type:'input_value',name:'INDEX',check:'Number'},{type:'input_value',name:'VALUE'}],colour:35,previousStatement:null,nextStatement:null},
 {type:'go_list_set',message0:'リスト %1 の位置 %2 を %3 にする',args0:[listField(),{type:'input_value',name:'INDEX',check:'Number'},{type:'input_value',name:'VALUE'}],colour:35,previousStatement:null,nextStatement:null},
 {type:'go_list_delete',message0:'リスト %1 の位置 %2 を削除',args0:[listField(),{type:'input_value',name:'INDEX',check:'Number'}],colour:35,previousStatement:null,nextStatement:null},
 {type:'go_list_clear',message0:'リスト %1 を空にする',args0:[listField()],colour:35,previousStatement:null,nextStatement:null},
 {type:'go_list_show',message0:'リスト %1 を表示',args0:[listField()],colour:35,previousStatement:null,nextStatement:null},
 {type:'go_list_hide',message0:'リスト %1 を隠す',args0:[listField()],colour:35,previousStatement:null,nextStatement:null},
 {type:'go_list_get',message0:'リスト %1 の位置 %2',args0:[listField(),{type:'input_value',name:'INDEX',check:'Number'}],colour:35,output:null},
 {type:'go_list_length',message0:'リスト %1 の長さ',args0:[listField()],colour:35,output:'Number'},
 {type:'go_list_contains',message0:'リスト %1 に %2 を含む',args0:[listField(),{type:'input_value',name:'VALUE'}],colour:35,output:'Boolean'},
 {type:'go_proc_def',message0:'手順 %1 を定義（引数 %2）',args0:[procedureField(),{type:'field_variable',name:'PARAM',variable:'引数'}],message1:'%1',args1:[{type:'input_statement',name:'DO'}],colour:290,previousStatement:null,nextStatement:null},
 {type:'go_proc_call',message0:'手順 %1 を呼ぶ 引数 %2',args0:[procedureField(),{type:'input_value',name:'ARG'}],colour:290,previousStatement:null,nextStatement:null},
 {type:'go_battery',message0:'バッテリー残量を取得して表示',colour:160,previousStatement:null,nextStatement:null}
];
Blockly.defineBlocksWithJsonArray(defs);
for(const def of defs) pythonGenerator.forBlock[def.type]=(b,g)=>{
 const op=b.type.slice(3),field=(n:string)=>b.getFieldValue(n);
 if(op==='start')return '';
 if(op==='repeat')return `for _ in range(${field('TIMES')}):\n${g.statementToCode(b,'DO')||'    pass\n'}`;
 if(op==='move'||op==='turn')return `robot.${op}('${field('DIRECTION')}', ${g.valueToCode(b,'SPEED_VALUE',Order.NONE)||field('SPEED')}, ${g.valueToCode(b,'SECONDS_VALUE',Order.NONE)||field('SECONDS')})\n`;
 if(op==='wait')return `robot.wait(${g.valueToCode(b,'SECONDS_VALUE',Order.NONE)||field('SECONDS')})\n`;
 if(op==='if'||op==='if_else')return `if ${g.valueToCode(b,'COND',Order.NONE)||'False'}:\n${g.statementToCode(b,'DO')||'    pass\n'}${op==='if_else'?`else:\n${g.statementToCode(b,'ELSE')||'    pass\n'}`:''}`;
 if(op==='repeat_until')return `for _ in range(5):\n    if ${g.valueToCode(b,'COND',Order.NONE)||'False'}: break\n${g.statementToCode(b,'DO')||'    pass\n'}`;
 if(op==='wait_until')return `robot.wait_until(lambda: ${g.valueToCode(b,'COND',Order.NONE)||'False'})\n`;
 if(op==='forever')return `while True:\n${g.statementToCode(b,'DO')||'    pass\n'}`;
 if(op==='break_loop')return 'break\n';
 if(op==='stop_all'||op==='stop_this')return 'raise SystemExit\n';
 if(op==='show_var')return `print(${JSON.stringify(field('VAR'))})\n`;
 if(op==='hide_var')return 'pass  # 表示を隠す\n';
 if(op==='change_down')return `# 変数を減らす: ${field('VAR')}\n`;
 if(op==='battery_value'||op==='elapsed_value')return [op==='battery_value'?'robot.battery()':'0.0',Order.ATOMIC] as [string,number];
 if(op.startsWith('list_')){
  const key=JSON.stringify(field('VAR'));
  const index=g.valueToCode(b,'INDEX',Order.NONE)||'1';const value=g.valueToCode(b,'VALUE',Order.NONE)||'0';
  if(op==='list_get')return [`lists[${key}][int(${index})-1]`,Order.MEMBER] as [string,number];
  if(op==='list_length')return [`len(lists[${key}])`,Order.FUNCTION_CALL] as [string,number];
  if(op==='list_contains')return [`(${value} in lists[${key}])`,Order.RELATIONAL] as [string,number];
  if(op==='list_add')return `lists[${key}].append(${value})\n`;
  if(op==='list_insert')return `lists[${key}].insert(int(${index})-1, ${value})\n`;
  if(op==='list_set')return `lists[${key}][int(${index})-1] = ${value}\n`;
  if(op==='list_delete')return `del lists[${key}][int(${index})-1]\n`;
  if(op==='list_clear')return `lists[${key}].clear()\n`;
  if(op==='list_show')return `print(lists[${key}])\n`;
  return 'pass  # リスト表示を隠す\n';
 }
 if(['math_min','math_max','random','text_join','text_contains'].includes(op)){
  const a=g.valueToCode(b,'A',Order.NONE)||'0',c=g.valueToCode(b,'B',Order.NONE)||'0';
  const result=op==='math_min'?`min(${a}, ${c})`:op==='math_max'?`max(${a}, ${c})`:op==='random'?`random.uniform(${a}, ${c})`:op==='text_join'?`(str(${a}) + str(${c}))`:`(${c} in ${a})`;
  return [result,Order.FUNCTION_CALL] as [string,number];
 }
 if(['text_length','text_char','to_text','to_number'].includes(op)){
  const value=g.valueToCode(b,'VALUE',Order.NONE)||"''",index=g.valueToCode(b,'INDEX',Order.NONE)||'1';
  const result=op==='text_length'?`len(${value})`:op==='text_char'?`${value}[int(${index})-1]`:op==='to_text'?`str(${value})`:`float(${value})`;
  return [result,Order.FUNCTION_CALL] as [string,number];
 }
 if(op==='proc_def')return `def ${procedureName(field('PROC'))}(arg):\n${g.statementToCode(b,'DO')||'    pass\n'}`;
 if(op==='proc_call')return `${procedureName(field('PROC'))}(${g.valueToCode(b,'ARG',Order.NONE)||'0'})\n`;
 if(op==='say'||op==='say_for')return `print(${g.valueToCode(b,'MESSAGE',Order.NONE)||"''"})\n${op==='say_for'?`robot.wait(${g.valueToCode(b,'SECONDS',Order.NONE)||'0'})\n`:''}`;
 if(op==='clear_say')return "print('')\n";
 if(op==='battery')return 'print(robot.battery())\n';
 return `robot.${op}()\n`;
};
export function localCode(ws:Blockly.Workspace){
 const body=pythonGenerator.workspaceToCode(ws).trim();
 return '# Go2 Block Studio — mock only\nfrom go2_runtime import MockRobot\n\nrobot = MockRobot()\ntry:\n'+(body?body.split('\n').map(l=>'    '+l).join('\n'):'    pass')+'\nfinally:\n    robot.stop()\n    robot.close()\n';
}
export const toolbox={kind:'categoryToolbox',contents:[
 {kind:'category',name:'開始',colour:'#b88a21',contents:[{kind:'block',type:'go_start'}]},
 {kind:'category',name:'動き',colour:'#368ec3',contents:['stand','free_walk','sit','sdk_sit','rise_sit','hello','heart','move','turn','stop'].map(id=>({kind:'block',type:`go_${id}`}))},
 {kind:'category',name:'制御',colour:'#a368cf',contents:['wait','repeat','if','if_else','repeat_until','wait_until','forever','break_loop','stop_this','stop_all'].map(id=>({kind:'block',type:`go_${id}`}))},
 {kind:'category',name:'変数',colour:'#d478a5',custom:'VARIABLE',contents:[]},
 {kind:'category',name:'変数表示',colour:'#d478a5',contents:['show_var','hide_var','change_down'].map(id=>({kind:'block',type:`go_${id}`}))},
 {kind:'category',name:'リスト',colour:'#c58439',contents:[{kind:'button',text:'リストを作る',callbackKey:'CREATE_LIST'},...['add','insert','set','delete','clear','show','hide','get','length','contains'].map(id=>({kind:'block',type:`go_list_${id}`}))]},
 {kind:'category',name:'関数',colour:'#8760b7',contents:[{kind:'button',text:'関数を作る',callbackKey:'CREATE_PROCEDURE'},...['def','call'].map(id=>({kind:'block',type:`go_proc_${id}`}))]},
 {kind:'category',name:'演算',colour:'#55aa5a',contents:['math_number','math_arithmetic','math_modulo','math_single','math_round','logic_boolean','logic_compare','logic_operation','logic_negate','go_math_min','go_math_max','go_random'].map(type=>({kind:'block',type}))},
 {kind:'category',name:'文字列',colour:'#39a49b',contents:['text','go_text_join','go_text_length','go_text_contains','go_text_char','go_to_text','go_to_number'].map(type=>({kind:'block',type}))},
 {kind:'category',name:'見た目',colour:'#b66aaf',contents:['say','say_for','clear_say'].map(id=>({kind:'block',type:`go_${id}`}))},
 {kind:'category',name:'センサー',colour:'#38a88a',contents:['battery','battery_value','elapsed_value'].map(id=>({kind:'block',type:`go_${id}`}))}
]};
export const sample={blocks:{languageVersion:0,blocks:[{type:'go_start',id:'start',x:45,y:40,next:{block:{type:'go_stand',id:'stand',next:{block:{type:'go_move',id:'move',fields:{DIRECTION:'forward',SPEED:0.1,SECONDS:2},next:{block:{type:'go_turn',id:'turn',fields:{DIRECTION:'left',SPEED:20,SECONDS:1},next:{block:{type:'go_battery',id:'battery',next:{block:{type:'go_sit',id:'sit'}}}}}}}}}}}]}};
