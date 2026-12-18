# MVP要件と実装対応

|フェーズ|要件|実装|
|---|---|---|
|1|React/TS/Vite、Blockly、日本語、カテゴリ、接続、編集、ズーム、Undo/Redo|src/blocks.ts, main.tsx|
|1|開始・立位・伏せ・前後左右移動・旋回・停止・待機・反復・モック電池|go_*ブロック|
|2|JSON保存・復元、名前変更、サーバー永続化|storage / UI|
|2|Python生成・表示・コピー・保存、構文検証|Blockly generator / compiler / ast.parse|
|2|数値・接続・反復・時間制限、異常データ拒否|compiler / pytest|
|3|模擬実行・中断・リセット・ハイライト・2D・ログ|simulator / MockAdapter / UI|
|3|実機なし、任意Python実行なし、ローカル配信|FastAPI / mockのみ|
|共通|Crostini ARM64、CPUのみ、Docker不要、自動セットアップ|scripts/manage.py|

受け入れ確認: pytest、Vitest、ビルド、Playwrightでlocalhostの初期表示・保存・不正インポート・実行・停止・完了・ハイライト・狭幅表示を検証する。Windows/Ubuntuの実機OS試験、精密物理演算、多言語切替、認証、実機安全認証は対象外。

|4|公式SDKの読み取り専用状態購読、モード切替、通信断、接続ログ|robot_connection / connection_service / UI|
|4|実機実行の禁止、SDK動作APIの対応表|app.py / SDK_MAPPING.md|

|移植|SSH読み取り専用状態受信、Python 3.8 Orinスクリプト、Node不要のUbuntu ZIP|ssh_robot / orin / scripts|

## Phase 4-Eの追加受け入れ条件

当初のMVPはモック専用であったが、今回の追加要件では学校のGo2 EDUでの基本動作を必須とする。実装は検証済みIRからOrin上の固定SportClientスクリプトへ基本命令を送り、順序・待機・反復・進捗・停止要求を扱う。管理者が別設定で有効化し、運営者が各実行を承認する。コード上の送信経路と模擬SDKテストの成功は、実機の動作・停止が検証済みであることを意味しない。学校環境での実機試験を受け入れ確認として別に行う。
