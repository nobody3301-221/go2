import {describe,it,expect} from 'vitest';
import * as Blockly from 'blockly';
import {sample,localCode} from './blocks';
describe('Go2 blocks',()=>{
 it('creates and connects all block types; start cannot be nested',()=>{
  const ws=new Blockly.Workspace();const start=ws.newBlock('go_start');expect(start.previousConnection).toBeNull();
  let last=start;
  for(const type of ['stand','free_walk','sit','move','turn','stop','wait','repeat','battery']){const b=ws.newBlock('go_'+type);last.nextConnection!.connect(b.previousConnection!);last=b;}
  expect(ws.getTopBlocks(false)).toHaveLength(1);expect(localCode(ws)).toContain('finally:');ws.dispose();
 });
 it('round trips serialization and generates expected Python',()=>{
  const ws=new Blockly.Workspace();Blockly.serialization.workspaces.load(sample,ws);const code=localCode(ws);const saved=Blockly.serialization.workspaces.save(ws);ws.clear();Blockly.serialization.workspaces.load(saved,ws);
  expect(localCode(ws)).toBe(code);expect(code).toContain("robot.move('forward', 0.1, 2)");expect(code).toContain('print(robot.battery())');ws.dispose();
 });
 it('saves the FreeWalk block and generates a separate command',()=>{
  const ws=new Blockly.Workspace();const start=ws.newBlock('go_start');const mode=ws.newBlock('go_free_walk');start.nextConnection!.connect(mode.previousConnection!);
  const saved=Blockly.serialization.workspaces.save(ws);ws.clear();Blockly.serialization.workspaces.load(saved,ws);
  expect(ws.getBlocksByType('go_free_walk')).toHaveLength(1);expect(localCode(ws)).toContain('robot.free_walk()');ws.dispose();
 });
 it('saves distinct Sit, RiseSit, Hello and Heart blocks',()=>{
  const ws=new Blockly.Workspace();const start=ws.newBlock('go_start');let last=start;
  for(const type of ['sdk_sit','rise_sit','hello','heart']){const block=ws.newBlock('go_'+type);last.nextConnection!.connect(block.previousConnection!);last=block;}
  const code=localCode(ws);const saved=Blockly.serialization.workspaces.save(ws);ws.clear();Blockly.serialization.workspaces.load(saved,ws);
  expect(ws.getBlocksByType('go_sdk_sit')).toHaveLength(1);
  expect(ws.getBlocksByType('go_heart')).toHaveLength(1);
  expect(localCode(ws)).toBe(code);
  expect(code).toContain('robot.sdk_sit()');expect(code).toContain('robot.rise_sit()');
  expect(code).toContain('robot.hello()');expect(code).toContain('robot.heart()');ws.dispose();
 });
 it('constrains numeric fields',()=>{const ws=new Blockly.Workspace();const b=ws.newBlock('go_repeat');b.setFieldValue(99,'TIMES');expect(b.getFieldValue('TIMES')).toBe(20);b.setFieldValue(-1,'TIMES');expect(b.getFieldValue('TIMES')).toBe(1);ws.dispose();});
 it('keeps variable IDs through rename and JSON restore',()=>{
  const ws=new Blockly.Workspace();const speed=ws.getVariableMap().createVariable('速さ');
  const start=ws.newBlock('go_start');const move=ws.newBlock('go_move');const get=ws.newBlock('variables_get');
  get.setFieldValue(speed.getId(),'VAR');start.nextConnection!.connect(move.previousConnection!);
  move.getInput('SPEED_VALUE')!.connection!.connect(get.outputConnection!);
  ws.getVariableMap().renameVariable(speed,'移動速度');
  const saved=Blockly.serialization.workspaces.save(ws);
  ws.clear();Blockly.serialization.workspaces.load(saved,ws);
  const restored=ws.getVariableMap().getVariableById(speed.getId());
  expect(restored?.getName()).toBe('移動速度');
  expect(ws.getBlocksByType('variables_get')[0].getFieldValue('VAR')).toBe(speed.getId());
  ws.dispose();
 });
 it('connects expanded control, expression, list and procedure blocks',()=>{
  const ws=new Blockly.Workspace();
  const variable=ws.getVariableMap().createVariable('速さ');
  const list=ws.getVariableMap().createVariable('記録','list');
  const procedure=ws.getVariableMap().createVariable('確認','procedure');
  const start=ws.newBlock('go_start'),branch=ws.newBlock('go_if_else'),condition=ws.newBlock('logic_boolean');
  start.nextConnection!.connect(branch.previousConnection!);
  branch.getInput('COND')!.connection!.connect(condition.outputConnection!);
  const move=ws.newBlock('go_move'),get=ws.newBlock('variables_get');
  get.setFieldValue(variable.getId(),'VAR');branch.getInput('DO')!.connection!.connect(move.previousConnection!);
  move.getInput('SPEED_VALUE')!.connection!.connect(get.outputConnection!);
  const add=ws.newBlock('go_list_add');add.setFieldValue(list.getId(),'VAR');
  move.nextConnection!.connect(add.previousConnection!);
  const definition=ws.newBlock('go_proc_def');definition.setFieldValue(procedure.getId(),'PROC');
  add.nextConnection!.connect(definition.previousConnection!);
  const saved=Blockly.serialization.workspaces.save(ws);
  ws.clear();Blockly.serialization.workspaces.load(saved,ws);
  expect(ws.getBlocksByType('go_if_else')).toHaveLength(1);
  expect(ws.getBlocksByType('go_list_add')[0].getFieldValue('VAR')).toBe(list.getId());
  expect(ws.getBlocksByType('go_proc_def')[0].getFieldValue('PROC')).toBe(procedure.getId());
  ws.dispose();
 });
});
