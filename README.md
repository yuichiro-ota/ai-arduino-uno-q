# 律 (Ritsu) — Arduino UNO Q 版バーチャルキャラクター (VRM + three.js + ROS 2)

VRMモデル「律」を Arduino UNO Q の画面に表示し、会話・視線追従・カメラの傾きへの反応を行います。
センサーと画面のやり取りは **ROS 2 (Jazzy)** で行い、ブラウザ（画面の律・iPhone の入力ページ）は rosbridge 経由で ROS 2 につながります。台車（メカナム4輪）も同じ ROS 2 の `/cmd_vel` で動かします。

```
                     UNO Q (192.168.3.80)                                   CT201 (192.168.3.16)
iPhone ─/remote─▶ nginx:8080 ─ /llm/* (+APIキー) ───────────────────▶ LiteLLM :4000 ─▶ Ollama
(Safari)            └ /rosbridge ─▶ rosbridge :9090 ◀──ROS 2──▶ ritsu_perception (深度カメラ Gemini 335・顔の見分け)
                                        ▲             ◀──ROS 2──▶ ritsu_memory (記憶・反応の記録 → ./data)
                                        │             ◀──ROS 2──▶ ritsu_base (台車) ─Bridge─▶ STM32 ─▶ L298N ×2 ─▶ モーター ×4
                         Chromium(kiosk) = 画面の律
```

- 48種類のモーション、8種類の表情、自動まばたき、呼吸、髪の揺れ（スプリングボーン）
- チャット入力 → LLM の返答を画面下側の吹き出し（縦置きモニターで読みやすい大きな文字、顔を隠さない位置）で表示し、返答の `[emotion:x][motion:y]` タグで表情とモーションを付ける。口パクあり（音声なし）
- **iPhone などから話しかけられる**: `http://192.168.3.80:8080/remote` を開くと、入力ページから画面の律に話しかけ、返事を受け取れる（複数台で同時に使える）
- 深度カメラで人の顔の位置を測り（`/ritsu/person`）、律の目線がその人を追う
- カメラ（IMU）が左右に15度以上傾くと、傾いた側へ「おっとっと」とよろける
- **目が合った人にだけ挨拶する**: 顔の向き（目と鼻の位置）からこちらを見ているかを判定し、通り過ぎるだけの人には話しかけない
- **近づいてくる人を迎える**: こちらを見ながら近づいてくると、嬉しそうに跳ねたり手を振ったりして迎える
- **離れた人をのぞき込む**: こちらを見ていた人が、一番近づいたところから 50cm ほど下がると（`context.js` の `STEP_BACK`）、カメラが寄って画面の向こうをのぞき込み「あれ?遠くて見えにくいです」（1分に1回まで）
- ~~去っていく人を見送る~~: 台車が動くと人がカメラの外に出るだけで見送ってしまうので、今は止めている（`brain.js` の `_onLeave` のコメントを外すと戻る）
- **ガラスに手**: 画面のすぐ前（45cm以内）に手を出すと、律も内側から、手のある高さ・位置に合わせて手を合わせる
- **相手に合わせた姿勢**: 人がいる間は体も少し相手へ向け、すぐ目の前の人には少しのけぞり、離れたところからこちらを見ている人には身を乗り出す
- **マスターの顔を覚える**: 入力ページの「マスター登録」で顔を登録すると（OpenCV SFace。顔の画像は保存せず、見分けるための数値だけを UNO Q の `data/faces/` に保存）、その人を「マスター」と呼んで親しく話す。知らない人として挨拶したあとで気づいたら「あっ、マスターでしたか」
- **LLM が反応を決める**: 来た・目が合った・近づいた・しばらく居てくれる人への反応は、LLM が今の状況と記憶を見て「何を言うか・どう動くか・何もしないか」を決める（4秒以内に答えが無ければ用意したセリフ）。手を合わせる・見送る・迎える・のぞき込む・よろけるなどの体の反応は待たずにすぐ動く
- **記憶**（`ros/ritsu_memory.py`）: 保存のたびに `data/backup/memory-日付.json` に控えを残し（14日分）、`memory.json` が壊れていたら（電源が急に切れたときなど）起動時に一番新しい控えから戻す。kiosk 画面は保存した記憶が届くまで memory ノードへ書かない（起動直後に空の記憶で上書きしないように）。 今日来た人・目が合った人・話してくれた人の数、話した人との会話の要約（LLM が1文にまとめる）、マスターとの会話の要約と前回会った日を `data/memory.json` に残し、会話に使う。ほかの人やマスターとの会話の中身は、マスター以外には話さない。次の人に前の人との会話は引き継がない
  - **律自身のこととマスターのこと**: 会話が途切れて LLM が空いているときに、たまった会話から「律が自分について言ったこと」（好きなもの・趣味・普段していること）と「マスターが自分について言ったこと」を抜き出して覚え（律 24件・マスター 20件まで）、毎回プロンプトに入れる。同じことを聞かれたら前と同じ答えにする。最初から決めておきたいことは `config.js` の `persona` に書く。覚えたことは `/remote` の「覚えたこと」で直せる
  - **言葉を教える**: 「UNO Q っていうのは、律が動いているコンピューターのことだよ」「ROS とはロボットを動かす仕組みだよ」のように話すと、その場で言葉と意味を覚え（40個まで）、聞かれたらその意味で説明する（話に出てきた言葉だけ意味までプロンプトに入れる）
  - **訂正**: 会話で「ラメーンじゃなくてラーメンだよ」「違うよ、律の好きな花はひまわりだよ」と言うと直す（「AじゃなくてB」「〇〇は△△だよ」の形は LLM を使わずに直し、それ以外は LLM にどれをどう直すか1行で答えさせる）。`/remote` の「覚えたこと」で一覧を見て、直す・消す・足すもできる（kiosk 画面の律へ `/ritsu/memory_edit` で送る）
