# Phase 4-F: 学校PCのローカルSDK経路

アプリは学校PCの `127.0.0.1:8000` で動かす。読み取り専用状態取得と実行ランナーは、学校PCの `.venv-sdk` に入れたSDKを別プロセスで使用する。DDSの有線IFは `enp193s0` に固定する。SSHによる旧状態取得は残すが、SSH経由の実機実行はAPIから選択できない。Orinへの新しいスクリプト配置は不要。

## Ubuntu 22.04 / Python 3.10 での準備

既存のアプリ用 `.venv` と、SDK専用 `.venv-sdk` を分ける。ROS 2 Humbleを読み込んだシェルでは作業せず、通常のシェルで実行する。SDKソースは学校側で確認したUnitree公式 `unitree_sdk2_python` のバージョン1.0.1を使用し、既存のOrin環境は変更しない。公式READMEの依存はPython 3.8以上、CycloneDDS 0.10.2、NumPy、OpenCV。

```sh
cd go2-block-studio
python3 scripts/setup_ubuntu.py
python3 -m venv .venv-sdk
.venv-sdk/bin/python -m pip install 'cyclonedds==0.10.2' numpy opencv-python
.venv-sdk/bin/python -m pip install -e /学校で確認した/unitree_sdk2_python
.venv-sdk/bin/python -m pip show unitree_sdk2py cyclonedds
```

CycloneDDSのインストール時にライブラリが見つからない場合は、[Unitree公式README](https://github.com/unitreerobotics/unitree_sdk2_python#installation) の手順でCycloneDDS 0.10.2を学校PCに用意し、`CYCLONEDDS_HOME` を設定してからSDKを導入する。SDKの導入を確認するまで実行用環境変数を設定しない。`.venv-sdk`、ROSのPython環境、既存の `.venv` は混ぜない。

## 動作命令を送らないDDS事前確認

```sh
GO2_ENABLE_READONLY=1 python3 scripts/start_ubuntu.py
```

ブラウザで `http://localhost:8000` を開き、「ローカルSDK診断」でSDKとCycloneDDSのインポート・バージョンを確認する。続いて「ローカルSDK（学校PC）」、学校PC側IF `enp193s0` を選んで接続する。**DDS接続成功の条件は、画面で新しい `rt/sportmodestate` と `rt/lf/lowstate` のデータ、バッテリー、最終受信時刻を確認できること。** pingやSSHの成功だけでは判定しない。SDKとCycloneDDSのバージョンはロボット状態パネルにも表示する。データが届かない場合は実機実行ボタンを有効にしない。

接続に失敗した場合は、学校PCの `ip -br addr show enp193s0`、PCのIP `192.168.123.99/24`、SDK専用仮想環境の `pip show`、画面のDDS状態・エラーコードを記録する。実機動作命令はこの確認では送らない。

## 実行経路と安全条件

Blockly → サーバーでIR検証 → 実行前プレビュー → 運営者の承認コード → 学校PC上の固定 `orin/motion_runner.py` → `SportClient`。ブラウザからPythonやシェルを渡す機能はない。ランナーもIRの命令数、速度、時間、繰り返し、状態の鮮度、心拍を独立して検証する。FastAPIはSDKを直接インポートしないため、DDS・SDKのネイティブ異常終了がWebサーバーのイベントループを止めない構成。

実機実行は標準で無効。学校の管理者が独立した停止手段と監督体制を確認した後だけ、既存の `GO2_ENABLE_MOTION=1` と運営者承認コードに加え、`GO2_ENABLE_LOCAL_MOTION=1` を設定する。読取専用フラグだけでは動作命令を許可しない。同時実行は禁止し、古い状態・電池不足・通信異常時は新規実行を拒否する。

`StopMove()`の戻り値0は停止要求のSDK結果であり、機体の停止確認ではない。通信断やランナーのネイティブ異常終了時には停止要求が届かない可能性があり、画面の機体停止確認は「未確認」のままになる。学校での実機動作・停止はこの開発環境では未検証。

## 学校PCへの更新

新しい配布ZIPを旧版とは別ディレクトリへ展開し、旧版の `data/` を新ディレクトリへ `cp -a` でコピーする。旧ディレクトリは保存作品を確認するまで残す。新版で `python3 scripts/setup_ubuntu.py` を実行し、上記SDK専用仮想環境を作る。既存のSSH鍵・Orin上のSDK・`read_status.py` は変更しない。
