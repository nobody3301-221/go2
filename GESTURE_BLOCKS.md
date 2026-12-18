# Sit・RiseSit・Hello・Heartブロック（Phase 4-H r6）

## 対応範囲

|Blocklyの表示|Blockly type|IR op|Unitree SportClient|
|---|---|---|---|
|座る（Sit）|`go_sdk_sit`|`sdk_sit`|`Sit()`|
|座位から立つ（RiseSit）|`go_rise_sit`|`rise_sit`|`RiseSit()`|
|手を振る（Hello）|`go_hello`|`hello`|`Hello()`|
|ハート（Heart）|`go_heart`|`heart`|`Heart()`|

既存作品の`go_sit`は引き続き`StandDown()`であり、画面名を「伏せる（StandDown）」に明確化した。`go_sdk_sit`とは別ブロックなので、保存済み作品の意味は変わらない。Blockly保存・復元、Python表示、検証済みIR、モック、固定ローカルSDKランナーに対応する。生成Pythonを実機で実行する方式ではない。

公式Python SDK 1.0.1の[`SportClient`](https://github.com/unitreerobotics/unitree_sdk2_python/blob/master/unitree_sdk2py/go2/sport/sport_client.py)には4メソッドが存在する。ただし**学校の機体でのSit・RiseSit・Hello・Heart動作は未試験**。SDKにメソッドがあることは、対象ファームウェアでの動作成功を意味しない。

## 実機経路の追加条件

新ブロックの実機実行は、従来の`GO2_ENABLE_MOTION=1`、`GO2_ENABLE_LOCAL_MOTION=1`、運営者承認コードに加えて、管理者による`GO2_ENABLE_GESTURES=1`が必要。初期状態では無効。SSH実行や任意のPython実行は追加していない。

学校の機体で読み取り専用のDDS観測と目視で確認した後、管理者が以下の状態対応を設定する。**表の数値はアプリへ固定していない。**

- `GO2_CONFIRMED_FREE_WALK_FIELD` / `GO2_CONFIRMED_FREE_WALK_MODE`: 姿勢・ジェスチャー命令を開始する前の歩行状態。既存の移動制限と同じ確認値を使う。
- `GO2_CONFIRMED_SIT_ERROR_CODE`: `Sit()`後に対象機体で観測・確認したDDS `error_code`。未設定ならSit命令の送信前に拒否する。
- `GO2_CONFIRMED_RISE_SIT_ERROR_CODE`: `RiseSit()`後に対象機体で観測・確認したDDS `error_code`。未設定ならRiseSit命令の送信前に拒否する。

座位の確認値が歩行の確認値と同じ、またはRiseSit後の確認値が座位と同じ場合は、DDSで姿勢遷移を区別できないため実機命令を拒否する。

`RiseSit()`は同じプログラム内で`Sit()`後の確認済みDDS状態を受信した場合だけ許可する。`Sit`・`RiseSit`・`Hello`・`Heart`の後は、後続の移動や次のジェスチャーに進む前に、明示的な「歩行モードに切り替える」ブロックと新しいDDS受信が必要。無条件で`FreeWalk()`を自動実行しない。姿勢・状態コードの一致は**実際の動作完了の証明ではない**。

## 時間監視と停止

実機の静的時間予算はSitとRiseSit各6秒、Hello7秒、Heart10秒。繰り返し・条件分岐を展開した合計が既存の20秒を超える作品は実機実行前に拒否する。バックエンド監視30秒、固定ランナーの実時間監視25秒、命令数100、速度・電池・DDS鮮度・承認条件は維持する。

姿勢・ジェスチャーの同期SDK呼び出しは別の`SportClient`で行い、主スレッドが約0.05秒ごとに停止要求、DDS受信、電池、全体時間、命令ごとの予算を確認する。中断時は短い応答待ち時間の別クライアントから`StopMove()`を要求し、終了時の既存停止要求も残す。**SDKの停止応答0でも物理停止は未確認**。制御サービスが応答しない場合、ソフトウェア停止が届く保証はない。独立した停止手段を必ず用意する。

これらの時間予算は安全側のアプリ内上限で、動作所要時間の保証ではない。[公式のGo2例](https://github.com/unitreerobotics/unitree_sdk2_python/blob/master/example/go2/high_level/go2_sport_client.py)はSDK応答待ちを10秒に設定している。非公式の[Go2動作資料](https://legion1581.github.io/unitree_webrtc_sdk/go2/sport/)では、Sit、Hello、Heartが数秒かかる動作として説明されているが、学校の機体で同じ所要時間になるとは限らない。

## 学校の管理者が確認すること

1. 旧ディレクトリと`data/`を残し、新版を別ディレクトリへ展開する。`data/`だけ引き継ぐ。SDK専用`.venv-sdk`は新ディレクトリに作成し、Node.jsは不要。
2. まずモックで新ブロックの順序・保存・Python表示・停止を確認する。次に実機命令を有効化せず、ローカルDDSの受信時刻、電池、`mode`、`error_code`、胴体高さを記録する。
3. 対象機体の姿勢と上記状態対応、制御権、周囲、リモコン等の独立した停止手段を管理者が確認する。新ブロックの追加設定はこの確認後に限る。
4. 最初の機体試験は各命令を単独・監督下で行い、SDK応答、DDS時系列、目視の動作、停止要求と実際の停止を別々に記録する。`Sit`後は`RiseSit`と`FreeWalk`の復帰条件を検証する。
5. 停止ボタン、DDS途絶、SDK非0応答、命令時間超過、`StopMove`失敗で後続命令が始まらず、画面が物理停止を確認済みと表示しないことを確認する。

開発環境ではモックSDKのみで検証しており、学校のGo2へ新ブロックの命令は送信していない。