- **反応の学習**: 挨拶（短く / 話しかけてと誘う / 質問する）と、しばらく居てくれる人への声かけ（動きだけ / 一言 / 質問）のやり方ごとに、そのあと30秒のうちに話しかけてくれたか・どれだけ居てくれたかを記録し（`data/log/日付.jsonl`）、結果のよいやり方を多めに選ぶ（2割は試しに別のやり方）。マスターへの反応は数えない。`docker logs ritsu-memory` で10分ごとに集計が出る
- 会話が無いと1〜2分に1回カメラが目元まで寄ってのぞき込む、話しかけると胸から上へ寄る、物音に振り向く
- 一定間隔で独り言やダンスをする暇つぶし行動
- **今の状況に合わせた会話**（`renderer/js/context.js`）: 日時・時間帯・季節・平日/土日/祝日（振替休日を含む）・季節の行事・天気（Open-Meteo、`config.js` の `weather` で場所を設定）・カメラ前の人の距離を LLM に渡し、会話が無い間は約20秒に1回しゃべり、そのうち約30秒に1回は LLM が状況から毎回違う独り言を作る（`config.js` の `idleMinSec` / `idleMaxSec` / `idleSpeakChance` / `llmIdleChance`）。残りは状況に合わせて用意したセリフから選ぶ。人が来たら時間帯に合った挨拶、とても近いと照れる
- **声で話す**（`renderer/js/voice.js`、`voice-server/`）: USB スピーカーフォン（Anker PowerConf）で聞いて話す。話している区間を音量で切り出して CT200 の Whisper で文字にし、返事を VOICEVOX（WhiteCUL ノーマル）で読み上げ、声の大きさに合わせて口を動かす。最初の文ができたらすぐ話し始める。相手が話している間は聞く姿勢で小さくうなずき、話し終わったら「うんうん」「なるほど」と相槌（先に作っておいた声なので待たない）、返事に時間がかかると「えっと……」。いつでも聞く（返事を考えている間だけ聞かない。`needPerson: true` にするとカメラに人が映っている間だけ）。「律ちゃん」「りっちゃん」（愛称）どちらで呼んでも自分のことと分かる。独り言も声に出す（`idleAloud: false` で人がいるときだけ）。読み上げでは「℃」を「度」、「%」を「パーセント」、人を指す「方」を「かた」、「そんな風に」の「風」を「ふう」と読む（字幕は漢字のまま。`voice.js` の `READ_FIX` に足せる）。画面右下に「VOICEVOX:WhiteCUL」と表示（VOICEVOX の利用条件）
  - **話しかけが最優先**: 律がしゃべっている途中でも、はっきりした声が続くと（約0.26秒）律の声を止めて聞く（割り込み。スピーカーから漏れた律の声で止まらないよう、その間は「声」とみなす大きさを上げる）。`/remote` から話しかけたときも、しゃべっている独り言を止め、独り言・反応のための LLM 問い合わせを打ち切って返事を先にする。割り込みを止めるときは `voice.bargeIn: false`
  - マイクの様子は `/remote` の「マイク」で見られる（音の大きさと声とみなす大きさ・聞いているか・最後に文字にした言葉。kiosk 画面が `/ritsu/voice_status` で1秒ごとに送る）。マイクの音は AudioWorklet で取り込む。聞こえないときは URL に `&capture=script` を付けると古い方式（ScriptProcessor）になる
- **静かにする**: 「静かに」「黙って」「うるさい」などと言われる（声でもチャットでも）と、5分間は自分からしゃべらない（独り言・挨拶などの反応は動きだけ。話しかけられたら答える）。「話していいよ」「もういいよ」などで取り消す。左上のスピーカーの絵が緑で「話す」/ 灰色に×で「黙る（残り○分）」になり、押しても切り替えられる。コンソールでは `RITSU.quiet()` / `RITSU.quiet(0)`
- **最近のニュース**: memory ノードが30分ごとに Yahoo!ニュース・トピックスの見出し（主要・エンタメ・スポーツ・科学・IT）を取り、事件・事故・災害などの暗い見出しを除いて律に渡す。聞かれたら答え、会話が無い間の独り言でもときどき話題にする（`config.js` の `newsIdleChance`）。見出しに無い内容は推測で話さない
- **考え中の「・・・」**: LLM に問い合わせている間は吹き出しに「・・・」を出す（話しかけへの返事はすぐ、独り言や反応は0.4秒たっても答えが無いときだけ）
- **返答の検証**: LLM の返答から知らない表情・モーション名、崩れたタグ、記号、絵文字、名前の前置きを取り除き、長すぎる返答は文の区切りで切る。日本語でない返答は使わない
- `renderer/models/avatar.vrm` を差し替えるだけで別の VRM（0.x / 1.0）に変えられる。ファイルが無い場合は内蔵モデルで起動する

## ファイル構成

| パス | 内容 |
|---|---|
| `docker-compose.yml` | `renderer`（nginx）、`rosbridge`、`perception`（人検出）、`memory`（記憶・反応の記録）、`base`（台車）、`lidar`（LiDAR）。ROS 2 のノードはホストネットワーク + `ipc: host`。`.env` の `COMPOSE_PROFILES`（`main` / `camera`）で、その機械で動かすものを選ぶ |
| `ros/ritsu_lidar.launch.py` | LiDAR（RPLIDAR C1）の起動。`sllidar_ros2` のノード（`/scan`）と TF `base_link → laser` |
| `ros/ritsu_entry.sh` | ROS 2 のコンテナの入口。`RITSU_LINK_IPS` があれば ROS 2 の通信を有線LAN（UNO Q 2台の間）と同じ機械の中だけにする |
| `.env` | **LiteLLM の接続先とAPIキー**（`.env.example` からコピー。配信されない場所にある） |
| `nginx/default.conf.template` | 起動時に `.env` の値を埋め込む nginx 設定。`/llm/` を LiteLLM に中継してキーを付ける。`/rosbridge` を rosbridge に中継、`/remote` で入力ページを返す |
| `ros/Dockerfile` | ROS 2 Jazzy のイメージ（rosbridge、Orbbec SDK、OpenCV、顔検出モデル YuNet、顔の見分けモデル SFace） |
| `ros/ritsu_perception.py` | 人検出・傾き・マスターの顔の見分けの ROS 2 ノード |
| `ros/ritsu_memory.py` | 記憶（`data/memory.json`）と反応の記録（`data/log/`）、ニュースの見出しの取得の ROS 2 ノード |
| `ros/ritsu_base.py` | 台車の ROS 2 ノード（`/cmd_vel` → 4輪の速さ → STM32、エンコーダー → `/odom`） |
| `arduino/ritsu-base/` | UNO Q の STM32 に書き込むスケッチ（App Lab のアプリの形。L298N 2枚・エンコーダー付きモーター4個の速さ制御） |
| `data/` | 記憶・反応の記録・登録した顔の数値（UNO Q の中だけ。Git の管理外） |
| `voice-server/` | CT200 に入れる声のサーバー: `stt_server.py`（faster-whisper の文字起こし :8100）と `setup-ct200.sh`（Whisper と VOICEVOX ENGINE を systemd サービスとして入れる） |
| `renderer/js/voice.js` | マイクで聞く（区間の切り出し → /stt）・読み上げ（/tts）・口の動き |
| `renderer/config.js` | モデル名（`chat` / `chat-large`）、タイムアウト、暇つぶし・のぞき込みの間隔、描画の重さ |
| `renderer/index.html` | 画面（three.js / three-vrm / roslib.js は jsdelivr CDN から読み込み） |
| `renderer/remote.html` | iPhone などから話しかける入力ページ |
| `renderer/js/ros.js` | rosbridge への接続（自動再接続・購読のやり直し） |
| `renderer/js/context.js` | 今の状況（日時・季節・祝日・カメラ前の人） |
| `renderer/js/brain.js` | LLM 呼び出し、返答の検証、状況に合わせた独り言・挨拶、LLM が決める反応、記憶、反応の学習 |
| `renderer/js/main.js` | シーン、カメラワーク、吹き出し、口パク、チャット UI、ROS 2 連携 |
| `renderer/js/vrm_avatar.js` / `character.js` / `motions.js` | VRM 制御、内蔵モデル、モーション定義 |
| `kiosk/ritsu-kiosk.sh` | キオスク表示の起動スクリプト |

