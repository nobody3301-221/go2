# Phase 4-H r4：`No module named 'backend'`の修正

学校PCのログで確認された原因は、`orin/motion_runner.py`がSDK命令の実行前に`backend.ir_expr`を読み込めず、終了コード1で停止したことです。`last_remote_event=None`、進捗0/10なので、この記録からは動作命令の送信や物理停止を確認できません。停止要求も送信できていません。機体は管理者が独立した停止手段で確認してください。

## 修正した場所

学校PCのアプリルートにある`backend/local_sdk.py`の`LocalSDKMotionAdapter.connect()`です。提示されたログの旧版では`/home/ryu1/projects/go2-block-studio-ubuntu22-local-sdk-phase4h-r3/backend/local_sdk.py`に当たります。`cwd`はアプリルートのまま、固定ランナーをスクリプトのパスではなくPythonモジュールとして起動します。

```python
# 旧：スクリプトのディレクトリがsys.pathの先頭になり、backendを見つけられない
self.process = await self.spawn(str(SDK_PYTHON), '-u', str(MOTION_SCRIPT_LOCAL),
                                '--interface', LOCAL_INTERFACE,

# 新：固定モジュールをアプリルートから起動
self.process = await self.spawn(str(SDK_PYTHON), '-u', '-m', 'orin.motion_runner',
                                '--interface', LOCAL_INTERFACE,
```

新コードは`orin/motion_runner.py`の存在も起動前に確認します。任意のPythonやコマンドを受け取る機能は追加しません。`orin/motion_runner.py`のDDS判定・実行制限・停止処理、Orin内のファイル、SDKや承認設定は変更しません。

## 学校PCへの反映

推奨は`go2-block-studio-ubuntu22-local-sdk-phase4h-r4.zip`を旧r3とは別フォルダーへ展開し、旧版の`data/`を新フォルダーへコピーする方法です。新フォルダーで`python3 scripts/setup_ubuntu.py`を実行し、SDK用`.venv-sdk`を同フォルダーに用意します。仮想環境を旧フォルダーからそのままコピーしません。保存作品を確認するまで旧版は残します。Node.jsは不要です。

旧フォルダーへ手で反映する場合は、サーバーを停止し、`backend/local_sdk.py`をバックアップして、上記の起動引数だけを変更してください。さらに`connect()`の入口で`MOTION_SCRIPT_LOCAL.is_file()`を確認するr4の変更も反映します。学校PC独自の修正があれば上書きせず差分を比較します。

## 実機命令なしの確認

新アプリルートで、**SDK命令を送信しない**次のコマンドを実行します。`--help`は引数説明を表示して終了します。

```sh
.venv-sdk/bin/python -m orin.motion_runner --help
```

`usage: motion_runner.py ... --interface INTERFACE`が表示され、`No module named 'backend'`が出ないことを確認します。次に実機実行フラグなしで`GO2_ENABLE_READONLY=1 python3 scripts/start_ubuntu.py`を起動し、ブラウザでローカルDDS状態を確認します。実機実行は管理者が機体・周囲・独立した停止手段を確認してから、同梱の`SCHOOL_PC_REAL_START.txt`に従います。**この修正だけで実機の動作や停止が確認されたことにはなりません。**
