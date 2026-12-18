# 継続開発方針

- React + TypeScript + Vite / Blockly / FastAPIの構成を維持する。
- まずgit statusを確認し、既存のユーザー変更を破壊しない。
- Phase 4-EではOrin上の固定`motion_runner.py`を通じた許可済みIRの基本動作だけを実機へ送る。従来の`read_status.py`は状態取得専用のまま維持する。任意の遠隔コマンドを渡さず、BatchModeとホスト鍵確認を維持する。低レベル命令Publisher、アクロバット動作、ROSブリッジを追加しない。
- 外部入力や生成Pythonにexec/evalを適用しない。subprocessは固定SSHスクリプト起動だけに使用し、検証済み接続先・IF以外の引数や任意コマンドを受け取らない。実行は検証済みIRのみ。
- ブロック追加時はUI生成器、サーバー検証、IR生成器、モック解釈、テストを同時更新する。
- 数値範囲、200ブロック、深さ40、展開1000命令、合計120秒、実行監視130秒を保つ。上限変更は根拠とテストを要する。
- API・開発サーバーは127.0.0.1。Docker、GPU、クラウドを必須化しない。ARM64を維持する。
- Python依存は仮想環境。requirements.lock.txtとpackage-lock.jsonを管理する。dataや環境・秘密情報はコミットしない。
- 完了前に `python3 scripts/manage.py test`。UIや実行フロー変更時は `npm run test:e2e` も実行。未検証事項を明示する。
- 実機実行は独立した`GO2_ENABLE_MOTION`と運営者承認コードを必要とする。読み取り専用設定を実機動作許可に流用しない。Orin側の独立検証・通信監視・停止要求を維持する。ソフトウェア停止やモック結果の安全保証を主張せず、実機試験未完了を明示する。
- Phase 4-Fでは学校PCの`.venv-sdk`に隔離した固定IRランナーを追加。ローカル実機動作にはさらに`GO2_ENABLE_LOCAL_MOTION=1`を要する。状態取得で新鮮なDDS受信と電池を確認する。任意のローカル・遠隔コマンド、生成Python、低レベルPublisherを実行しない。SSH状態取得は維持するが、SSH実機実行はAPIから無効化する。