## 1. LiteLLM（CT201）

- systemd の `litellm.service`。設定は `/etc/litellm/config.yaml`、キーは `/etc/litellm/litellm.env` の `LITELLM_MASTER_KEY`
- ritsu が使う model_name は次の2つ

| model_name | 中身 |
|---|---|
| `chat` | gemma3:4b（192.168.3.17 のみ） |
| `chat-large` | gemma3:12b（192.168.3.3 のみ。失敗したら `chat` に切り替わる） |

確認（UNO Q 上で実行）:

```bash
curl -s http://192.168.3.16:4000/v1/models -H "Authorization: Bearer <key>"
```

## 2. 設定

```bash
cp .env.example .env    # LITELLM_URL / LITELLM_KEY を記入
chmod 600 .env
```

モデルは `renderer/config.js` の `llmModel` で選びます（`chat` / `chat-large`）。一時的に切り替えるときは `http://localhost:8080/?model=chat-large` のように指定できます。

## 3. UNO Q へ配置して起動

UNO Q には GitHub の Deploy key（読み取り専用）を登録してあります。

```bash
# 初回
cd ~/ritu && git clone git@github.com:yuichiro-ota/ai-arduino-uno-q.git
cd ai-arduino-uno-q
cp .env.example .env && chmod 600 .env   # LITELLM_KEY を記入（.env は Git の管理外）
docker compose up -d --build

# 更新（WSL で push したあと）
cd ~/ritu/ai-arduino-uno-q && git pull
```

`git pull` で取り込んだ `config.js` や JS の変更、VRM の差し替えは、ブラウザを再読み込みするだけで反映されます。`.env` を変えたときは `docker compose up -d --force-recreate` を実行してください。

画面右上の **LLM** ランプが緑なら LiteLLM に接続できています。

## 4. キオスク表示（UNO Q の画面に全画面で表示）

UNO Q のデスクトップは LightDM + Xfce（X11 `:0`）です。映像は USB-C ハブの DisplayPort（`DP-1`）から出ます。

```bash
# arduino ユーザーで自動ログイン
sudo mkdir -p /etc/lightdm/lightdm.conf.d
printf '[Seat:*]\nautologin-user=arduino\nautologin-session=xfce\n' | sudo tee /etc/lightdm/lightdm.conf.d/50-ritsu-autologin.conf
sudo groupadd -f autologin && sudo gpasswd -a arduino autologin

# ログイン後に kiosk/ritsu-kiosk.sh を起動
mkdir -p ~/.config/autostart
cp kiosk/ritsu-kiosk.desktop ~/.config/autostart/
sudo reboot
```

`kiosk/ritsu-kiosk.sh` が行うこと:
- 画面を縦向きに回転（`ROTATE`、既定は `right`）
- 画面の自動消灯と省電力を無効化
- Chromium を `--ignore-gpu-blocklist --use-angle=gles` 付きで、`?lite=1`（軽量描画）を開いて起動

注意点:
- **GPU（Adreno 702）**: 標準の描画のままだと GPU が固まり（`dmesg` に `gpu lockup`）、画面が消えます。`?lite=1` で回避しています。どこまで軽くするかは `renderer/config.js` の描画設定で調整します。
- **画面が映らない、または映ってすぐ消える**: Xfce のディスプレイ設定が壊れている場合があります。`~/.config/xfce4/xfconf/xfce-perchannel-xml/displays.xml` を退避して `sudo systemctl restart lightdm` を実行してください。
- **SSH から画面を操作するとき**: `DISPLAY=:0` を付けます。MobaXterm などで X11 転送が有効だと、Windows 側に表示されます。

## 5. ROS 2 トピック

