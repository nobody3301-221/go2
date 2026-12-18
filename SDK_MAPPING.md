# Phase 4: Go2 EDU SDK対応と動作ブロック

> Phase 4-H r6: `go_sdk_sit`→`Sit()`、`go_rise_sit`→`RiseSit()`、`go_hello`→`Hello()`、`go_heart`→`Heart()`を追加。既存`go_sit`→`StandDown()`は維持。新命令の時間・状態・追加承認は[GESTURE_BLOCKS.md](GESTURE_BLOCKS.md)を参照。学校の機体での動作は未検証。

> Phase 4-Hでは学校PCからの実測報告に合わせ、DDSの`mode`と`error_code`を別々に保持し、歩行判定に使うフィールドを`GO2_CONFIRMED_FREE_WALK_FIELD`で選択します。対象機体の既定選択は`error_code`です。以下のPhase 4-G記述中の`mode`固定判定は当時の仕様であり、現在の実装ではありません。詳しくは[PHASE4H.md](PHASE4H.md)を参照してください。

Phase 4-Gでは`go_free_walk` → IR `free_walk` → `SportClient.FreeWalk()`を追加。管理者が対象機体で確認した`GO2_CONFIRMED_FREE_WALK_MODE`が未設定なら命令前に拒否する。SDK応答0の後、命令後の新しいDDS `SportModeState.mode`が確認値と一致するまで待ち、2秒以内に確認できなければ後続の移動を中断する。`move`/`turn`も実行直前に新しいDDS modeとの一致を要求する。番号100は一機体での観測値であり全機体の判定には使わない。詳細は[Phase 4-G](PHASE4G_FREE_WALK.md)。

Phase 4-Fでは同じ許可済みIRと`SportClient`の対応を、学校PCの`.venv-sdk`で動く固定`orin/motion_runner.py`に適用する。DDSは学校PC側`enp193s0`から直接接続する。実行前にはローカル読み取り専用状態の新鮮な受信と電池を確認し、追加の`GO2_ENABLE_LOCAL_MOTION=1`を要する。SSH実行方式はAPIで選べない。詳細は[Phase 4-F手順](PHASE4F_LOCAL_SDK.md)。

移動・旋回ブロックは指定時間内に`Move`を最大約10回/秒で再送し、終了時に`StopMove`を要求する。SDKの`Move`は応答を待たないAPIであり、戻り値0や再送回数は実際の移動・停止を証明しない。姿勢変更直後に命令が効くまでの時間は学校の機体で未検証。

