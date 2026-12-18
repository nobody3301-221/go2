import React from 'react';
const names:Record<string,string>={start:'開始',stand:'立ち上がる',free_walk:'歩行モード',sit:'座る・伏せる',move:'移動',turn:'旋回',stop:'停止',wait:'待機',repeat:'繰り返し',repeat_until:'条件まで繰り返す',wait_until:'条件まで待つ',if:'もし',if_else:'もし／そうでなければ',set_var:'変数代入',change_var:'変数加算',decrease_var:'変数減算',show_var:'変数表示',hide_var:'変数非表示',battery:'バッテリー取得'};
type Node={id:string;op:string;args:Record<string,unknown>;body:Node[];else_body?:Node[]};
function Items({nodes}: {nodes:Node[]}){
 return <ol>{nodes.map(node=><li key={node.id}>{names[node.op]||node.op}{node.op==='repeat'?` ${node.args.TIMES}回`:node.args.SECONDS!==undefined?` ${typeof node.args.SECONDS==='object'?'式':node.args.SECONDS}秒`:''}{node.body.length>0&&<Items nodes={node.body}/>} {node.else_body?.length?<><span>そうでなければ</span><Items nodes={node.else_body}/></>:null}</li>)}</ol>;
}
export function ProgramPreview({nodes,steps,duration,onClose}:{nodes:Node[];steps:number;duration:number;onClose:()=>void}){
 return <div className="modal" role="presentation"><section className="panel preview-dialog" role="dialog" aria-modal="true" aria-label="実行前プレビュー"><h2>実行前プレビュー</h2><p>検証済みの命令順序 · 最大{steps}命令 · 最大{duration}秒 / 上限120秒</p><Items nodes={nodes}/><p>生成Pythonはモック用です。実機実行には別途運営者承認と実機用の上限検証が必要です。</p><button onClick={onClose}>閉じる</button></section></div>;
}