| トピック | 型 | 送る側 → 受け取る側 | 内容 |
|---|---|---|---|
| `/ritsu/chat_user` | `std_msgs/String` | 入力ページ・画面のキーボード → 画面の律 | JSON `{"text":"...","from":"..."}`（素の文字列でも可） |
| `/ritsu/say` | `std_msgs/String` | 画面の律 → 入力ページ | JSON `{"text":"...","emotion":"happy","motion":"wave","source":"llm/fallback/idle"}` |
| `/ritsu/thinking` | `std_msgs/Bool` | 画面の律 → 入力ページ | 返事を考え中 |
| `/ritsu/person` | `geometry_msgs/PointStamped` | 人検出 → 画面の律 | 顔（両目の中点）の位置 [m]。`camera_color_optical_frame`（x:右、y:下、z:前） |
| `/ritsu/person_present` | `std_msgs/Bool` | 人検出 → | 人を見失ったら false |
| `/ritsu/camera_alive` | `std_msgs/Bool` | 人検出 → 画面の律 | 2秒ごとの生存通知（画面右上の CAMERA ランプ: 緑=人を検出中、黄=人はいない、灰=通知なし） |
| `/ritsu/looking` | `std_msgs/Bool` | 人検出 → 画面の律 | 顔がこちら（カメラ）を向いているか。変化したとき＋2秒ごと |
| `/ritsu/hand_near` | `geometry_msgs/PointStamped` | 人検出 → 画面の律 | 画面のすぐ前（`TOUCH_DIST` 以内）の手の位置 [m]、光学座標系。ある間は毎回 |
| `/ritsu/tilt` | `geometry_msgs/Vector3` | 人検出 → 画面の律 | カメラの傾き [度]。x=roll（左右）、y=pitch（前後）。起動時を0度。左右15度以上で「おっとっと」（8度未満に戻るまで再発動しない） |
| `/camera/imu` | `sensor_msgs/Imu` | 人検出 → | 加速度の生データ（`linear_acceleration` のみ） |
| `/ritsu/person_id` | `std_msgs/String` | 人検出 → 画面の律 | JSON `{"id":"master"または"","score":0.52}` 顔で見分けた相手。変化したとき＋2秒ごと（顔を登録していないときは送らない） |
| `/ritsu/enroll` | `std_msgs/String` | 入力ページ → 人検出 | JSON `{"action":"add"}` でマスターの顔を登録（約4秒で6枚）、`{"action":"clear"}` で消す |
| `/ritsu/enroll_status` | `std_msgs/String` | 人検出 → 入力ページ | JSON `{"state":"capturing/done/failed/cleared","count":n}` |
| `/ritsu/memory` | `std_msgs/String` | 記憶 → 画面の律 | JSON 覚えていること `today` / `master`、反応の結果 `stats`、ニュースの見出し `news`。5秒ごと |
| `/ritsu/memory_put` | `std_msgs/String` | 画面の律（kiosk） → 記憶 | JSON `{"key":"today/master","value":{...}}` |
| `/ritsu/log` | `std_msgs/String` | 画面の律（kiosk） → 記憶 | JSON 来訪・反応・その結果の記録（`data/log/日付.jsonl` に追記） |
| `/cmd_vel` | `geometry_msgs/Twist` | 入力ページ（など） → 台車 | `linear.x` 前 [m/s]・`linear.y` 左 [m/s]・`angular.z` 左回り [rad/s]。0.5秒来なければ止まる |
| `/odom` | `nav_msgs/Odometry` | 台車 → | エンコーダーから求めた動いた量（`odom` → `base_link`） |
| `/ritsu/turn` | `std_msgs/String` | 画面の律（kiosk）・入力ページ → 台車 | JSON `{"reason":"greet","sec":8}` 台車ごと人の方を向く |
| `/ritsu/turn_enable` | `std_msgs/Bool` | 入力ページ → 台車 | 人の方を向くか |
| `/ritsu/walk` | `std_msgs/String` | 画面の律（kiosk）・入力ページ → 台車 | JSON `{"on":true,"sec":60}` おさんぽモード |
| `/ritsu/follow` | `std_msgs/String` | 画面の律（kiosk）・入力ページ → 台車・カメラ | JSON `{"on":true,"sec":300}` フォローモード（台車がやめたときも `{"on":false}` を送る） |
| `/ritsu/follow_target` | `std_msgs/String` | カメラ → 台車 | JSON `{"x","d","face","lost","obstacle"}` フォロー中だけ。ついていく人の位置 [m] と、その人を除いた障害物 |
| `/ritsu/obstacle` | `std_msgs/String` | 人検出 → 台車 | JSON `{"front":0.82,"left":null,"right":1.30}` 前方の障害物までの距離 [m]（null は無し） |
| `/ritsu/base_event` | `std_msgs/String` | 台車 → 画面の律（kiosk） | JSON `{"type":"blocked","by":"move/manual","dist":0.32,"free":"left/right/null"}` 障害物で前に進むのを止めた |
| `/ritsu/move` | `std_msgs/String` | 画面の律（kiosk） → 台車 | JSON `{"action":"back/forward/left/right"}` 少しだけ動く |
| `/ritsu/base_test` | `std_msgs/String` | 入力ページ → 台車 | JSON `{"wheel":0-3,"pwm":120,"sec":1}` 1輪だけ回す（配線・向きの確認） |
| `/ritsu/base_status` | `std_msgs/String` | 台車 → 入力ページ | JSON `{"ok":true,"error":"","fault":[],"enc_b":[B相で向きを読めている車輪],"speed":[4輪 m/s],"cmd":[vx,vy,wz]}` 0.5秒ごと |

- `/ritsu/chat_user` に応答するのは、URL に `?kiosk=1` を付けて開いた画面（キオスク表示）だけです。PC などで `index.html` を開いて確認しても、二重に返事をしません。
- ROS 2 のコマンドで試す例: `docker exec -it ritsu-base /app/ritsu_entry.sh ros2 topic echo /ritsu/person`（`docker exec` はコンテナの入口を通らないので、`/app/ritsu_entry.sh` を前に付けて ROS 2 の環境と有線LANの設定を読み込む）
- 別のマシン（台車の Jetson など）の ROS 2 からも、同じネットワーク・同じ `ROS_DOMAIN_ID`（既定 0）ならトピックが見えます。

## 声（マイク・スピーカー）

```
Anker PowerConf ─USB─ UNO Q  Chromium(律) ─ /stt/ ─▶ CT200 ritsu-stt  :8100  (Whisper large-v3-turbo, GPU)
                                         └ /tts/ ─▶ CT200 ritsu-tts  :50021 (VOICEVOX ENGINE, GPU)
```

1. **CT200 に声のサーバーを入れる**（Proxmox 本体で。ディスクの空き約10GB、CT200 のメモリを 7〜8GB に増やしてから）
   ```bash
   pct set 200 -memory 8192
   pct push 200 voice-server/setup-ct200.sh /root/setup-ct200.sh
   pct push 200 voice-server/stt_server.py  /root/stt_server.py
   pct exec 200 -- bash /root/setup-ct200.sh
   ```
   VOICEVOX のダウンロード（約2.8GB）と Whisper のモデル（約1.6GB）で、初回は時間がかかります。状態は `pct exec 200 -- journalctl -u ritsu-stt -u ritsu-tts -f`。
2. **UNO Q**: `git pull` → `docker compose up -d --force-recreate renderer`（nginx に /stt/ /tts/ の中継が増えるため）。中継先は既定で CT200（`.env` の `STT_URL` / `TTS_URL` で変えられる）
3. **UNO Q の既定のマイク・スピーカーを PowerConf にする**
   ```bash
   pactl list short sinks; pactl list short sources          # PowerConf の名前を確認
   pactl set-default-sink   <alsa_output.usb-...PowerConf...>
   pactl set-default-source <alsa_input.usb-...PowerConf...>
   ```
   そのあとキオスクを起動し直す（`kiosk/ritsu-kiosk.sh` はタップなしで音を出し、マイクの許可を自動で出すオプション付き）
4. 画面左上に **MIC** ランプが出る: 緑=聞いている / 黄=声を聞き取り中・文字にしている / 灰=マイクが使えない

- 設定は `config.js` の `voice`（声の種類・速さ・音量、人が映っている間だけ聞くか、誰もいないときの独り言も声に出すか）。`voice: null` で声を使わない
- 声で話すのは kiosk 画面だけ。PC で試すときは `http://localhost:8080/?voice=1`（マイクは `localhost` か https でしか使えないので、PC で動かした律の画面で試す）
- 聞き取った言葉は入力ページの履歴に「声で」と出る
- PowerConf はバッテリー入りなので、つなぎっぱなしで長く使うと電池が傷みやすい

## 記憶・ニュース（memory ノード）

- 環境変数: `LEARN_DAYS`（反応の結果を集計する日数、既定 30）、`NEWS_FEEDS`（Yahoo!ニュース・トピックスの種類をカンマ区切り。既定 `top-picks,entertainment,sports,science,it`。ほかに `domestic` `world` `business` `local`。空にするとニュースを取らない）
- 除く見出しの言葉は `ros/ritsu_memory.py` の `NEWS_BLOCK`。取れた見出しは `docker logs ritsu-memory` に出る
- Yahoo!ニュースの RSS は個人での利用を想定したもの。お店などで使うときは利用規約を確認してください

