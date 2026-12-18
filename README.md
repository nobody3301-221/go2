# Go2 Block Studio

Phase 4-H r6では、公式SportClientの`Sit()`、`RiseSit()`、`Hello()`、`Heart()`に対応する別ブロックを追加しました。実機経路は管理者の追加設定がない限り無効です。[対応範囲・時間監視・学校での確認手順](GESTURE_BLOCKS.md)を参照してください。開発環境から新しい実機動作命令は送っていません。

Phase 4-H r5では、FreeWalk後のDDS実測が起動時の設定値と異なる場合に、両方の値を明示して移動を拒否します。2026-12-16の学校ログは設定1002・実測100でした。[訂正した学校PC起動手順](SCHOOL_PC_REAL_START.txt)を参照してください。SDK応答0と実際の歩行・停止確認は区別します。開発環境から実機命令は送信していません。

Phase 4-H r4では学校PCの`LOCAL_PYTHON_EXIT: No module named 'backend'`を修正しました。[原因と学校PCへの反映方法](LOCAL_PYTHON_EXIT_FIX.md)を参照してください。開発環境から実機命令は送信していません。

Phase 4-H r2の歩行判定診断と学校での確認項目は[MODE_DIAGNOSTIC_ACCEPTANCE.md](MODE_DIAGNOSTIC_ACCEPTANCE.md)を参照してください。1002の意味や姿勢完了は未確認です。

Phase 4-H r3では、管理者による追加の明示設定がある場合に限り、`error_code=1002`を歩行判定値として選べます。過去に1002で歩行しなかった実行があるため、設定手順と確認条件は同じ[診断・受け入れ手順](MODE_DIAGNOSTIC_ACCEPTANCE.md)を確認してください。

学校PCで変更するファイルと場所を一つにまとめた手順は[学校PCの1002更新手順](SCHOOL_PC_1002_UPDATE.md)にあります。

**Phase 4-Hの更新・追加ブロック・学校PCへの移行は[PHASE4H.md](PHASE4H.md)を参照してください。** この版では、学校PCで報告された`error_code`による歩行判定を設定可能な形で取り込み、変数・式・条件分岐・有界ループ・リスト・1引数の関数・画面表示を追加しています。従来のPhase 4-E/Gの説明は履歴として残しています。Phase 4-H自体の実機試験は未実施です。

Phase 4-Fでは学校PCの専用 `.venv-sdk` から状態取得と固定IRランナーを動かすローカルSDK経路を追加した。従来のSSH状態取得とモックは維持する。ローカル実機実行は追加フラグ `GO2_ENABLE_LOCAL_MOTION=1` を含む管理者設定がない限り無効。導入・DDSの読み取り専用確認・更新は [Phase 4-F手順](PHASE4F_LOCAL_SDK.md) を参照。学校PCでのDDS受信と実機動作は未検証。

学校PCで実機実行を行う管理者向けの画面操作と停止手順は [実機実行手順](REAL_ROBOT_RUN.md) にまとめた。

日本語のBlocklyでUnitree Go2 EDUの動作を学ぶ、ローカル専用のビジュアルプログラミングMVP。React + TypeScript + Vite / FastAPI。通常起動はモックのみです。Phase 4-Eで運営者承認付きの実機基本動作を追加しました。実機試験は学校側で行います。 Docker、GPU、クラウドアカウントは不要です。

## セットアップ

検証環境: ChromeOS Crostini / Debian 12 / ARM64、Node 18.20.4、npm 9.2.0、Python 3.11.2、Git 2.39.5。UbuntuとWindowsも考慮していますが、このセッションでの実行検証はCrostiniのみです。Node 18互換のVite 6系を採用。新しい環境ではNode 22 LTSを推奨します。

Linuxの前提: `python3`、`python3-venv`、Node.js/npm、Git。初回のみパッケージ取得にインターネットが必要です。

```sh
python3 scripts/manage.py setup
python3 scripts/manage.py start
```

Chromeで **http://localhost:8000** を開きます。停止はターミナルのCtrl+C。セットアップはPython仮想環境作成、ロック済み依存導入、フロントエンドビルドを実施します。Windowsでは `python scripts/manage.py ...` を使用します。

