# 学校Ubuntu 22.04 PCへの移植（Phase 4-E、Node.js不要）

> Phase 4-HのローカルSDK方式への更新は[PHASE4H.md](PHASE4H.md)を参照してください。以下は旧Phase 4-Eの記録です。

Phase 4-FのローカルSDK方式は [専用手順](PHASE4F_LOCAL_SDK.md) を使用する。以下は旧Phase 4-EのSSH実行方式の記録。新しい配布物は `go2-block-studio-ubuntu22-local-sdk-phase4f.zip`。

配布物は`go2-block-studio-ubuntu22-ssh-phase4e.zip`。ビルド済み`dist/`を含むため、学校PCにNode.js/npmは不要です。学校PCはPython 3.10、OpenSSHクライアントを使用します。Unitree SDKは既存のOrin（Python 3.8、SDK 1.0.1、CycloneDDS 0.10.2）側を利用します。PC側へのSDK導入は不要です。アプリは`127.0.0.1:8000`だけで待ち受けます。

## 更新と保存データ

旧サーバーを停止し、新しいZIPを**別ディレクトリ**へ展開します。旧版が`go2-block-studio`の場合:

```sh
unzip go2-block-studio-ubuntu22-ssh-phase4e.zip -d go2-block-studio-phase4e
cp -a go2-block-studio/data go2-block-studio-phase4e/
cd go2-block-studio-phase4e
python3 scripts/setup_ubuntu.py
```

旧版に`data/`がなければコピー行を省きます。`data/`には保存作品、接続ログ、模擬・実機実行ログがあります。新版で作品を確認するまで旧ディレクトリは残してください。ブラウザにエクスポートしたJSONはそのまま再インポートできます。ZIPに`data/`、SSH鍵、承認コードは含みません。

## Orin側の固定スクリプト

既存の`/home/unitree/read_status.py`による状態取得はそのまま使います。学校の管理者が新版に含まれる`orin/motion_runner.py`をOrinの`/home/unitree/motion_runner.py`へ配置してください。例:

```sh
scp orin/motion_runner.py unitree@192.168.123.18:/home/unitree/motion_runner.py
```

アプリはSSHで固定パスのスクリプトを起動し、検証済みIRだけを標準入力に渡します。任意のシェルコマンドや生成Pythonを送る機能はありません。Orin側でも命令・速度・時間を検証します。状態購読スクリプトと実行スクリプトは別です。

## 起動

通常の読み取り専用起動:

```sh
GO2_ENABLE_READONLY=1 python3 scripts/start_ubuntu.py
```

実機基本動作を使用する日は、学校の運営者が**別の承認コード**を端末に入力して起動します。`read`は入力を画面に表示せず、コマンド履歴にも残しません。承認コードをファイルやアプリの保存設定に書かないでください。

```sh
read -rsp '運営者承認コード: ' GO2_MOTION_TOKEN
export GO2_MOTION_TOKEN
GO2_ENABLE_READONLY=1 GO2_ENABLE_MOTION=1 python3 scripts/start_ubuntu.py
```

アプリ停止後は同じ端末で`unset GO2_MOTION_TOKEN`を実行します。

Chromeで`http://localhost:8000`を開きます。既定はモックです。「SSHで状態を読む」を選び、Orin接続先`192.168.123.18`、SSHユーザー`unitree`、Orin側IF`eth0`を指定して「接続」を押します。実機状態の受信開始後に「実機で実行」が使えます。実行前に運営者が周囲と独立した停止手段を確認し、確認画面で承認コードを入力します。

## SSH認証・ホスト鍵

既存のOpenSSH鍵・ssh-agent、または管理者が認証した多重化接続を利用します。アプリは`BatchMode=yes`と`StrictHostKeyChecking=yes`を維持し、パスワードを受け取りません。BatchModeが失敗する学校環境では、管理者が承認済みの方式で次の接続保持だけを対話的に開始できます:

```sh
ssh -M -S ~/.ssh/go2-studio-%C -fN unitree@192.168.123.18
```

再起動後に古いソケットが残った場合は[管理者向け確認事項](PHASE4D_ADMIN_CHECKLIST.md)に従ってください。アプリはソケットを自動削除せず、正常な接続を終了しません。

## 学校での実機確認

この版は開発環境で模擬SDKテストまで行っています。学校のGo2での命令送信・実際の停止は未検証です。運営者の監督と独立した停止手段の下で、まず状態受信と停止操作を確認し、短い基本姿勢命令、次に低速・短時間の移動、順序・反復、通信断時の挙動を段階的に確認してください。SDKの戻り値や状態コード100/1001は安全性・停止完了を保証しません。通信断ではソフトウェア停止命令が届かない可能性があります。