## 6. 深度カメラ（Orbbec Gemini 335）

`perception` サービス（`ros/ritsu_perception.py`）が人検出です。カラー映像から OpenCV の YuNet で顔を検出し、深度から3次元の位置を求めて `/ritsu/person` に送ります。IMU（加速度）からカメラの傾きも求めます。

```bash
docker compose up -d --build              # 律の画面・rosbridge・人検出をまとめて起動
docker logs -f ritsu-camera               # 検出状況が5秒ごとに出る
```

- 環境変数: `CAMERA_ROTATE`（カメラを縦置きしたとき 90/180/270）、`PERCEPTION_FPS`（1秒あたりの検出回数、既定 8）、`IMU_ROLL_SIGN`（傾けた向きと律がよろける向き。Gemini 335 実機に合わせて既定は -1）、`LOOK_YAW`（こちらを見ているとみなす顔の向き、既定 0.2 ≒ 20度。挨拶されにくければ大きく）、`TOUCH_DIST`（手を合わせる距離、既定 0.45m）、`MASTER_MATCH`（登録した顔とみなす類似度、既定 0.40。別の人をマスターと呼ぶなら上げる、本人なのに呼ばれなければ下げる）、`DEBUG_SNAPSHOT`（1 で確認用画像を `:8080/debug/camera.jpg` に出す。LAN 内の誰でも見えるので確認後は外す）
- カメラから10秒映像が来なければ、自動で開き直します。
- マスターの顔は、`http://192.168.3.80:8080/remote` の「マスター登録」→ カメラの正面で「登録」を押して約4秒じっとする、で登録します。眼鏡の有無・明るさ・少し違う向きで何回か登録すると見分けやすくなります（最大60枚分）。見分けは70px以上の大きさの、ほぼ正面の顔だけで、1秒に1回行います。ログの `id=master(0.62)` が見分けた結果と類似度です。入力ページは LAN 内の誰でも開けるので、登録ボタンも誰でも押せます。
- 開発PC（WSL）で使うときは、Windows 側で usbipd-win を使ってカメラを WSL に渡します（`usbipd bind --busid <BUSID>` → `usbipd attach --wsl --busid <BUSID>`）。

## 7. 台車（メカナム4輪）

UNO Q の STM32 が L298N 2枚で Yahboom 520 エンコーダーモーター（12V・減速1:40・300rpm・ホール式 11ライン）を4個動かし、
Linux 側の `base` サービス（`ros/ritsu_base.py`）が `/cmd_vel` を4輪の速さに直して Bridge（arduino-router）経由で送ります。

**配線**（EN は PWM のピン。L298N の1枚目が左側、2枚目が右側で、どちらも A 側が前輪・B 側が後輪）

| 車輪 | L298N | EN | IN | エンコーダー A相 / B相 |
|---|---|---|---|---|
| 左前 | ① ENA・IN1/IN2・OUT1/OUT2 | D3 | D2 / D4 | D11 / A4 |
| 左後 | ① ENB・IN3/IN4・OUT3/OUT4 | D10 | A0 / A1 | D0 / D13 |
| 右前 | ② ENA・IN1/IN2・OUT1/OUT2 | D5 | D7 / D8 | D6 / A5 |
| 右後 | ② ENB・IN3/IN4・OUT3/OUT4 | D9 | A2 / A3 | D1 / D12 |

- EN のピンにはスケッチで `pinMode()` をしない（UNO Q では `analogWrite` の PWM が出なくなる）

- 配線を確かめるときは、モーターのバッテリーを外して車輪を手で回し、`/remote` の「動かす」の車輪の速さで、回した車輪の欄が動くか見る
- 回った向きは B相で読む。B相の極性は最初に少し回したときに自動で合わせ、読めない車輪は回した向きとみなす（`/remote` の「動かす」に「B相 左前・…」と読めている車輪が出る）

- バッテリーの −・L298N 2枚の GND・UNO Q の GND を必ずつなぐ。L298N の 5V 出力は UNO Q につながない（UNO Q は USB-C から給電）
- エンコーダーの電源は UNO Q の **3.3V** から取る（5V だと信号も 5V になり、UNO Q のピンを傷める）
- L298N は1チャンネル 2A まで、モーターはロックすると 4A 流れる。スケッチは PWM を 220 までにし、強く回しているのに1秒回らない車輪は止める

**書き込みと起動**
1. Arduino App Lab で「Create new app」→ `ritsu-base` を作り、`sketch/sketch.ino` に `arduino/ritsu-base/sketch/sketch.ino` を貼って Run（Arduino_RouterBridge はコアに入っているので足さなくてよい）。
   **アプリが動いている間だけ** STM32 が arduino-router に `base_set` を登録する（止めると `method base_set not available`）。アプリ一覧の「⋮」→ **Run at startup** をオンにして、起動時に自動で動かす
2. `docker compose up -d --build base`。`docker logs -f ritsu-base` で「STM32 とつながらない」が出なければつながっている
3. 台車を浮かせて、`/remote` の「動かす」→「1輪ずつ試す」で各車輪が前へ進む向きに回るか確かめる。違う車輪が回ったら配線を、逆に回ったら `.env` の `WHEEL_INVERT`（左前,右前,左後,右後。既定 `1,0,1,0`）を直す
4. 十字ボタンを押している間だけ動く（↺↻ はその場で回る）。離すか画面を閉じると止まり、指令が0.5秒届かなければ台車側でも止まる

**人の方を向く**: 律が反応すると決めたとき（挨拶・目が合った・近づいてきた・マスターが来た・しばらく居てくれる人への声かけ・のぞき込み）と、声で話しかけられたときに、台車がその場で回って相手を正面にとらえる（`/ritsu/turn`）。
- 台車のノードが深度カメラの顔の位置（`/ritsu/person`）を見ながら回り、正面から 5度以内に入ったら止まる。頼まれたときのずれが 10度以内なら回らない（目線だけで追う）
- 律が「何もしない」を選んだとき、静かにしているとき、`/remote` から話しかけたとき（目の前の人とは限らない）は向かない
- 顔を見失う・8秒たつ・十字ボタンで動かすとやめる。回る速さは最大 0.4rad/s（約23度/秒、`TURN_MAX`）
- `/remote` の「動かす」の「人の方を向く」で切り替え、「こっちを向いて」で試せる。人から離れるように回るときは `.env` に `TURN_SIGN=-1`

**「こっち向いて」**: 声やチャットで「律ちゃん、こっち向いて」と頼むと、ずれが小さくても正面まで向き直る。顔がカメラに映っていなければ（横や斜め後ろから呼んだとき）、最後に顔を見た側へ回りながら探し（最大 150度）、見つけたら正面に合わせる。`/remote` の「こっちを向いて」も同じ