手動実行:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.lock.txt
npm ci
npm run build
.venv/bin/python -m uvicorn backend.app:app --host 127.0.0.1 --port 8000
```

WindowsのPythonパスは `.venv\Scripts\python.exe`。更新後は再ビルドし、FastAPIを再起動してください。開発時は別ターミナルで `npm run dev` を実行し、http://localhost:5173 を開きます。APIは8000へプロキシされます。

## 使い方

1. 初期サンプルのPythonを確認し「シミュレーション実行」。移動・旋回と現在ブロックのハイライトを確認できます。
2. 左のカテゴリを開き、ブロックをドラッグして「プログラム開始」の下へ接続します。不要なブロックはゴミ箱へ。ホイール／ズームボタン、Undo/Redoが使用できます。
3. 「JSON保存」でPCに保存。「読み込み」で復元。「サーバー保存」と「保存一覧」は `data/` を使います。
4. Pythonのコピー／.py保存が可能です。「停止」またはEscで中断。「リセット」で模擬状態・ログを初期化します。ブロックは保持します。Ctrl/⌘+SでJSON保存。

Python表示はBlockly Python Generatorによるプレビュー後、サーバーで検証したIRから生成したコードに置き換えます。構文はast.parseで検証します。保存ファイルのPythonはサーバーでは実行しません。同梱 `go2_runtime.MockRobot` は手動学習用の純粋なモックです。

## テスト

```sh
python3 scripts/manage.py test
# 個別:
.venv/bin/python -m pytest -q
npm test
npm run build
# ChromiumがインストールされているLinux:
npm run test:e2e
```

E2Eは `/usr/bin/chromium` を利用。別の場所なら `CHROMIUM_PATH` 環境変数で指定。自動でlocalhost:8000を起動します。既存サーバーを再利用する場合は最新ビルドであることを確認してください。スクリーンショットは `test-results/studio.png`。WindowsのE2E起動設定はPython実行パスの変更が必要です。

## 制限とCrostiniの注意

- サーバーは127.0.0.1だけで待ち受けます。ChromeOSのlocalhost転送を利用し、外部ポート公開は不要です。アクセスできない場合はLinux環境が起動中か確認し、Chromeの `http://localhost:8000` を使ってください。管理対象Chromebookでは転送やLinux自体が管理ポリシーで制限される場合があります。
- ARM64では対応するNode/Pythonを使用。x86専用バイナリ、Docker、CUDAは使いません。ChromiumのE2EにはCPU/RAMの余裕が必要です。
- Chromebookのスリープ／Linux停止は実行を中断します。タブ復帰時は状態を確認しリセットしてください。リアルタイム制御ではありません。
- 単一プロセス・単一実行ジョブです。uvicornを複数workerで起動しないでください。認証や多人数利用は未対応です。
- 開始ブロック1個、200ブロック、接続深さ40、繰り返し1〜20回、1命令0〜10秒、展開1000命令、合計指定時間120秒まで。実行監視は130秒で打ち切ります。移動速度0〜1m/s、旋回速度0〜90°/s。バッテリーは固定85%をログに出力します。
- 未接続ブロックや不正JSONは保存・実行前に拒否します。無効化等の未対応Blockly属性も拒否します。読み込みは500KBまでです。自動保存はありません。
- 2D表示は簡易運動モデル。姿勢による移動制約や衝突判定はありません。**実機の運動精度・安全性を保証しません。**
- ログは直近200件をAPIに表示し、プロセス終了時に消えます。プロジェクトは `data/` に残ります。UbuntuへのGit移行時には必要なら別途 `data/` をコピーしてください。
- セットアップ後は全アセットがローカルにあり、インターネットなしで動作します。日本語表示の文言はUI・ブロック定義に集約しており、多言語辞書化は次段階です。

