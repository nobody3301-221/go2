# アーキテクチャ

ブラウザ (React / Blockly) → 同一オリジンFastAPI → compiler → IR → Simulator → MockRobotAdapter。読み取り専用の実機状態は別経路でConnectionService → UnitreeRobotAdapter → DDS subscriber。

- `src/blocks.ts`: 日本語定義、接続型、数値欄、Python Generator、初期サンプル。
- `src/main.tsx`: UI、JSON入出力、API検証、250ms間隔の状態取得とハイライト、プレビューと進捗。
- `backend/compiler.py`: 許可リストで入力構造・ID・数値・接続を検証。IR `{id, op, args, body}` と総命令数・総時間を生成。PythonはIRから生成しast.parseで構文確認。exec/evalなし。
- `backend/storage.py`: UUIDファイル名でプロジェクト保存。tmpから置換。ユーザー指定パスは使用しない。
- `backend/simulator.py`: 検証済みIRだけを解釈するasyncioの単一モックジョブ。一時停止・再開・中断・130秒監視、展開後命令数の進捗を管理。結果は`data/execution.jsonl`に追記。キャンセル・タイムアウト・異常時もfinallyでモック停止。
- `backend/adapter.py`: Protocolとモック状態。このファイルにはSDK通信なし。
- `go2_runtime.py`: エクスポートコードの学習用モックAPI。サーバーから利用・実行しない。
- `backend/app.py`: API、リクエストサイズ・Origin検査、ビルド済み静的配信。

API: GET `/api/health`, `/api/state`, `/api/real-state`, `/api/projects`, `/api/projects/{uuid}`, `/api/connection/ssh-diagnostic`。POST `/api/compile`, `/api/projects`, `/api/run` はversion/name/workspaceを受け取る。POST `/api/run-real` は作品と運営者承認コードを受け取る。`/api/real-stop`は実機停止要求を扱い、`/api/stop`も実機停止を要求してからモック実行状態を返す。

信頼境界はサーバーのJSON検証。UIの数値制限だけに依存しない。生成コードやブロックIDを命令として評価しない。読み込み前にサーバー検証し、一時Blockly Workspaceで復元できることを確認する。コピー・ダウンロードは検証成功時のみ。

Phase 4-Eではモックと別の実機実行サービスに、運営者承認・排他ジョブ・時間監視を設けた。単一プロセスのモックを実機安全制御として流用しない。

## Phase 4 接続レイヤー

`backend/robot_connection.py` は `MockRobotAdapter` と `UnitreeRobotAdapter` を提供。後者はSDKを遅延importし、`ChannelFactoryInitialize` と `ChannelSubscriber` で高レベル状態・低レベル状態を購読するだけ。`SportClient` をインスタンス化しない。実機`apply`は常に`MOTION_DISABLED`。`backend/connection_service.py`がモード、起動フラグ、接続ログ、停止要求を管理。UIは編集設定をローカルに保持し、「接続」で既存の`/api/connection/mode`を呼ぶ。「切断」は`/api/connection/disconnect`を呼ぶ。DDS初期化はプロセス単位で一度のみ。初回状態は最大10秒待ち、受信後の通信断は最後の高レベル状態から2秒で判定。SDK状態コードは受信値として通信エラーと分ける。`/api/run`は実機モードを403で拒否し、モックのIR実行経路だけを残す。

従来の読み取り専用接続の停止要求は状態取得経路の管理用。Phase 4-Eでは実機プログラムの停止要求をOrinへ伝え、終了時に`StopMove`を試みる。停止要求の記録と物理停止の確認は異なり、SDKの戻り値で動作完了を判断しない。

## SSH読み取り専用経路

`SSHRobotAdapter`はPC上のOpenSSHクライアントを固定引数で起動し、Orinの固定パス`/home/unitree/read_status.py`だけを実行する。OrinスクリプトはPython 3.8で動き、SDKの状態トピックのみ購読する。受信JSONは`kind=go2_status_v1`を確認する。初回データは10秒待ち、受信後は2秒の鮮度判定を行う。切断・再接続では旧SSH子プロセスを終了し受信スレッドの終了を待つ。管理者が別途維持するSSH多重化のマスター接続はアプリの管理対象外。SSHはBatchMode、厳格なホスト鍵確認を使う。認証情報や任意コマンドはAPIで受け取らない。`/api/run`はSSHモードでも403。

`backend/ssh_diagnostic.py`は学校PCの`~/.ssh/go2-studio-*`にあるUnixソケット候補を読み取り、応答の有無を数える。接続先・認証状態をソケットだけから断定せず、自動削除・SSH設定変更・マスター接続終了は行わない。状態受信中だけ認証済みと表示する。

## Phase 4-E 実機基本動作

ブラウザの実機実行確認画面 → `/api/run-real` → `compile_project` → PC側`validate_ir` → `RealExecutionService` → `SSHSportMotionAdapter` → Orin上の固定`motion_runner.py` → `SportClient`高レベルAPI。生成Pythonは実行しない。PC側で`GO2_ENABLE_MOTION=1`と運営者承認コードの両方を必要とし、起動時は無効。既存の`GO2_ENABLE_READONLY`と別設定。学校PC側にUnitree SDKは不要。

Orin側はPython 3.8対応の許可リストでIRを再検証する。開始・立位・伏せ・低速移動・旋回・待機・停止・反復・電池表示を順に実行し、進捗・SDK戻り値・結果をJSONで返す。Orin側は状態鮮度、電池、PCからの監視信号、実行時間を監視する。PC側も既存SSH状態受信の鮮度を監視する。停止時・終了時は`StopMove`を試み、送信成否と物理停止確認を別フィールドとして表示する。通信断時の物理停止は保証できない。

モックの`/api/run`と実機の`/api/run-real`は同じコンパイラーのIRを使い、同時実行を拒否する。実機ジョブは1件のみ。実機実行ログは`data/real_execution.jsonl`へ追記する。既存の読み取り専用`read_status.py`とSSH設定は変更しない。
