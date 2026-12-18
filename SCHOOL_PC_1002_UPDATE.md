# 学校PC：`error_code=1002`を選べる版への更新

**2026-12-16の実機ログへの訂正:** `GO2_CONFIRMED_FREE_WALK_MODE=1002`で起動したところ、FreeWalk後の新しいDDS実測は`error_code=100`のままで、移動前に中断しました。この実行に1002の設定は適合しません。1002を一般的な歩行許可値として扱わないでください。この機体で過去に歩行した際の実測100を管理者が確認した場合の起動例は[SCHOOL_PC_REAL_START.txt](SCHOOL_PC_REAL_START.txt)にあります。このファイルの以下の1002手順は、別途1002が歩行条件として確認された場合に限ります。

この手順は **Ubuntu 22.04の学校PCで動かすPhase 4-HローカルSDK方式**用です。Go2内蔵Orinへファイルを配置する手順ではありません。学校PC上のアプリの場所は環境ごとに異なるため、以下でいう「アプリのルート」は`backend/`、`orin/`、`dist/`、`scripts/`が並ぶディレクトリです。`cd`した後に`pwd`で実際の絶対パスを確認してください。

## 結論：変更する場所

|学校PCのアプリルートからのパス|変更する場所|内容|
|---|---|---|
|`backend/walk_mode.py`|`confirmed_walk_mode()`の1002判定|追加の管理者確認設定がある場合だけ1002を選択可能にする|
|`orin/motion_runner.py`|`confirmed_walk_mode()`の1002判定|固定ローカルSDKランナー側でも同じ判定を行う|
|`backend/local_sdk.py`|`sdk_environment()`の`allowed`|追加設定を固定ランナーへ渡す|
|`dist/`|ビルド済み画面一式|1002を「歩行確認済み」と誤表示しない画面に更新する。JavaScriptを手編集しない|
|起動時の**環境変数**|`python3 scripts/start_ubuntu.py`を実行するコマンド|1002を選ぶ3設定を指定する。設定専用ファイルはない|

`scripts/start_ubuntu.py`、`orin/read_status.py`、Orin内のファイル、SDK、CycloneDDS、既存の認証ファイルは変更しません。承認コードをソース、設定ファイル、ログ、コマンド履歴に書きません。1002は過去に歩行しなかった場面でも観測されています。**1002の受信だけでは歩行可能・姿勢完了・停止完了を証明できません。**

## 推奨：r4 ZIPで更新する場合（Node.js不要）

1. 旧アプリをCtrl+Cで止めます。旧ディレクトリと`data/`は残します。
2. `go2-block-studio-ubuntu22-local-sdk-phase4h-r4.zip`を旧版と**別のディレクトリ**へ展開します。以下のフォルダー名は例です。学校PC上の実際の場所に読み替えてください。

   ```sh
   unzip go2-block-studio-ubuntu22-local-sdk-phase4h-r4.zip -d ~/go2-block-studio-phase4h-r4
   cp -a ~/go2-block-studio-phase4h-r1/data ~/go2-block-studio-phase4h-r4/
   cd ~/go2-block-studio-phase4h-r4
   pwd
   ```

   旧版のフォルダー名が違う場合は`cp`行のコピー元を直します。旧版に`data/`がなければその行は省きます。保存作品・ログを確認するまで旧ディレクトリは削除しません。

3. `python3 scripts/setup_ubuntu.py`でアプリ用`.venv`を準備します。新しいディレクトリには、学校で確認済みのSDKソースから**別の**`.venv-sdk`を準備します。既存仮想環境をディレクトリ間でそのままコピーしません。固定ランナーが探す位置は`<新アプリルート>/.venv-sdk/bin/python`です。SDK環境の作り方は同梱の`PHASE4F_LOCAL_SDK.md`にあります。配布ZIPにはビルド済み`dist/`が入っているため、Node.js/npmは不要です。
4. まず実機実行フラグを付けずに起動し、ブラウザの`http://localhost:8000`から「ローカルSDK（学校PC）」を選び、DDSの受信時刻、バッテリー、`mode`、`error_code`を読み取り専用で確認します。学校PC側IFは`enp193s0`です。

   ```sh
   GO2_ENABLE_READONLY=1 GO2_CONFIRMED_FREE_WALK_FIELD=error_code GO2_CONFIRMED_FREE_WALK_MODE=1002 GO2_ADMIN_CONFIRMED_WALK_ERROR_CODE_1002=1 python3 scripts/start_ubuntu.py
   ```

