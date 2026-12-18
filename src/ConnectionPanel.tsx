import React,{useState} from 'react';

type Mode='mock'|'unitree'|'ssh'|'local';
type Settings={mode:Mode;interface:string;host:string;user:string};
const KEY='go2-connection-settings-v1';
const defaults:Settings={mode:'ssh',interface:'eth0',host:'192.168.123.18',user:'unitree'};

function savedSettings():Settings{
 try{
  const value=JSON.parse(localStorage.getItem(KEY)||'null');
  if(value&&['mock','unitree','ssh','local'].includes(value.mode)&&typeof value.interface==='string'&&typeof value.host==='string'&&typeof value.user==='string')return value;
 }catch{/* Damaged browser storage must not prevent startup. */}
 return defaults;
}

export function connectionLabel(connection:any):string{
 if(!connection)return '未接続';
 if(connection.mode==='mock')return 'モック受信中';
 const state=connection.telemetry?.state;
 if(state==='receiving')return '実機データ受信中';
 if(state==='connecting')return '接続処理中';
 if(state==='error')return '通信異常';
 if(state==='disconnected')return '切断';
 return '未接続';
}
export function observedSdkCode(code:unknown):string{
 if(code===100)return 'FreeWalkモード（この機体で観測）';
 if(code===1001)return '伏せ状態（この機体で観測）';
 return '未判定';
}