Blockly JSONの設計は[公式Serializationドキュメント](https://docs.blockly.com/guides/configure/serialization/)、Node互換性は[Vite 6公式案内](https://main.vitejs.dev/blog/announcing-vite6)を参照しています。

開発依存の監査: Node 18互換のVitest 3系には `@vitest/mocker` / `tinypool` の既知アドバイザリが残ります。テストは信頼できるローカルソースの `vitest run` のみで実行し、テスト用サーバーは公開しません。Node LTS更新とVitest新版移行を次の保守課題とします。これらは配信するアプリの実行依存には含まれません。

## 初めての方へ

初回アクセス時に「はじめてガイド」が開きます。Go2の紹介、画面の見方、サンプルの模擬実行、ブロック編集、PythonとJSONの違い、困ったときの確認方法を全6ページで案内します。実機の操作説明ではありません。

「次へ」「戻る」やページ番号で移動し、「閉じる」またはEscで編集画面へ戻れます。ヘッダーの「はじめてガイド」でいつでも読み直せます。ガイドを開閉しても作品は変わりません。閉じたことはブラウザ内に記録されます（保存領域を消した場合や別ブラウザでは再表示）。保存領域が利用できなくてもアプリは動作します。説明と模式図はオフラインで読めます。Unitree公式の実機紹介リンクのみインターネット接続が必要です。

## Phase 4: 読み取り専用の実機状態

モックは引き続き標準モード。ChromebookにはSDKがなくても動きます。実機状態を読む機能はサーバー起動時の `GO2_ENABLE_READONLY=1` で初めて利用可能になります。これは**状態の購読のみ**を許可する設定で、ブロックの実機実行は別の有効化設定と運営者承認コードが必要です。SDK未導入・インターフェース未接続ではエラー表示になります。接続ログは `data/connection.jsonl` に保存されます。DDSはプロセス共通のため、接続インターフェース変更・接続失敗後の再試行はサーバー再起動が必要です。

学校PCで直接SDK接続を使う場合は、[Unitree公式SDK](https://github.com/unitreerobotics/unitree_sdk2_python) のREADMEに従い**別途**SDKとCycloneDDS 0.10.2を仮想環境へ導入してください。接続先PCのネットワークIF名は `ip -br link` で確認します。SSH接続ではSDKはOrin側で動き、学校PC側へのSDK導入は不要です。どちらもサーバーは読み取り専用設定で起動します。

```sh
GO2_ENABLE_READONLY=1 python3 scripts/manage.py start
```

「ロボット接続」でモードとIF名を選び、「接続」を押します。モード選択だけでは接続しません。SSHではGo2内蔵Orin側のIFを指定し、初期値は`eth0`です。設定の保存・復元はブラウザ内で行い、再起動後も自動接続せずモックで始まります。現在の接続と編集中の設定は別に表示します。最初のデータを待つ間は最大10秒「接続処理中」と表示し、受信後2秒以上途絶えると通信異常として表示・記録します。SDK状態コードは意味を断定せず受信値として表示します。Phase 4-Eの実機実行は管理者が別途有効化した場合だけ使えます。ソフトウェア停止は機体停止を保証しません。[API対応表と制限](SDK_MAPPING.md)も参照してください。


## 学校PCへのNode不要の移植

[移植手順](UBUNTU_TRANSFER.md)を参照。`release/go2-block-studio-ubuntu22-ssh-phase4e.zip`にはビルド済み`dist/`を含める。Ubuntu 22.04 / Python 3.10で`python3 scripts/setup_ubuntu.py`、続いて`GO2_ENABLE_READONLY=1 python3 scripts/start_ubuntu.py`。Node.js/npmは不要。Orin上では同梱のPython 3.8対応`orin/read_status.py`で状態を受信し、実機実行時だけ固定`orin/motion_runner.py`を起動する。PC側にUnitree SDKは不要。接続先IPとOrin側IFは画面で変更可能。SSH認証は鍵または管理者が対話的に認証した接続を再利用し、アプリにパスワードを渡さない。

## Phase 4-Dの実装記録: モック実行管理とSSH診断

検証済みIRの命令順序・展開後命令数・指定時間を「実行前プレビュー」で確認できます。実行中は進捗とブロックのハイライトを表示し、一時停止・再開・停止できます。実行結果は`data/execution.jsonl`にも保存され、画面からJSONとしてダウンロードできます。生成Pythonはサーバーで実行しません。実行はモックアダプターのみです。

SSH診断は学校PC上の制御ソケット候補と状態受信の有無を表示します。アプリはソケットを削除せず、認証設定も変更しません。再起動後の復旧は[管理者向け確認事項](PHASE4D_ADMIN_CHECKLIST.md)を参照してください。SDK状態コード100/1001の説明はこの機体での観測に限り、正常性の判定ではありません。

Phase 4-D時点の履歴は[引き継ぎ資料](PHASE4D_HANDOFF.md)に残しています。最新の実機確認項目は[Phase 4-E検証手順](PHASE4E_VALIDATION.md)を参照してください。

## Phase 4-E: 運営者承認付き実機プログラム実行

Orin上の既存SDKを利用し、検証済みIRの基本命令を固定`motion_runner.py`から高レベル`SportClient`へ送ります。開始、立位、伏せ、低速移動・旋回、待機、停止、反復、電池表示に対応します。SSH状態受信は従来どおり別経路です。生成PythonをサーバーやOrinで実行しません。

管理者が`GO2_ENABLE_READONLY=1`、`GO2_ENABLE_MOTION=1`、`GO2_MOTION_TOKEN`を設定して起動した場合だけ実機実行ボタンが有効になります。参加者はプレビューを見られますが、実行には運営者が周囲と停止手段を確認し、承認コードを入力する必要があります。承認コードは保存・ログ記録しません。実機用の追加上限は100命令、指定20秒、移動0.2m/s、旋回30°/s、移動1回2秒、待機1回3秒、反復5回です。

初期サンプルと新規の移動・旋回ブロックは実機用の数値上限内の初期値です。上限内でも、姿勢変更直後の移動開始や停止は実機試験で確認が必要です。

実機動作と停止は**この開発環境では未検証**です。SDK戻り値は命令要求の結果であり、機体が停止した証明にはなりません。学校での配置・更新・実機試験は[Ubuntu移植手順](UBUNTU_TRANSFER.md)を参照してください。

## Phase 4-G：歩行モード確認

FreeWalkブロックとローカルDDSによるモード確認を追加しました。歩行可能モード番号に既定値はありません。学校での管理者確認と更新方法は[PHASE4G_FREE_WALK.md](PHASE4G_FREE_WALK.md)を参照してください。実機でのFreeWalk・歩行・停止はこの開発環境では未検証です。