**障害物よけ**: カメラのノードが深度画像から台車の前方の障害物までの距離を「正面（台車の幅の通り道）・左・右」に分けて出し（`/ritsu/obstacle`）、正面の物が 0.4m（`OBSTACLE_STOP`）より近い間は、台車のノードが**前に進む指令だけ止める**（その場で回る・下がるはできる。十字ボタン・「前に来て」・「こっちおいで」どれも同じ）。
- 「前に来て」などで止まったら、律が「前に何かあって、これ以上進めません。左のほうは空いています。」と知らせる（空いている側は 4-link-robot の Jev の決め方と同じく、空いている方・両方なら広い方）。十字ボタンのときは `/remote` の「動かす」に「障害物[m] 前 0.32 左 - 右 1.10（前に近いので進みません）」と出る
- 床と障害物は高さで分ける。カメラの高さと下向きの角度は、深度の画像の下半分から床の面を見つけて自動で求める（`FLOOR_AUTO=1`、2秒ごと。ログに `floor h=0.45m pitch=+10(auto)`）。床が見えないうちや `FLOOR_AUTO=0` のときは `.env` の `CAMERA_HEIGHT`（床からカメラまで [m]、既定 1.0）と `CAMERA_PITCH_DEG`（カメラの下向きの角度、既定 0）を使う。高さが合っていないと、何も無いのに前・左・右とも同じくらいの距離に「物」が出る（床を物と見ている）。`ROBOT_HALF_WIDTH`（台車の幅の半分+余裕、既定 0.2m）、映り込む台車自身を除く `OBSTACLE_MIN`（既定 0.15m）も変えられる。`docker logs ritsu-camera` の5秒ごとのログに `obstacle front=… left=… right=…` が出るので、何も無いのに数字が出るときは高さ・角度を見直す
- 見えるのは前方（カメラの画角）だけ。後ろと、カメラより低くて近い物（画角の下に入る物）は見えない

**おさんぽモード**: 「おさんぽ」（「りっちゃん、おさんぽ」のように一言だけでも）「お散歩して」「おさんぽモード」「歩き回って」と頼むか、`/remote` の「動かす」の「おさんぽ」をオンにすると、1分間ゆっくり（0.08m/s、`WALK_SPEED`）前に進み、正面 0.7m（`WALK_CLEAR`）以内に物が見えたら、その場で空いている方へ回って、正面が空いたらまた進む（`/ritsu/walk`）。
- どちらへ行くかは LLM に選ばせる（4-link-robot の Jev と同じく、選択肢の1語だけ答えさせる）。台車のノードが、前・左・右の空き、人の向きと距離、スタートから見た今の向き、最近選んだ動きを文にして、nginx の `/llm` 経由で LiteLLM（`chat`）に聞く
  - 正面がふさがったら、止まって LEFT / RIGHT を聞き、正面が空くまでその向きに回る（`/remote` に「次の向きを考えている」）
  - 広い所では8秒ごと（`WALK_LLM_EVERY`）に FORWARD / LEFT / RIGHT / PERSON（見えている人の方へ）を聞く。LEFT / RIGHT は40度向きを変えてまた進む。答えを待つ間も進む
  - 選択肢は空いている向きだけにする（正面がふさがっていれば FORWARD を出さない）。前に出る判断は LLM に任せず、正面 0.4m の安全装置も働く
  - 2秒で答えが無い・LLM につながらないときは、決まりごと（`walk_decide`: 空いている方・両方なら広い方）で決める。つながらなかったら60秒は聞かない。`WALK_LLM=0` で決まりごとだけにできる
  - ログに `おさんぽ: 正面 0.52m に物 → RIGHT (LLM 0.8秒)` のように、選んだ動きと決め方が出る
- 後ろは見えないので下がらず、その場で回る。200度回っても正面が空かなければやめる
- 「止まって」「お散歩おしまい」・スイッチをオフ・十字ボタンを触る・1分たつ・カメラから障害物の知らせが5秒続けて来なくなる、でやめる（少し途切れただけなら、その場で止まって待つ）。時間で終わったときやまわりが見えないときは、律がそう言う
- 正面 0.4m で前進を止める安全装置はおさんぽ中も働く
- おさんぽ中・フォロー中は、独り言と、しばらく居てくれる人への声かけをしない（台車の知らせ `/ritsu/base_event` で始め・終わりを知る）。話しかけられたら答える
- 動く頼みの返事と、おさんぽ・フォローの始め・終わりの言葉は最後まで言う。言っている間（読み上げにかかる時間の見込み）は聞かず（動き出したモーターの音を声と間違えて割り込んだり、別の会話を始めたりしないように）、独り言・反応もしない。終わったあと5秒も独り言・反応をしない

**フォローモード**: 「ついてきて」「フォローして」「一緒に来て」と頼むか、`/remote` の「動かす」の「フォロー」をオンにすると、正面にいる人の方を向きながら、0.7m（`FOLLOW_DIST`）あけてゆっくり（最大 0.15m/s、`FOLLOW_SPEED`）ついていく（`/ritsu/follow`）。
- 台車のカメラは低いので、近くに立つ人の顔は画角の上に出て見えない。そのため顔ではなく、深度を上から見た地図の「かたまり」（胴体と足）で追う。始めるときは、顔が見えていればその真下のかたまり、見えなければ正面 30度・3.5m 以内でいちばん近い「人くらいの大きさ」（幅 15〜90cm で、床から 0.9m くらいまで届く）のかたまりを「この人」と決め、あとは前の位置のすぐ近くのかたまりを追う。顔が見えたら確かめ直す（`ritsu_perception.py` の `FollowTracker`）。狭い部屋では人と家具・壁が1つのかたまりにつながるので、顔の真下や前の位置のまわり 22cm だけを見て人の位置を決める（狭い部屋で始めるときは律のほうを向く。顔か人の形で 8秒確かめられなければ見失ったとみなす）。UNO Q では数 fps しか処理できないので、前に見た位置は台車の動き（`/odom`）で補正し、探す範囲は前に見つけてからの時間で広げる。フォロー中は顔の見分け（マスター）を休んで処理を軽くする
- 人との間に物があれば、4-link-robot の Jev と同じ形の判断（`ritsu_base.py` の `follow_decide`: 進む・左・右・待つ）で、空いている側（横の物まで 0.5m 以上）へ**向きを変えずに横へ**動いてよける（メカナム）。両側とも空いていれば人のいる側、両側とも塞がっていれば待つ。障害物の判断ではついていく人自身は除く。よけ方は速さが要るので LLM を使わない
- 両側とも塞がって待つのが続いたら、LLM に「待つ（WAIT）・声をかける（CALL: 律が「前がふさがっていて、ついていけません」と言う）・やめる（GIVEUP）」から選ばせる（6秒ごと。GIVEUP は20秒待ってから選択肢に出す）。ログに `フォロー: 人との間が塞がって 2秒 → CALL (LLM 0.7秒)` のように出る
- 0.8m より近ければ止まって待つ。後ろは見えないので下がらない。人が大きく横に動いたら、先に向きを合わせてから進む。人の向きのずれが 12度（すぐ近くで待っているときは 20度）以内なら回らない（細かく回り続けないように）
- 見失ったら、LLM に「その場で待つ（WAIT）・左へ回って探す（LEFT）・右へ回って探す（RIGHT）」から選ばせる。最後に見えた向き・距離と、見失う前に人が左右・遠近どちらへ動いていたかを渡す。回るのは90度まで。見つかればそのままついていき、待つ・回り終わってから4秒見つからなければやめて律が「見失ってしまいました」と言う。ログに `フォロー: 見失った(最後は 右に19度 1.6m・右へ動いていた(36度)) → RIGHT (LLM 0.5秒)` のように出る
- LLM が2秒で答えない・使えないときは決まりごと（塞がったら1回だけ声をかけて待つ / 最後に見えた側・動いていた側へ回り、正面で消えたなら待つ）。`.env` に `FOLLOW_LLM=0` で決まりごとだけ始めて3秒で人が決まらなければ「ついていく人が見つかりません」
- 「止まって」「もうついてこなくていいよ」・スイッチをオフ・十字ボタンを触る・おさんぽを始める・5分たつ、でやめる。正面 0.4m の安全装置はフォロー中も働く
- 苦手: 人が柱や壁・別の人にぴったり並ぶと取り違えることがある。急に横へ走ると見失う。`docker logs ritsu-camera` に `follow x=… d=…`（追っている位置）、`docker logs ritsu-base` に `フォロー: FORWARD / LEFT / …` が出る

