import {useEffect, useRef, useState} from 'react';

const STORAGE_KEY = 'go2-studio-tutorial-v1';
export function needsTutorial() {
  try { return localStorage.getItem(STORAGE_KEY) !== 'seen'; }
  catch { return true; }
}

const lessons = [
  {
    title: 'Go2って、どんなロボット？',
    lead: 'Go2（ゴーツー）は、Unitreeが開発した、4本の脚で動くロボットです。犬のような形をしていますが、動きをプログラムで指示する機械です。',
    points: ['このアプリはGo2 EDUを題材に、動作の順番を考えるための学習ツールです。ロボットやPythonの知識は必要ありません。', '「プログラム」は、してほしいことを順番に並べた手順です。ここでは「立ち上がる」「前進する」などのブロックで作ります。'],
    tip: '通常のシミュレーションは画面上のモック（練習用の模型）です。実機を動かす機能は運営者が別に有効化し、各実行を承認した場合だけ使えます。',
  },
  {
    title: 'まずは、画面の4つの場所を知ろう',
    lead: '「選ぶ → つなぐ → 確かめる → 動かす」の順で進めます。',
    points: ['左のカテゴリ：開始・動き・制御・センサーから、使いたいブロックを選びます。', '中央のブロックエディタ：ブロックをドラッグしてつなぎ、動作の順番を作ります。', '右のパネル：Pythonのコード、ロボットの位置・姿勢、実行ログを確認します。狭い画面ではエディタの下に並びます。', '画面下のボタン：シミュレーション実行・停止・リセットを操作します。見えないときは下へスクロールしてください。'],
    tip: '「モック接続中」は練習用サーバーとつながっている印です。実機との接続状態ではありません。',
  },
  {
    title: '用意されたプログラムを動かそう',
    lead: '初期画面にはサンプルがあります。ガイドを閉じたら、画面下の「シミュレーション実行」を押してみましょう。',
    points: ['初期サンプルの順番は、立ち上がる → 前進 → 左旋回 → バッテリーを表示 → 伏せる、です。', '実行中のブロックが光ります。右の2D表示では、上から見た位置と向きが変わります。', '「停止」またはEscで中断できます。「リセット」は位置・時間・ログを初期化します。作ったブロックは消えません。'],
    tip: 'すでに編集している場合は、今のプログラムが実行されます。このガイドを開閉しても編集内容は変わりません。',
  },
  {
    title: '自分の動きを、ブロックで作ろう',
    lead: '「プログラム開始」は1つだけ。その下に命令をつなぐと、上から順に実行されます。',
    points: ['左の「動き」を開き、ブロックを中央へドラッグします。上下のつなぎ目を合わせて手を離すと接続できます。', 'サンプルの前進ブロックにある「2」秒を「1」秒に変え、移動する距離が短くなるか試しましょう。速度0.3 m/sは、1秒に約0.3m進む指定です。', '「前進」はロボットが向いている方向です。「左右移動」は向きを変えず横へ進み、「左右旋回」はその場で向きを変えます。', '「制御」の繰り返しブロックの内側には、繰り返したい命令を入れます。まずは「待つ」を2回繰り返すところから試せます。'],
    tip: '間違えたらUndoで戻せます。不要なブロックはゴミ箱へ。つながっていないブロックが残ると実行できません。',
  },
  {
    title: 'Pythonと保存の違いを知ろう',
    lead: 'Python（パイソン）は、文字で命令を書くプログラミング言語です。ブロックを変えると、右側のコードも変わります。',
    points: ['たとえば「立ち上がる」は robot.stand() という命令になります。まずはブロックとコードを見比べてみましょう。', '続きからブロック編集したいときは「JSON保存」。JSON（ジェイソン）はブロックの形や入力値を記録するファイルです。「読み込み」で復元します。', '「コピー」と「↓ .py」はPythonを学ぶための出力です。.pyファイルはブロックとして読み込めません。', '「サーバー保存」はこのアプリを動かしているPCに保存します。「保存一覧」で開き直せます。自動保存はないため、ページを閉じる前に保存しましょう。'],
    tip: '読み込みは今のブロックを置き換えます。残したい作品は先にJSON保存してください。生成Pythonをサーバーで実行する機能はありません。',
  },
  {
    title: '困ったときのヒント',
    lead: 'うまく動かないときは、画面下のメッセージから確認しましょう。',
    points: ['実行ボタンが押せない：開始ブロックが1つか、命令がすべて接続されているかを確認します。「接続待ち」の場合はローカルサーバーの起動も確認してください。', '長すぎるプログラム：1つの待機・移動は最大10秒、繰り返しは最大20回、指定時間の合計は120秒以内です。回数や秒数を減らしてみましょう。', '姿勢とバッテリー：今の版では簡易表示です。バッテリーは固定85%で、本物の残量ではありません。', '次の挑戦：前進する秒数を変える → 左旋回を右旋回に変える → JSONで作品を保存する。この順に1つずつ試しましょう。'],
    tip: '模擬結果は実機の運動精度や安全性を保証しません。実機を扱う際の操作方法や安全管理は、このガイドの対象外です。',
  },
];