公式の [Python SDK](https://github.com/unitreerobotics/unitree_sdk2_python) と [Go2の高レベル例](https://github.com/unitreerobotics/unitree_sdk2_python/blob/master/example/go2/high_level/go2_sport_client.py)、[SportClient実装](https://github.com/unitreerobotics/unitree_sdk2_python/blob/master/unitree_sdk2py/go2/sport/sport_client.py) を2026-11-26に確認。SDKは `unitree_sdk2py`、通信基盤はCycloneDDS。公式READMEは `cyclonedds==0.10.2` を指定。読み取りは `ChannelFactoryInitialize(0, ifname)` と `ChannelSubscriber` を使い、`rt/sportmodestate` の `SportModeState_`、`rt/lf/lowstate` の `LowState_` を購読する。以下の表と説明はPhase 4-Dの読み取り専用実装の記録であり、Phase 4-Eの動作経路は後述する。

|既存ブロック|SportClient高レベルAPI|Phase 4-Dの読み取り専用モード|
|---|---|---|
|立ち上がる|`StandUp()`|送信不可|
|座る・伏せる|`StandDown()`（既存の伏せる意味に合わせる）|送信不可|
|前進・後退|`Move(vx,0,0)`|送信不可|
|左右移動|`Move(0,vy,0)`|送信不可|
|左右旋回|`Move(0,0,vyaw)`|送信不可|
|停止|`StopMove()`|送信不可|
|待機|クライアント側の時間管理|実機実行不可|
|繰り返し|クライアント側の有界ループ|実機実行不可|
|バッテリー表示|`LowState_.bms_state.soc` を購読|読取のみ|

`SportModeState_`の位置、モード、旋回速度、胴体高さ、IMU姿勢角RPY、error_codeを表示する。姿勢は状態メッセージから確実に判定する仕様を確認できていないため「未判定」とする。バッテリーは低レベルの**状態**トピックを読むが、低レベルの**制御**トピックは使用しない。停止要求はローカルの模擬ジョブのみ停止し、実機へ`StopMove`を送らない。要求と実際の停止確認は別の概念であり、この版では実機停止の確認機能はない。手動操作を優先する。SDK戻り値から動作完了を判定する経路もない。

現行の動作実行API `/api/run` は実機モードで403。`UnitreeRobotAdapter.apply` は常に `MOTION_DISABLED` を送出する。設定やUIから実機動作を有効化する経路はない。特殊動作・関節制御・命令Publisherは実装しない。

SDK例外が`code`または`error_code`属性を持つ場合は、その値を接続ログのメッセージへ保存する。現行の購読APIにはSportClientの動作戻り値がないため、動作APIの戻りコードを取得したと主張しない。

フィールド定義の根拠: [SportModeState_ IDL生成コード](https://github.com/unitreerobotics/unitree_sdk2_python/blob/master/unitree_sdk2py/idl/unitree_go/msg/dds_/_SportModeState_.py)、[LowState_](https://github.com/unitreerobotics/unitree_sdk2_python/blob/master/unitree_sdk2py/idl/unitree_go/msg/dds_/_LowState_.py)、[BmsState_](https://github.com/unitreerobotics/unitree_sdk2_python/blob/master/unitree_sdk2py/idl/unitree_go/msg/dds_/_BmsState_.py)。

## Phase 4-E: 固定Orin実行スクリプト

公式の[Go2高レベル例](https://github.com/unitreerobotics/unitree_sdk2_python/blob/master/example/go2/high_level/go2_sport_client.py)と[SportClient実装](https://github.com/unitreerobotics/unitree_sdk2_python/blob/master/unitree_sdk2py/go2/sport/sport_client.py)を2026-12-10に再確認。Orin上の`motion_runner.py`は`StandUp`、`StandDown`、`Move`、`StopMove`だけを使う。旋回ブロックの°/sは`Move`に渡す前にrad/sへ変換する。開始・待機・繰り返し・電池表示はスクリプト内で処理する。特殊動作、関節制御、生成Pythonの実行は行わない。

PCとOrinの双方でIRを検証する。実機用の追加上限は移動0.2m/s、旋回30°/s、各移動2秒、待機3秒、反復5回、展開100命令、指定合計20秒。アプリ起動時の実機動作は無効で、`GO2_ENABLE_MOTION=1`と運営者承認コードの両方が必要。`GO2_ENABLE_READONLY`とは独立する。SSH状態受信が新しく、バッテリーが20%以上のときだけ開始する。

`SportClient`の戻りコードは送信要求の結果として記録し、機体動作や停止の完了とはみなさない。Orinは通信監視と実行時間監視を行い、終了時に`StopMove`を試みる。SSH断やSDKの停止要求失敗時は実際の停止を確認できないため、独立した停止手段が必要。実機での命令対応・停止確認は学校環境で未検証。

公開リポジトリの`setup.py`はバージョン`1.0.1`とPython 3.8以上、`cyclonedds==0.10.2`を指定し、同じリポジトリの`SportClient`には上記メソッドがある。ただしリリースタグがなく、学校のOrinに導入されたソースのコミットまではこの環境から照合できない。`Move`は`_CallNoReply`を使用するため、戻り値0は機体の命令受理・移動開始を証明しない。学校では導入済みソースのメソッドと実測挙動を確認する。