**頼むと少し動く**: 声やチャットで「ちょっと後ろに下がって」「前に来て」「左向いて」「右向いて」と頼むと、LLM を使わずすぐ返事をして、前後は 15cm・左右は 30度だけゆっくり動く（`/ritsu/move`、`MOVE_DIST` / `MOVE_TURN_DEG`）。
- 左右は律から見た向き（「左向いて」で律の左へ回る）。「前」はカメラの向き（話している人の方）
- 動いた量はエンコーダーで測って止め、測れなくても時間で止まる。目の前の人が 60cm より近いときは前に出ない。後ろは見えないので、下がるときは周りに気を付ける
- 20文字までの短い頼み方だけ（長い文や「左向いてる?」のような質問は普通の会話として答える）
- 「前進して」「進んで」「後退して」「バックして」も同じ。「止まって」「停止して」「ストップ」（「りっちゃん、止まって」のように前に呼びかけが付いてもよい）は、律が返事を考えている途中でも順番待ちを飛ばして、少し動く・人の方を向く・おさんぽをすぐやめる
- `/remote` の「動かす」の一番上の赤い **停止** ボタンは、律を通さずに台車へ直接止める指示を送る（声より速い）
- **決まった言い方でなくても**（「もうちょい前」「少し離れてくれる」「こっちおいで」「左側見て」など）、動きの手がかりがあって頼む言い方で終わる 30文字までの言葉は、LLM に7択（前・後ろ・左・右・こっち・止まる・関係ない）で1語だけ答えさせて聞き分ける（4-link-robot の Jev と同じく答えを選択肢に縛るので約0.3〜0.7秒。2.5秒で答えが無ければ普通の会話）。手や首の動き（「右手を上げて」）や「後ろ向いて」は聞き分けにかけない。gemma3:4b で31通りの言い方を試して全部正しかった

- 環境変数: `TURN_ENABLE`（人の方を向くか、既定 1）・`TURN_MAX`・`TURN_SIGN`、`WHEEL_DIAMETER`（車輪の直径、既定 0.08m）、`WHEEL_LX` / `WHEEL_LY`（車体の中心から前後の軸・左右の車輪まで、既定 0.10m / 0.12m）。実測して `.env` に書くと `/odom` が正確になる。`MAX_LINEAR` / `MAX_ANGULAR`（速さの上限、既定 0.3m/s / 1.2rad/s）
- arduino-router のソケットは `/var/run/arduino-router.sock` を想定（違うときは compose の `volumes` と `ROUTER_SOCK` を直す）

## 8. UNO Q 2台（深度カメラを別の UNO Q で）

深度カメラの処理（`perception`）だけを2台目の UNO Q で動かし、1台目は画面と台車に使います。2台は有線LANで直接つなぎ、ROS 2 はその有線だけを通します（Wi-Fi は git pull・SSH・LLM 用）。

```
UNO Q #1 (192.168.3.80 / 有線 10.10.0.1)        UNO Q #2 (192.168.3.81 / 有線 10.10.0.2)
  renderer・rosbridge・memory・base・lidar ◀─ 有線LAN（ROS 2）─▶ perception ─USB─ Gemini 335
  画面・台車(STM32)・RPLIDAR C1                                            
```

| | `.env` の `COMPOSE_PROFILES` | `.env` の `RITSU_LINK_IPS` |
|---|---|---|
| 1台で全部（今まで） | `main,camera` | 空 |
| #1 画面と台車 | `main` | `10.10.0.1,10.10.0.2` |
| #2 深度カメラ | `camera` | `10.10.0.1,10.10.0.2` |

`RITSU_LINK_IPS` があると、ROS 2（Fast DDS）は同じ機械の中（共有メモリ・127.0.0.1）と、そのIPのインターフェースだけで通信し、相手を直接たずねます（`ros/ritsu_entry.sh`）。この機械に無いIPは無視されるので、2台とも同じ値を書きます。有線が抜けても、同じ機械の中のノードどうしはつながったままです。

1. **有線LANに固定IPを付ける**（両方の UNO Q で。`ipv4.never-default yes` で、インターネットは今までどおり Wi-Fi を通る）
   ```bash
   nmcli device                      # 有線の名前を確かめる（eth0 / end0 / USB-LAN なら enx… など）
   sudo nmcli con add type ethernet ifname <有線の名前> con-name ritsu-link \
     ipv4.method manual ipv4.addresses 10.10.0.1/24 ipv4.never-default yes ipv6.method disabled   # #2 は 10.10.0.2/24
   sudo nmcli con up ritsu-link
   ping -c 3 10.10.0.2               # #1 から（#2 からは 10.10.0.1）
   ```