この起動では`GO2_ENABLE_MOTION`と`GO2_ENABLE_LOCAL_MOTION`を設定していないため、実機動作命令は有効になりません。画面の「設定値とDDS受信値が一致」は、**実際に歩けるという意味ではありません**。

## 既存フォルダーに手で反映する場合

更新前に対象3ファイルと`dist/`をバックアップし、学校PCで加えた手動修正を比較してください。r4 ZIP内の同名ファイルを参照できます。特に学校PCの`orin/motion_runner.py`にある他の手動修正を上書きしないでください。

1. `backend/walk_mode.py`の`confirmed_walk_mode()`内で、従来の`if confirmed_walk_field() == 'error_code' and mode == 1002:`を次に置き換えます。
2. `orin/motion_runner.py`の**同名関数**でも、同じ条件に置き換えます。`State.high()`の`mode`と`error_code`を別々に保持する処理、Move中の状態監視、停止処理は残します。

   ```python
   if (confirmed_walk_field() == 'error_code' and mode == 1002
           and os.getenv('GO2_ADMIN_CONFIRMED_WALK_ERROR_CODE_1002') != '1'):
       return None
   ```

3. `backend/local_sdk.py`の`sdk_environment()`にある`allowed = (...)`へ`'GO2_ADMIN_CONFIRMED_WALK_ERROR_CODE_1002'`を追加します。`GO2_MOTION_TOKEN`は追加しません。
4. 画面を更新する場合、r4 ZIPの`dist/`一式を使います。`dist/assets`の一部や圧縮済みJavaScriptだけを編集・差し替えしません。Node.jsのない学校PCでは、r4 ZIPを別ディレクトリへ展開する方法を推奨します。

## 実機実行を検討する管理者向け

読み取り専用の確認だけでは1002を歩行許可として確定できません。学校の管理者が対象機体・ファームウェアの状態対応と独立した停止手段を確認した後に限り、既存の`GO2_ENABLE_MOTION=1`、`GO2_ENABLE_LOCAL_MOTION=1`、運営者承認コードに加え、上記3設定を**サーバー起動コマンド**へ指定してください。設定変更後はサーバーを再起動します。ブラウザの接続設定欄やBlockly作品JSONには記入しません。

実機側の確認では、`StandUp()`、`FreeWalk()`、`Move()`のSDK応答、DDSの`mode`/`error_code`と受信時刻、実際の姿勢・移動、`StopMove()`応答、実際の停止を別々に記録します。1002がStandUp直後から続く過去の失敗例があるため、SDK応答0だけで次のMoveを安全と判断しません。通信断時にソフトウェア停止が届く保証もありません。詳細な受け入れ項目は同梱の`MODE_DIAGNOSTIC_ACCEPTANCE.md`にあります。

## 更新後の読み取り確認

新アプリルートで次を確認します。下のPythonコマンドは設定値の判定を見るだけで、SDKやDDSに接続せず、実機への命令も送りません。

```sh
GO2_CONFIRMED_FREE_WALK_FIELD=error_code GO2_CONFIRMED_FREE_WALK_MODE=1002 GO2_ADMIN_CONFIRMED_WALK_ERROR_CODE_1002=1 .venv/bin/python -c 'from backend.walk_mode import confirmed_walk_mode; print(confirmed_walk_mode())'
```

出力が`1002`ならアプリ側の判定設定を読み込めています。追加設定を外した同じ確認では`None`になることを確認します。これは**実機の歩行確認ではありません**。