export function Tutorial({onClose}: {onClose: () => void}) {
  const [step, setStep] = useState(0);
  const dialog = useRef<HTMLDialogElement>(null);
  const heading = useRef<HTMLHeadingElement>(null);
  const lesson = lessons[step];
  const close = () => {
    try { localStorage.setItem(STORAGE_KEY, 'seen'); } catch { /* Storage may be disabled. */ }
    dialog.current?.close();
    onClose();
  };
  useEffect(() => {
    const element = dialog.current!;
    element.showModal();
    return () => element.close();
  }, []);
  useEffect(() => { heading.current?.focus(); }, [step]);
  return <dialog ref={dialog} className="tutorial" aria-labelledby="tutorial-title"
    onCancel={event => {event.preventDefault(); close();}}
    onKeyDown={event => {if (event.key === 'Escape') event.stopPropagation();}}>
    <div className="tutorial-top"><span>はじめてガイド · 約3分</span><button onClick={close} aria-label="チュートリアルを閉じる">閉じる ×</button></div>
    <div className="tutorial-progress" aria-label={`全${lessons.length}ページ中${step + 1}ページ目`}>
      {lessons.map((item, index) => <button key={item.title} aria-label={`${index + 1}. ${item.title}`} aria-current={index === step ? 'step' : undefined} onClick={() => setStep(index)}>{index + 1}</button>)}
    </div>
    <div className="tutorial-body">
      <p className="eyebrow">GO2 FIRST STEPS / 0{step + 1}</p>
      <h2 id="tutorial-title" ref={heading} tabIndex={-1}>{lesson.title}</h2>
      {step === 0 && <figure className="tutorial-robot">
        <svg viewBox="0 0 320 130" role="img" aria-label="四足ロボットの模式図。胴体の下に4本の脚があります。">
          <path d="M30 115H290" stroke="#bbd9d2" strokeWidth="2"/>
          <g stroke="#76929a" strokeWidth="12" strokeLinecap="round" strokeLinejoin="round" fill="none"><path d="M110 57L90 83L105 112M205 57L185 83L200 112"/></g>
          <rect x="78" y="25" width="159" height="42" rx="18" fill="#244e5c"/>
          <rect x="219" y="31" width="37" height="31" rx="10" fill="#49717c"/>
          <circle cx="244" cy="40" r="5" fill="#a1ead7"/>
          <g stroke="#3f6d77" strokeWidth="13" strokeLinecap="round" strokeLinejoin="round" fill="none"><path d="M98 60L120 84L110 112M214 60L236 84L225 112"/></g>
          <text x="141" y="51" fill="#e4f6f0" fontSize="18" fontWeight="bold">Go2</text>
        </svg><figcaption>四足ロボットのイメージ（模式図）</figcaption>
      </figure>}
      <p className="tutorial-lead">{lesson.lead}</p>
      <ol>{lesson.points.map(point => <li key={point}>{point}</li>)}</ol>
      <p className="tutorial-tip">{lesson.tip}</p>
      {step === 0 && <a href="https://www.unitree.com/go2/" target="_blank" rel="noreferrer">Go2の実際の姿を見る（Unitree公式・オンライン） ↗</a>}
    </div>
    <div className="tutorial-actions"><button disabled={step === 0} onClick={() => setStep(step - 1)}>← 戻る</button><span>{step + 1} / {lessons.length}</span>{step < lessons.length - 1 ? <button className="primary" onClick={() => setStep(step + 1)}>次へ →</button> : <button className="primary" onClick={close}>編集画面で試す</button>}</div>
    <p className="tutorial-reopen">いつでもヘッダーの「はじめてガイド」から読み直せます。</p>
  </dialog>;
}