2. **#2 に配置する**（Docker が入っているか `docker compose version` で確かめる）
   ```bash
   ssh-keygen -t ed25519 -f ~/.ssh/id_ed25519 -N ""   # 出た公開鍵を GitHub のリポジトリの Deploy keys に追加（読み取り専用。#1 とは別の鍵）
   mkdir -p ~/ritu && cd ~/ritu && git clone git@github.com:yuichiro-ota/ai-arduino-uno-q.git
   cd ai-arduino-uno-q
   cp .env.example .env && chmod 600 .env   # COMPOSE_PROFILES=camera と RITSU_LINK_IPS=10.10.0.1,10.10.0.2 にする（LiteLLM の行は使わない）
   ```
   登録したマスターの顔の数値を #1 から持ってくる（#1 で）: `scp -r ~/ritu/ai-arduino-uno-q/data/faces arduino@192.168.3.81:~/ritu/ai-arduino-uno-q/data/`
3. **深度カメラを #2 につなぎかえて起動する**（#2 で）
   ```bash
   docker compose up -d --build
   docker logs -f ritsu-camera                 # 5秒ごとに検出状況が出る
   ```
4. **#1 を切り替える**（#1 で。`.env` に `COMPOSE_PROFILES=main` と `RITSU_LINK_IPS=10.10.0.1,10.10.0.2` を足す）
   ```bash
   cd ~/ritu/ai-arduino-uno-q && git pull
   docker rm -f ritsu-camera                   # #1 で動いていたカメラのコンテナを止める
   docker compose up -d --build --force-recreate
   ```
5. **確かめる**（#1 で）
   ```bash
   docker exec -it ritsu-base /app/ritsu_entry.sh ros2 topic hz /ritsu/obstacle   # #2 のカメラの知らせが届いている（数回/秒）
   ```
   画面右上の **CAMERA** ランプが緑になり、`/remote` の「動かす」に障害物の距離が出れば、つながっています。ROS 2 が Wi-Fi を通っていないことは、#2 で `ip -s link show <Wi-Fi の名前>` の TX bytes が、カメラが動いている間もほとんど増えないことで確かめられます。

- 1台に戻すときは、#1 の `.env` を `COMPOSE_PROFILES=main,camera`・`RITSU_LINK_IPS=`（空）にして、カメラを #1 につなぎ、`docker compose up -d --force-recreate`。
- `DEBUG_SNAPSHOT=1` の確認用画像は #2 の `renderer/debug/camera.jpg` に出ます（#1 の `:8080/debug/` には出ない）。見るときは #2 から `scp` で持ってくる。
- 2台の時計は合っていなくてよい（ノードは届いた時刻で判断していて、相手の時刻と比べない）。
- #2 は人検出だけなので、CPU に余裕があれば `PERCEPTION_FPS`（既定 8）を上げられます。`docker stats ritsu-camera` で CPU を見ながら決める。

## 9. LiDAR（Slamtec RPLIDAR C1）

`lidar` サービス（`ros/ritsu_lidar.launch.py`）が、LiDAR の360度の距離を `/scan`（`sensor_msgs/LaserScan`、約10回/秒）に出し、台車の中心から見た LiDAR の位置を TF（`base_link → laser`）に出します。ドライバーは Slamtec 公式の `sllidar_ros2`（apt の `rplidar_ros` 2.1.0 には C1 の設定が無いため、`ros/Dockerfile` で版を固定してビルド）。main の組なので、画面と台車の UNO Q（#1）で動きます。

```bash
lsusb | grep CP210                       # 10c4:ea60 Silicon Labs CP210x が出れば認識している
ls -l /dev/serial/by-id/                 # LiDAR のポート
docker compose up -d --build
docker logs -f ritsu-lidar               # SLLidar health status : OK が出れば動いている
docker exec -it ritsu-lidar /app/ritsu_entry.sh ros2 topic hz /scan
```

- 環境変数: `LIDAR_PORT`（既定 `/dev/ttyUSB0`。`/dev/serial/by-id/usb-Silicon_Labs_…` を書くと挿す口や順番が変わっても同じ）、`LIDAR_INVERTED`（逆さに付けたら `true`）、`LIDAR_X` / `LIDAR_Y` / `LIDAR_Z`（台車の中心から LiDAR まで [m]、前・左・上）、`LIDAR_YAW_DEG`（LiDAR の0度が台車の前から左回りに何度ずれているか）
- 抜けたり、つながらなかったりしても、ドライバーは3秒おきにやり直す（コンテナは止まらない）。
- **LiDAR の安全装置**（台車のノード）: `/scan` を台車の向きに直し、台車の端から前・後ろ・左・右の通り道（台車の幅・長さの帯）の中のいちばん近い物までの「すき間」を出す。**物がある向きへ動くときだけ**、すき間が `LIDAR_SLOW_*` より近いと遅くし、`LIDAR_STOP_*` で止める（既定は前・後ろ 0.25m で遅く 0.10m で止める、横 0.20m / 0.08m）。回るのと、反対の向きへ動くのは止めない。狭い部屋でも止まりすぎないよう、すき間は台車の中心ではなく端から測る（`ROBOT_LENGTH`=0.28・`ROBOT_WIDTH`=0.38 [m]）。`/remote` の「動かす」に「LiDAR すき間[m] 前 後 左 右」が出る。`LIDAR_GUARD=0` で表示だけにできる
- LiDAR は床から約 0.6m の面しか見えない。前の低い物は今までどおりカメラ（正面 0.4m で前進を止める）が受け持つ。後ろと横の低い物（床のコード・低い箱など）はどちらにも見えない
- `LIDAR_X` / `LIDAR_Y` / `LIDAR_YAW_DEG` は台車のノードも使う（`.env` に書けば両方に入る）。C1 は矢印（正面）の側が `/scan` の 180度なので、矢印を台車の前に向けたら `LIDAR_YAW_DEG=180`
- USB の差し込みが甘いと `lsusb` にも `dmesg` にも何も出ない。挿したときに `dmesg` に `cp210x converter now attached to ttyUSB0` が出るかで確かめる。

## デバッグ

ブラウザのコンソールから次のように操作できます。

```js
RITSU.play('wave')          // モーション再生
RITSU.list()                // モーション一覧
RITSU.brain.chat('こんにちは') // 会話テスト
RITSU.ctx.describe()        // LLM に渡している「今の状況」
RITSU.person(1.2)           // カメラ無しで人が来たことにする(距離[m])。8秒呼ばないと帰った扱い
RITSU.look(true)            // 目が合ったことにする
RITSU.hand(0.3, 0.4)        // 画面のすぐ前に手が来たことにする(x/z, y/z。0.3秒以上続けて呼ぶ)
RITSU.master(true)          // 目の前の人をマスターということにする
RITSU.enroll()              // マスターの顔を登録する(RITSU.enroll('clear') で消す)
RITSU.memory()              // 覚えていることと反応の結果
RITSU.act('glassTouchR')    // モーションをカメラワーク付きで再生
```