export function ConnectionPanel({connection,running,onConnect,onDisconnect,onStop,onDiagnose,onLocalDiagnose,onNotice,onError}: {
 connection:any;running:boolean;
 onConnect:(settings:Settings)=>Promise<void>;onDisconnect:()=>Promise<void>;onStop:()=>Promise<void>;
 onDiagnose:()=>Promise<any>;onLocalDiagnose:()=>Promise<any>;
 onNotice:(value:string)=>void;onError:(value:string)=>void;
}){
 const [mode,setMode]=useState<Mode>('mock');
 const [initial]=useState(savedSettings);
 const [iface,setIface]=useState(initial.interface);
 const [host,setHost]=useState(initial.host);
 const [user,setUser]=useState(initial.user);
 const [busy,setBusy]=useState(false);
 const [diagnostic,setDiagnostic]=useState<any>(null);
 const [localDiagnostic,setLocalDiagnostic]=useState<any>(null);
 const draft={mode,interface:iface,host,user};
 const act=async(operation:()=>Promise<void>)=>{
  setBusy(true);onError('');
  try{await operation();}catch(error){onError(error instanceof Error?error.message:String(error));}
  finally{setBusy(false);}
 };
 const save=()=>{try{localStorage.setItem(KEY,JSON.stringify(draft));onNotice('接続設定をこのブラウザに保存しました。認証情報は保存しません');}catch{onError('ブラウザに接続設定を保存できませんでした');}};
 const restore=()=>{const value=savedSettings();setMode(value.mode);setIface(value.interface);setHost(value.host);setUser(value.user);onNotice('接続設定を復元しました。接続は開始していません');};
 const telemetry=connection?.telemetry;
 const active=connection?.mode==='ssh'||connection?.mode==='unitree'||connection?.mode==='local';
 const status=connectionLabel(connection);
 return <section className="panel connection-panel"><div className="panel-title"><span>ロボット状態接続 <small>READ ONLY</small></span><span className="status" aria-label="接続状態">{status}</span></div>
  <div className="connection-body">
   <p>実機への動作命令: <strong>{connection?.motion_allowed?'運営者の承認時のみ':'許可なし・送信不可'}</strong></p>
   {connection?.mode==='local'&&<p>Sit・RiseSit・Hello・Heartの実機実行: <strong>{connection?.gesture_allowed?'追加設定あり（運営者承認が必要）':'追加設定なし・送信不可'}</strong></p>}
   <p className="connection-help">編集中の設定（「接続」を押すまで反映されません）</p>
   <label>接続モード <select aria-label="接続モード" value={mode} disabled={running||busy} onChange={e=>{const next=e.target.value as Mode;setMode(next);if(next==='local')setIface('enp193s0');else if(next==='ssh')setIface('eth0');}}><option value="mock">モック</option><option value="local" disabled={!connection?.read_only_available}>ローカルSDK（学校PC）</option><option value="unitree" disabled={!connection?.read_only_available}>実機の状態を読む</option><option value="ssh" disabled={!connection?.read_only_available}>SSHで状態を読む</option></select></label>
   <label>{mode==='ssh'?'Orin側ネットワークIF':mode==='local'?'学校PC側有線IF':'ネットワークIF'} <input aria-label="ネットワークインターフェース" value={iface} onChange={e=>setIface(e.target.value)} placeholder={mode==='ssh'?'eth0':mode==='local'?'enp193s0':'例: enp2s0'}/></label>
   {mode==='ssh'&&<p className="connection-help">SSHモードではGo2のOrin側IFを指定します。学校PC側のIFではありません。</p>}
   {mode==='local'&&<p className="connection-help">学校PCのenp193s0からDDS状態データを直接受信します。実機実行には別途管理者の有効化と承認が必要です。</p>}
   {mode!=='local'&&<><label>Orin IP/ホスト <input aria-label="Orin接続先" value={host} onChange={e=>setHost(e.target.value)}/></label><label>SSHユーザー <input aria-label="SSHユーザー" value={user} onChange={e=>setUser(e.target.value)}/></label></>}
   <div className="connection-actions"><button disabled={running||busy||mode!=='mock'&&!connection?.read_only_available} onClick={()=>void act(()=>onConnect(draft))}>接続</button><button disabled={busy||!active} onClick={()=>void act(onDisconnect)}>切断</button><button disabled={running||busy||mode!=='mock'&&!connection?.read_only_available} onClick={()=>void act(()=>onConnect(draft))}>再接続</button></div>
   <div className="connection-actions"><button onClick={save}>設定を保存</button><button onClick={restore}>設定を復元</button></div>
   <p className="connection-current">現在の接続: {connection?.mode==='ssh'?`SSH ${connection.host||'—'} / ${connection.interface||'—'} (${connection.user||'—'})`:connection?.mode==='local'?`ローカルSDK / ${connection.interface||'—'}`:connection?.mode==='unitree'?`直接SDK / ${connection.interface||'—'}`:'モック'} · {status}</p>
   <p>表示データ: {connection?.mode==='mock'?'モック値':'実機からの読取値'}。{connection?.mode==='ssh'?'SDKはOrin側で動作し、学校PC側には不要です。':`学校PC側SDK環境: ${connection?.sdk_installed?'あり':'未確認'}`} SSH: {connection?.ssh_available?'利用可能':'未導入'} · 読取機能: {connection?.read_only_available?'有効':'サーバーで無効'}</p>
   {connection?.mode==='local'&&<p>SDK: {telemetry?.sdk_version||'未確認'} · CycloneDDS: {telemetry?.dds_version||'未確認'} · DDS: {telemetry?.connected?'状態受信済み':'未接続・未確認'}</p>}
   {(mode==='local'||connection?.mode==='local')&&<><button disabled={busy} onClick={()=>void act(async()=>setLocalDiagnostic(await onLocalDiagnose()))}>ローカルSDK診断</button>{localDiagnostic&&<p className="connection-current">SDKインポート: {localDiagnostic.import_ok?'成功':'失敗'} · SDK {localDiagnostic.sdk_version||'未確認'} · CycloneDDS {localDiagnostic.dds_version||'未確認'} · DDS受信: {localDiagnostic.dds_receiving?'確認済み':'未確認'} {localDiagnostic.error_type||''}</p>}</>}
   <p>最終データ受信: {telemetry?.last_received_at?new Date(telemetry.last_received_at).toLocaleString('ja-JP'):'未受信'}</p>
   <p>バッテリー: {telemetry?.battery ?? '未取得'}{telemetry?.battery!=null?'%':''}</p>
   <p>運動モード（SDK受信値）: {telemetry?.motion_mode ?? '未取得'}</p>
   {connection?.mode==='local'&&<p>歩行可能状態: {connection?.confirmed_walk_mode==null?'管理者の対応表が未設定':connection?.walk_mode_ready?'設定値とDDS受信値が一致（歩行可否は未確認）':'未確認'} · 判定項目 {connection?.confirmed_walk_field||'未設定'} · 確認値 {connection?.confirmed_walk_mode??'未設定'}。未確認のとき移動命令は拒否します。</p>}
   <p>姿勢: {telemetry?.posture ?? '未取得'} · 胴体高さ: {telemetry?.body_height ?? '未取得'} m</p>
   <p>位置XY: {telemetry?.position?.join(', ') ?? '未取得'} · 姿勢角RPY: {telemetry?.orientation_rpy?.join(', ') ?? '未取得'}</p>
   <p>機体診断コード: {telemetry?.sdk_error_code ?? '未取得'} · {observedSdkCode(telemetry?.sdk_error_code)}。正常性の判定には使いません。</p>
   {telemetry?.error&&<p className="connection-warning" role="alert">⚠ 通信異常: {telemetry.error.message} ({telemetry.error.code})</p>}
   {(mode==='ssh'||connection?.mode==='ssh')&&<><button disabled={busy} onClick={()=>void act(async()=>setDiagnostic(await onDiagnose()))}>SSH認証・ソケット診断</button>{diagnostic&&<p className="connection-current">認証: {diagnostic.authentication} · 古い制御ソケット候補: {diagnostic.stale_socket_count}件 · 応答するソケット候補: {diagnostic.live_socket_count}件。{diagnostic.note} 復旧は学校の管理者が移植手順書に従って行ってください。</p>}</>}
   <button onClick={()=>void act(onStop)}>停止を要求</button><small>ソフトウェアによる実機停止は保証されません。手動操作を優先してください。</small>
  </div></section>;
}
