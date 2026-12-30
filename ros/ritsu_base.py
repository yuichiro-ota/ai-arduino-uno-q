#!/usr/bin/env python3
"""
ritsu_base.py — 律の台車(メカナム4輪)の ROS 2 ノード

/cmd_vel(進む・横に動く・回る速さ)を4輪の速さに直し、UNO Q の STM32 で動くスケッチ(arduino/ritsu-base)へ
arduino-router(Linux 側の Bridge の仲立ち)経由で送る。エンコーダーの数から、どれだけ動いたかを /odom に出す。

購読トピック:
  /cmd_vel          geometry_msgs/Twist  linear.x 前[m/s] / linear.y 左[m/s] / angular.z 左回り[rad/s]
                    CMD_TIMEOUT_SEC 来なければ止まる。速さは MAX_LINEAR / MAX_ANGULAR まで
  /ritsu/base_test  std_msgs/String  JSON {"wheel":0-3, "pwm":-255〜255, "sec":1}
                    1輪だけ PWM を直接出す(配線と向きの確かめ用。0=左前 1=右前 2=左後 3=右後)
  /ritsu/turn       std_msgs/String  JSON {"reason":"greet", "sec":8, "search":false}  人の方を向いてと頼む(画面の律が反応するときに送る)
                    search=true(「こっち向いて」と頼まれた): 顔が見えていなければ最後に見た側へ回って探し(SEARCH_MAX_DEG まで)、
                    ずれが小さくても正面まで向く
                    /ritsu/person の顔の左右のずれを見ながらその場で回り、正面(TURN_DONE_DEG 以内)で止まる。
                    ずれが TURN_START_DEG 以内なら回らない(目線だけで足りる)。顔を見失う・sec 秒たつ・
                    /cmd_vel(手の操作)が来たらやめる
  /ritsu/turn_enable  std_msgs/Bool  人の方を向くか(/remote の切り替え)
  /ritsu/move       std_msgs/String  JSON {"action":"back"|"forward"|"left"|"right"|"stop"}  少しだけ動く(「後ろに下がって」など)。
                    stop は少し動く・人の方を向くのをすぐやめる
                    前後は MOVE_DIST [m]、左右は MOVE_TURN_DEG 度(左右は律から見た向き)。エンコーダーで測った量で止め、
                    時間でも打ち切る。/cmd_vel(手の操作)が来たらやめる
  /ritsu/person     geometry_msgs/PointStamped  顔の位置(光学座標系 x:右 z:前)
  /ritsu/walk       std_msgs/String  JSON {"on":true, "sec":60}  おさんぽモード: ゆっくり前に進み、正面 WALK_CLEAR 以内に物が
                    見えたらその場で空いている方へ回って、空いたらまた進む(後ろは見えないので下がらない)。
                    どちらへ行くかは LLM に選ばせる(Jev と同じく選択肢の1語に縛る): 正面が塞がったら LEFT / RIGHT、
                    広い所では WALK_LLM_EVERY 秒ごとに FORWARD / LEFT / RIGHT / PERSON(見えている人の方へ)。
                    選択肢は空いている向きだけにするので、前に出る判断は LLM に任せない。WALK_LLM_TIMEOUT 秒で答えが
                    無い・LLM が使えないときは決まりごと(walk_decide)で決める
                    sec 秒・「止まって」(/ritsu/move stop)・/cmd_vel(手の操作)・カメラの知らせが CAMERA_LOST_SEC 途切れたらやめる
                    (少しの途切れでは止まって待つ)
  /ritsu/follow     std_msgs/String  JSON {"on":true, "sec":300}  フォローモード: カメラのノードが追う人(/ritsu/follow_target)の方を
                    向きながら、FOLLOW_DIST 離れてついていく(近ければ止まる。後ろは見えないので下がらない)。
                    人との間に障害物があれば、Jev と同じ形の判断(follow_decide)で空いている側へ横に動いてよけ、両側とも
                    塞がっていれば待つ。待つのが続いたら、待つ(WAIT)・声をかける(CALL)・やめる(GIVEUP)を LLM に選ばせる
                    (FOLLOW_BLOCK_EVERY 秒ごと)。見失ったら、その場で待つ(WAIT)か、左右どちらへ回って探すか(LEFT / RIGHT)を
                    LLM に選ばせ(最後に見えた向き・見失う前の動きを渡す)、FOLLOW_LOST_SEC 見つからなければやめる。
                    LLM が遅い・使えないときは決まりごと(1回だけ声をかけて待つ / 最後に見えた側・動いていた側を探す)
                    sec 秒・「止まって」・/cmd_vel(手の操作)・おさんぽを始める・カメラの知らせが途切れたらやめる
  /ritsu/follow_target  std_msgs/String  JSON {"x","d","face","lost","obstacle"} ついていく人の位置(カメラのノードが出す)
  /ritsu/obstacle   std_msgs/String  JSON {"front","left","right"} 前方の障害物までの距離 [m](カメラのノードが出す)
                    front が OBSTACLE_STOP より近い間は、前に進む指令だけ止める(回る・下がるはできる。十字ボタンも同じ)
  /scan             sensor_msgs/LaserScan  LiDAR (RPLIDAR C1。lidar のノードが出す)。台車の端から前・後ろ・左・右の
                    通り道(台車の幅・長さの帯)の中のいちばん近い物までの「すき間」を出し、物がある向きへ動く分だけ
                    LIDAR_SLOW_* から遅くして LIDAR_STOP_* で止める(回るのと、反対の向きへ動くのは止めない)。
                    LiDAR は床から約0.6mの面しか見えないので、前の低い物は今までどおりカメラが受け持つ。
                    知らせが LIDAR_STALE_SEC より古ければ使わない(カメラだけで今までどおり動く)
発行トピック:
  /odom             nav_msgs/Odometry  frame odom / child base_link
  /ritsu/base_status  std_msgs/String  JSON {"ok":bool, "error":"...", "fault":[...], "enc_b":[...], "speed":[4輪 m/s], "cmd":[vx,vy,wz],
                                                "turn":"向いている理由" or null, "turn_enable":bool, "move":"動いている向き" or null,
                                                "obstacle":{"front","left","right"} or null, "blocked":bool,
                                                "lidar":{"front","back","left","right"} 台車の端からのすき間 [m] or null,
                                                "lidar_limit":["front"|"back"|"left"|"right", ...] LiDAR で遅くしている・止めている向き,
                                                "walk":"forward"|"left"|"right"|"person"|"think" or null(おさんぽ中の動き。
                                                think は正面が塞がって次の向きを LLM に聞いている),
                                                "follow":"find"|"forward"|"near"|"turn"|"left"|"right"|"wait"|"lost"|"search" or null,
                                                "follow_dist": ついていく人までの距離 [m] or null}
  /ritsu/base_event   std_msgs/String  JSON {"type":"blocked","by":"move"|"manual"|"walk","dist":0.32,"free":"left"|"right"|null}
                      前に進もうとして障害物で止めたとき(画面の律が知らせる)。free は空いている側(両方なら広い方)
                      JSON {"type":"walk","state":"start"|"stop","why":"time"|"stop"|"manual"|"camera"|"off"} おさんぽの始まり・終わり
                      JSON {"type":"follow","state":"start"|"stop","why":"time"|"stop"|"manual"|"camera"|"off"|"walk"|"nobody"|"lost"|"blocked"}
                      フォローの始まり・終わり(nobody: ついていく人が見つからない / lost: 見失った / blocked: 塞がって待つのをやめた)
                      by が "follow" の blocked は、フォロー中に人との間が両側とも塞がって待っていて、声をかける(CALL)と決めたとき
発行(ほかに): /ritsu/follow {"on":false}  フォローをやめたとき(カメラのノードも追うのをやめる)
                    enc_b は向きを B相で読めている車輪(最初に少し回すと決まる)

環境変数:
  ROUTER_SOCK     arduino-router のソケット (default /var/run/arduino-router.sock)
  WHEEL_DIAMETER  車輪の直径 [m] (default 0.08)
  WHEEL_LX        車体の中心から前輪・後輪の軸までの距離 [m] (default 0.10)
  WHEEL_LY        車体の中心から左右の車輪までの距離 [m] (default 0.12)
  WHEEL_INVERT    向きが逆の車輪を 1 に。左前,右前,左後,右後 (default 1,0,1,0: 律の台車の配線で前へ進む向き)
  PULSES_PER_REV  車輪1回転のパルス数 (default 440 = 11ライン × 減速1:40、A相の立ち上がり)
  MAX_LINEAR      [m/s] (default 0.3)   MAX_ANGULAR [rad/s] (default 1.2)
  TURN_ENABLE     人の方を向くか(起動時。/remote で切り替えられる) (default 1)
  TURN_MAX        向くときの回る速さの上限 [rad/s] (default 0.4 ≒ 1秒に23度)
  TURN_SIGN       向く向きが逆(人から離れるように回る)なら -1 (default 1)
  MOVE_DIST       「前に来て」「後ろに下がって」で動く距離 [m] (default 0.15)
  MOVE_TURN_DEG   「左向いて」「右向いて」で回る角度 [度] (default 30)
  OBSTACLE_STOP   正面の障害物がこれより近いと前に進まない [m] (default 0.4)
  WALK_SPEED      おさんぽで前に進む速さ [m/s] (default 0.08)
  WALK_CLEAR      おさんぽで、正面の物がこれより近くなったら向きを変える [m] (default 0.7)
  WALK_LLM        おさんぽの行き先を LLM に選ばせるか (default 1。0 なら決まりごとだけ)
  WALK_LLM_URL    LLM の問い合わせ先 (default http://127.0.0.1:8080/llm/v1/chat/completions。nginx が API キーを付ける)
  WALK_LLM_MODEL  LiteLLM の model_name (default chat。フォローも同じモデル)
  WALK_LLM_EVERY  広い所で行き先を選び直す間隔 [秒] (default 8)
  FOLLOW_DIST     フォローで人との間をこれだけあける [m] (default 0.7)
  FOLLOW_SPEED    フォローで前に進む速さの上限 [m/s] (default 0.15)
  FOLLOW_LLM      フォローで塞がった・見失ったときにどうするかを LLM に選ばせるか (default 1。0 なら決まりごとだけ)
"""
import json
import math
import os
import socket
import threading
import time
import urllib.request

import msgpack
import rclpy
from geometry_msgs.msg import PointStamped, Twist
from nav_msgs.msg import Odometry
from rclpy.qos import qos_profile_sensor_data
from sensor_msgs.msg import LaserScan
from std_msgs.msg import Bool, String

ROUTER_SOCK = os.environ.get("ROUTER_SOCK", "/var/run/arduino-router.sock")
WHEEL_R = float(os.environ.get("WHEEL_DIAMETER", "0.08")) / 2
LXY = float(os.environ.get("WHEEL_LX", "0.10")) + float(os.environ.get("WHEEL_LY", "0.12"))
INVERT = [-1 if s.strip() == "1" else 1 for s in os.environ.get("WHEEL_INVERT", "1,0,1,0").split(",")][:4]
PPR = float(os.environ.get("PULSES_PER_REV", "440"))
MAX_LINEAR = float(os.environ.get("MAX_LINEAR", "0.3"))
MAX_ANGULAR = float(os.environ.get("MAX_ANGULAR", "1.2"))
TURN_ENABLE = os.environ.get("TURN_ENABLE", "1") != "0"
TURN_MAX = float(os.environ.get("TURN_MAX", "0.4"))
TURN_SIGN = -1.0 if os.environ.get("TURN_SIGN", "1").strip() == "-1" else 1.0
TURN_MIN = 0.2                       # [rad/s] これより遅いと動き出さない
TURN_GAIN = 1.2                      # ずれ [rad] に掛けて回る速さにする(ずれが小さいほどゆっくり)
TURN_START_DEG = 10                  # 頼まれたとき、ずれがこれ以内なら回らない
TURN_DONE_DEG = 5                    # これ以内に入ったら止まる
TURN_LOST_SEC = 1.0                  # 顔をこれだけ見失ったらやめる
TURN_SEC_MAX = 15
SEARCH_MAX_DEG = 150                 # 「こっち向いて」で顔を探して回る角度の上限
SEARCH_SPEED = 0.35                  # [rad/s] 探すときの回る速さ
MOVE_DIST = float(os.environ.get("MOVE_DIST", "0.15"))
MOVE_TURN_DEG = float(os.environ.get("MOVE_TURN_DEG", "30"))
MOVE_SPEED = 0.1                     # [m/s] 前後に動く速さ
MOVE_TURN_SPEED = 0.5                # [rad/s] 左右を向く速さ
OBSTACLE_STOP = float(os.environ.get("OBSTACLE_STOP", "0.4"))
OBSTACLE_STALE_SEC = 1.0             # これより古い障害物の知らせは使わない(カメラが止まっている)
CAMERA_LOST_SEC = 5.0                # おさんぽ・フォローは、知らせがこれだけ続けて途切れたらやめる(それまでは止まって待つ。
                                     # UNO Q が忙しいとカメラのノードが一瞬遅れるので、少しの途切れではやめない)
OBSTACLE_FREE = 0.8                  # [m] 左右の物がこれより遠ければ「空いている」
# LiDAR の安全装置。すき間は台車の端から物まで [m]。狭い部屋でも止まりすぎないよう、近づくほど遅くして、ごく近くで止める
ROBOT_LENGTH = float(os.environ.get("ROBOT_LENGTH", "0.28"))     # [m] 台車の前後の長さ(中心から前後 ±0.14)
ROBOT_WIDTH = float(os.environ.get("ROBOT_WIDTH", "0.38"))       # [m] 台車の左右の幅(中心から左右 ±0.19)
LIDAR_X = float(os.environ.get("LIDAR_X", "0"))                  # [m] 台車の中心から LiDAR まで(前)
LIDAR_Y = float(os.environ.get("LIDAR_Y", "0"))                  # [m] 同(左)
LIDAR_YAW = math.radians(float(os.environ.get("LIDAR_YAW_DEG", "0")))   # LiDAR の 0度が台車の前から左回りに何度か
LIDAR_GUARD = os.environ.get("LIDAR_GUARD", "1") != "0"          # 0 なら LiDAR では遅くも止めもしない(すき間の表示だけ)
LIDAR_STOP_FRONT = float(os.environ.get("LIDAR_STOP_FRONT", "0.10"))
LIDAR_SLOW_FRONT = float(os.environ.get("LIDAR_SLOW_FRONT", "0.25"))
LIDAR_STOP_BACK = float(os.environ.get("LIDAR_STOP_BACK", "0.10"))
LIDAR_SLOW_BACK = float(os.environ.get("LIDAR_SLOW_BACK", "0.25"))
LIDAR_STOP_SIDE = float(os.environ.get("LIDAR_STOP_SIDE", "0.08"))
LIDAR_SLOW_SIDE = float(os.environ.get("LIDAR_SLOW_SIDE", "0.20"))
LIDAR_LANE_MARGIN = 0.03             # [m] 通り道の帯を台車の幅・長さよりこれだけ広く見る
LIDAR_STALE_SEC = 0.5                # これより古い /scan は使わない(10回/秒なので5回分)
SIDE_JA = {"front": "前", "back": "後ろ", "left": "左", "right": "右"}
WALK_SPEED = float(os.environ.get("WALK_SPEED", "0.08"))
WALK_CLEAR = float(os.environ.get("WALK_CLEAR", "0.7"))
WALK_TURN_SPEED = 0.5                # [rad/s] おさんぽで向きを変える速さ
WALK_TURN_MAX_DEG = 200              # 回ってもこれだけで正面が空かなければやめる(囲まれている)
WALK_SEC_MAX = 600
WALK_LLM = os.environ.get("WALK_LLM", "1") != "0"
WALK_LLM_URL = os.environ.get("WALK_LLM_URL", "http://127.0.0.1:8080/llm/v1/chat/completions")
WALK_LLM_MODEL = os.environ.get("WALK_LLM_MODEL", "chat")
WALK_LLM_EVERY = float(os.environ.get("WALK_LLM_EVERY", "8"))
WALK_LLM_FIRST = 2.0                 # [秒] 始めてからこれだけで最初の行き先を選ぶ
WALK_LLM_TIMEOUT = 2.0               # [秒] LLM がこれより遅ければ決まりごと(walk_decide)で決める
WALK_LLM_REST_SEC = 60               # LLM につながらなかったら、この秒数は決まりごとだけで歩く
WALK_VEER_DEG = 40                   # 広い所で LEFT / RIGHT を選んだら、この角度だけ向きを変えてまた進む
WALK_PERSON_SEC = 1.5                # これより前に見えた顔は「人が見えている」に入れない
WALK_PERSON_MIN_DEG = 10             # 人がほぼ正面なら PERSON は選択肢に入れない(FORWARD と同じ)
WALK_PROMPT = """台車に乗ったロボット「律」が部屋の中をお散歩している。今の様子から、次の動きを選択肢から1つだけ選んで答える。
FORWARD = このまま前へ進む / LEFT = 左へ向きを変える / RIGHT = 右へ向きを変える / PERSON = 見えている人の方へ向きを変えて進む
選び方:
- 広く空いている方へ行く。物が近い方は選ばない。
- 同じ向きばかり選ばず、まだ向いていない方も見に行く(「スタートから見た今の向き」と「最近選んだ動き」を参考にする)。
- 人が見えていたら、ときどき近づいてみる。
- 選択肢に無いものは答えない。"""
FOLLOW_DIST = float(os.environ.get("FOLLOW_DIST", "0.7"))
FOLLOW_SPEED = float(os.environ.get("FOLLOW_SPEED", "0.15"))
FOLLOW_GAIN = 0.5                    # 人までの距離の余り [m] に掛けて前に進む速さにする
FOLLOW_TURN_MAX = 0.45               # [rad/s] 人の方を向く速さの上限
FOLLOW_TURN_DEG = 12                 # 人の向きのずれがこれ以内なら回らない(追う位置は少し揺れるので、細かく回り続けないように)
FOLLOW_TURN_NEAR_DEG = 20            # 人のすぐ近くで待っているときは、これ以内なら回らない(近いと少し動いただけで角度が大きい)
FOLLOW_TURN_SLOW_DEG = 40            # ずれがこれ以上なら進まずに向くだけ(大きく横に動いた人を正面に戻してから進む)
FOLLOW_CLEAR = 0.6                   # [m] 人との間の正面の物がこれより近ければよける
FOLLOW_STRAFE = 0.08                 # [m/s] よけるときに横に動く速さ(メカナムなので向きを変えずに横へ)
FOLLOW_FREE = 0.5                    # [m] よけるとき、横の物がこれより遠ければ「空いている」(横に少しずれるだけなので、
                                     # おさんぽの OBSTACLE_FREE より小さく。狭い部屋でもよけられるように)
FOLLOW_STALE_SEC = 1.0               # これより古い人の位置は使わない
FOLLOW_FIND_SEC = 5.0                # 始めてからこれだけ人が決まらなければやめる
FOLLOW_LOST_SEC = 4.0                # 見失ってこれだけ見つからなければやめる
FOLLOW_SEC_MAX = 600
FOLLOW_LLM = os.environ.get("FOLLOW_LLM", "1") != "0"
FOLLOW_BLOCK_ASK_SEC = 1.0           # 人との間が塞がって待つのがこれだけ続いたら、どうするか決める(一瞬の WAIT では聞かない)
FOLLOW_BLOCK_EVERY = 6.0             # [秒] 待ち続けている間、これごとに決め直す
FOLLOW_CALL_GAP = 15.0               # [秒] 声をかけてからこれだけは、もう一度声をかける(CALL)を選択肢に出さない
FOLLOW_GIVEUP_SEC = 20.0             # [秒] これだけ待ったら、やめる(GIVEUP)も選択肢に出す
FOLLOW_LOST_ASK_SEC = 1.0            # 見失ってこれだけたったら、どう探すか決める
FOLLOW_SEARCH_DEG = 90               # 見失った人を探して回る角度の上限
FOLLOW_LOST_SIDE_DEG = 20            # 決まりごと: 最後に見えた向きがこれより横なら、そちらへ回って探す
FOLLOW_MOVE_DEG = 12                 # 見失う前に人がこれより横へ動いていたら「動いていた」とする
FOLLOW_TRACK_SEC = 2.0               # 人の動きを見る長さ
FOLLOW_BLOCK_PROMPT = """台車に乗ったロボット「律」がマスターについていっている。律とマスターの間に物があり、左右も塞がっていて進めない。
次にどうするかを選択肢から1つだけ選んで答える。
WAIT = その場で待つ(マスターが動けば、また追える) / CALL = マスターに「前がふさがっていて、ついていけません」と声をかける /
GIVEUP = ついていくのをやめる
選び方:
- まだ声をかけていなくて、マスターが近づいてきていなければ CALL。
- マスターが近づいてきている・声をかけたばかりなら WAIT。
- 長く待っても何も変わらないときだけ GIVEUP。
- 選択肢に無いものは答えない。"""
FOLLOW_LOST_PROMPT = """台車に乗ったロボット「律」がマスターについていっていたが、見失った。どう探すかを選択肢から1つだけ選んで答える。
律のカメラが見えるのは、正面から左右に45度くらいまで。
WAIT = その場で待つ / LEFT = その場で左へ回って探す / RIGHT = その場で右へ回って探す
選び方:
- 見える範囲の端の近くで消えた・横へ動いていたなら、その向きへ回る。
- 正面の近くで消えて、横へ動いていなかったなら、物の陰に隠れただけかもしれないので WAIT。
- 選択肢に無いものは答えない。"""
MOVE_ACTIONS = {"forward": (MOVE_SPEED, 0.0), "back": (-MOVE_SPEED, 0.0),
                "left": (0.0, MOVE_TURN_SPEED), "right": (0.0, -MOVE_TURN_SPEED)}
RATE_HZ = 20
CMD_TIMEOUT_SEC = 0.5
STATUS_EVERY = 10                    # base_status は RATE_HZ の何回に1回
WHEELS = ("左前", "右前", "左後", "右後")
M_PER_PULSE = 2 * math.pi * WHEEL_R / PPR


class Router:
    """arduino-router へ MessagePack-RPC で呼び出す(STM32 が Bridge.provide した名前を呼べる)"""

    def __init__(self, path):
        self.path = path
        self.sock = None
        self.msgid = 0
        self.unpacker = msgpack.Unpacker(raw=False)

    def close(self):
        if self.sock:
            self.sock.close()
        self.sock = None

    def call(self, method, params, timeout=0.3):
        if not self.sock:
            self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            self.sock.settimeout(timeout)
            self.sock.connect(self.path)
            self.unpacker = msgpack.Unpacker(raw=False)
        self.msgid = (self.msgid + 1) & 0x7FFFFFFF
        self.sock.sendall(msgpack.packb([0, self.msgid, method, params]))
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            for msg in self.unpacker:
                if isinstance(msg, list) and len(msg) == 4 and msg[0] == 1 and msg[1] == self.msgid:
                    if msg[2]:
                        raise RuntimeError(str(msg[2]))
                    return msg[3]
            data = self.sock.recv(4096)
            if not data:
                raise ConnectionError("router closed")
            self.unpacker.feed(data)
        raise TimeoutError(f"{method}: 返事がない")


def clamp(v, lim):
    return max(-lim, min(lim, v))


def main():
    rclpy.init()
    node = rclpy.create_node("ritsu_base")
    odom_pub = node.create_publisher(Odometry, "/odom", 10)
    status_pub = node.create_publisher(String, "/ritsu/base_status", 10)
    event_pub = node.create_publisher(String, "/ritsu/base_event", 10)
    follow_pub = node.create_publisher(String, "/ritsu/follow", 10)
    router = Router(ROUTER_SOCK)
    st = {"cmd": (0.0, 0.0, 0.0), "cmd_at": 0.0, "test": None, "last": None, "x": 0.0, "y": 0.0, "th": 0.0,
          "speed": [0.0] * 4, "fault": 0, "enc_b": 0, "ok": False, "error": "", "n": 0, "t": time.monotonic(),
          "person": None, "turn": None, "turn_enable": TURN_ENABLE, "move": None,
          "obstacle": None, "obstacle_at": 0.0, "blocked": False, "blocked_said": 0.0, "walk": None,
          "follow": None, "target": None, "llm_rest": 0.0,
          "lidar": None, "lidar_at": 0.0, "lidar_limit": [], "lidar_trig": None}

    def on_cmd(msg):
        st["cmd"] = (clamp(msg.linear.x, MAX_LINEAR), clamp(msg.linear.y, MAX_LINEAR), clamp(msg.angular.z, MAX_ANGULAR))
        st["cmd_at"] = time.monotonic()
        st["test"] = None
        st["turn"] = st["move"] = None   # 手の操作を優先する
        if st["walk"]:
            stop_walk("manual")
        if st["follow"]:
            stop_follow("manual")

    def on_person(msg):
        if msg.point.z > 0:
            st["person"] = (msg.point.x, msg.point.z, time.monotonic())

    def on_turn(msg):
        try:
            m = json.loads(msg.data)
            reason, sec = str(m.get("reason", ""))[:20], min(TURN_SEC_MAX, float(m.get("sec", 8)))
            search = bool(m.get("search", False))
        except (ValueError, TypeError, AttributeError):
            return
        p = st["person"]
        if not st["turn_enable"] or st["test"] or st["follow"] or time.monotonic() - st["cmd_at"] < 1.0:
            return                       # フォロー中はもう人の方を向いている
        seen = p and time.monotonic() - p[2] <= TURN_LOST_SEC
        if not seen and not search:
            return
        if seen and abs(math.degrees(math.atan2(p[0], p[1]))) <= (TURN_DONE_DEG if search else TURN_START_DEG):
            return                       # ほぼ正面: 目線だけで足りる
        # 見えていなければ、最後に顔を見た側へ探しに回る(一度も見ていなければ左回り)
        side = -1.0 if p and p[0] > 0 else 1.0
        st["turn"] = {"reason": reason, "until": time.monotonic() + sec, "search": search and not seen,
                      "side": side, "th": st["th"], "since": time.monotonic()}
        st["move"] = None
        where = f"{math.degrees(math.atan2(p[0], p[1])):+.0f}度" if seen else f"顔が見えないので{'右' if side < 0 else '左'}へ探す"
        node.get_logger().info(f"人の方を向く: {reason} ({where})")

    def on_move(msg):
        try:
            action = json.loads(msg.data)["action"]
        except (ValueError, TypeError, KeyError):
            return
        if action == "stop":
            st["move"] = st["turn"] = None
            if st["walk"]:
                stop_walk("stop")
            if st["follow"]:
                stop_follow("stop")
            node.get_logger().info("止まって と頼まれた")
            return
        if action not in MOVE_ACTIONS or st["test"] or time.monotonic() - st["cmd_at"] < 1.0:
            return
        vx, wz = MOVE_ACTIONS[action]
        sec = (MOVE_DIST / abs(vx) if vx else math.radians(MOVE_TURN_DEG) / abs(wz)) * 2 + 1   # 測れなくても止まる
        st["turn"] = None
        st["move"] = {"action": action, "vx": vx, "wz": wz, "x": st["x"], "y": st["y"], "th": st["th"],
                      "until": time.monotonic() + sec}
        node.get_logger().info(f"少し動く: {action}")

    def move_cmd():
        """少し動いている間の (vx, wz)。動き終わったら None"""
        m = st["move"]
        if not m:
            return None
        moved = math.hypot(st["x"] - m["x"], st["y"] - m["y"])
        turned = abs(math.degrees(st["th"] - m["th"]))
        done = moved >= MOVE_DIST if m["vx"] else turned >= MOVE_TURN_DEG
        if done or time.monotonic() > m["until"]:
            node.get_logger().info(f"動き終わった: {m['action']} ({moved:.2f}m {turned:.0f}度{'' if done else '・時間切れ'})")
            st["move"] = None
            return None
        return m["vx"], m["wz"]

    def on_obstacle(msg):
        try:
            o = json.loads(msg.data)
            st["obstacle"] = {k: (float(o[k]) if o.get(k) is not None else None) for k in ("front", "left", "right")}
            st["obstacle_at"] = time.monotonic()
        except (ValueError, TypeError, AttributeError, KeyError):
            pass

    def on_scan(msg):
        """LiDAR の点を台車の向き(x 前 / y 左)に直し、台車の端から前・後ろ・左・右の通り道の中のいちばん近い物までのすき間を出す"""
        n = len(msg.ranges)
        key = (n, msg.angle_min, msg.angle_increment)
        if st["lidar_trig"] is None or st["lidar_trig"][0] != key:   # 角度ごとの cos/sin は角度の並びが変わったときだけ計算する
            st["lidar_trig"] = (key, [(math.cos(msg.angle_min + i * msg.angle_increment + LIDAR_YAW),
                                       math.sin(msg.angle_min + i * msg.angle_increment + LIDAR_YAW)) for i in range(n)])
        trig = st["lidar_trig"][1]
        hl, hw, m = ROBOT_LENGTH / 2, ROBOT_WIDTH / 2, LIDAR_LANE_MARGIN
        gap = {"front": 9.0, "back": 9.0, "left": 9.0, "right": 9.0}
        lo, hi = max(msg.range_min, 0.02), msg.range_max
        for r, (c, sn) in zip(msg.ranges, trig):
            if not lo < r < hi:          # inf・nan・測れなかった点(0)は使わない
                continue
            x, y = LIDAR_X + r * c, LIDAR_Y + r * sn
            if abs(y) <= hw + m:
                if x > hl:
                    gap["front"] = min(gap["front"], x - hl)
                elif x < -hl:
                    gap["back"] = min(gap["back"], -x - hl)
            if abs(x) <= hl + m:
                if y > hw:
                    gap["left"] = min(gap["left"], y - hw)
                elif y < -hw:
                    gap["right"] = min(gap["right"], -y - hw)
        st["lidar"] = {k: (round(v, 3) if v < 9.0 else None) for k, v in gap.items()}
        st["lidar_at"] = time.monotonic()

    def lidar_now():
        g = st["lidar"]
        return g if g and time.monotonic() - st["lidar_at"] < LIDAR_STALE_SEC else None

    def guard_lidar(vx, vy, wz):
        """LiDAR で、物がある向きへ動く分だけ遅くする・止める(回るのと、反対の向きへ動くのはそのまま)"""
        g, limit = lidar_now(), []
        if g and LIDAR_GUARD:
            def scale(v, side, stop, slow):
                d = g[side]
                if d is None or d >= slow:
                    return v
                limit.append(side)
                return 0.0 if d <= stop else v * (d - stop) / (slow - stop)
            if vx > 0:
                vx = scale(vx, "front", LIDAR_STOP_FRONT, LIDAR_SLOW_FRONT)
            elif vx < 0:
                vx = scale(vx, "back", LIDAR_STOP_BACK, LIDAR_SLOW_BACK)
            if vy > 0:
                vy = scale(vy, "left", LIDAR_STOP_SIDE, LIDAR_SLOW_SIDE)
            elif vy < 0:
                vy = scale(vy, "right", LIDAR_STOP_SIDE, LIDAR_SLOW_SIDE)
        if limit != st["lidar_limit"] and limit:
            node.get_logger().info("LiDAR: " + "・".join(f"{SIDE_JA[k]} すき間 {g[k]:.2f}m" for k in limit)
                                   + " → " + ("止める" if (vx, vy) == (0.0, 0.0) else "遅くする"))
        st["lidar_limit"] = limit
        return vx, vy, wz

    def free_side(o=None):
        """空いている側(4-link-robot の Jev の決め方と同じ: 空いている方、両方なら広い方)。どちらも塞がっていれば None"""
        o = o or st["obstacle"] or {}
        far = {k: (o.get(k) if o.get(k) is not None else 9.0) for k in ("left", "right")}
        open_ = [k for k, v in far.items() if v >= OBSTACLE_FREE]
        return max(open_, key=lambda k: far[k]) if open_ else None

    def guard_forward(vx, vy, wz, by):
        """正面に障害物があれば前に進む分を止める。止めたら知らせる"""
        o, now = st["obstacle"], time.monotonic()
        front = o["front"] if o and now - st["obstacle_at"] < OBSTACLE_STALE_SEC else None
        blocked = vx > 0 and front is not None and front < OBSTACLE_STOP
        if blocked and not st["blocked"] and now - st["blocked_said"] > 3.0:
            st["blocked_said"] = now
            free = free_side()
            event_pub.publish(String(data=json.dumps({"type": "blocked", "by": by, "dist": front, "free": free})))
            node.get_logger().info(f"前に障害物 {front:.2f}m: 進まない (空いている側: {free or 'なし'})")
        st["blocked"] = blocked
        return (0.0 if blocked else vx), vy, wz

    def camera_gone():
        """おさんぽ・フォローを続けられないほど、カメラの知らせが来ていない"""
        return time.monotonic() - st["obstacle_at"] > CAMERA_LOST_SEC

    def obstacle_now():
        o = st["obstacle"]
        return o if o and time.monotonic() - st["obstacle_at"] < OBSTACLE_STALE_SEC else None

    def event(obj):
        event_pub.publish(String(data=json.dumps(obj)))

    def on_walk(msg):
        try:
            m = json.loads(msg.data)
            on, sec = bool(m.get("on", True)), min(WALK_SEC_MAX, float(m.get("sec", 60)))
        except (ValueError, TypeError, AttributeError):
            return
        if not on:
            if st["walk"]:
                stop_walk("off")
            return
        if st["test"]:
            return
        if camera_gone():
            node.get_logger().warn("おさんぽ: カメラから障害物の知らせが無いので始めない")
            event({"type": "walk", "state": "stop", "why": "camera"})
            return
        if st["follow"]:
            stop_follow("walk")
        now = time.monotonic()
        st["walk"] = {"until": now + sec, "since": now, "phase": "forward", "dir": 1.0, "th": 0.0, "th0": st["th"],
                      "ask": None, "asked": now - WALK_LLM_EVERY + WALK_LLM_FIRST, "hist": [], "think": False}
        st["move"] = st["turn"] = None
        node.get_logger().info(f"おさんぽ: 始める({sec:.0f}秒)")
        event({"type": "walk", "state": "start"})

    def stop_walk(why):
        st["walk"] = None
        node.get_logger().info(f"おさんぽ: やめる({why})")
        event({"type": "walk", "state": "stop", "why": why})

    def walk_decide(o):
        """おさんぽの次の動きの決まりごと(4-link-robot の Jev と同じ形の判断。後ろは見えないので BACK は使わず、その場で回る)。
        LLM が遅い・使えないときに使う"""
        if o["front"] is None or o["front"] >= WALK_CLEAR:
            return "FORWARD"
        return "LEFT" if free_side() == "left" else "RIGHT" if free_side() == "right" else (
            "LEFT" if (o["left"] or 9.0) >= (o["right"] or 9.0) else "RIGHT")

    def person_seen():
        """おさんぽで使う人の位置 (右への角度 [rad], 距離 [m])。少し前から見えていなければ None"""
        p = st["person"]
        if not p or time.monotonic() - p[2] > WALK_PERSON_SEC:
            return None
        return math.atan2(p[0], p[1]), math.hypot(p[0], p[1])

    def walk_choices(o, blocked):
        """LLM に出す選択肢。空いている向きだけにする(正面が塞がっていれば FORWARD を出さない)"""
        far = {k: (o[k] if o[k] is not None else 9.0) for k in ("left", "right")}
        sides = [k.upper() for k in ("left", "right") if far[k] >= OBSTACLE_FREE]
        if blocked:
            return sides or ["LEFT", "RIGHT"]   # 両方塞がっていても、その場で回るだけなので両方出す
        p = person_seen()
        person = p and abs(math.degrees(p[0])) >= WALK_PERSON_MIN_DEG and p[1] > WALK_CLEAR + 0.3
        return ["FORWARD"] + sides + (["PERSON"] if person else [])

    def walk_situation(o, w, choices):
        """LLM に渡す今の様子"""
        def side(k, name):
            return f"{name}: {o[k]:.1f}m 先に物がある" if o[k] is not None else f"{name}: 物は見えない(空いている)"
        lines = [side("front", "前"), side("left", "左"), side("right", "右")]
        p = person_seen()
        if p:
            deg = math.degrees(p[0])
            where = "正面" if abs(deg) < WALK_PERSON_MIN_DEG else f"{'右' if deg > 0 else '左'}に{abs(deg):.0f}度"
            lines.append(f"人: {where}、{p[1]:.1f}m 先に見えている")
        else:
            lines.append("人: 見えていない")
        turned = (math.degrees(st["th"] - w["th0"]) + 180) % 360 - 180
        lines.append("スタートから見た今の向き: " +
                     ("ほぼ同じ" if abs(turned) < 20 else f"{'左' if turned > 0 else '右'}に{abs(turned):.0f}度"))
        lines.append(f"お散歩を始めてから: {time.monotonic() - w['since']:.0f}秒")
        lines.append("最近選んだ動き: " + (", ".join(w["hist"]) or "まだない"))
        lines.append("選択肢: " + " / ".join(choices))
        return "\n".join(lines)

    def llm_call(req, prompt, text):
        """別のスレッドで LLM に聞く(台車の制御を止めないように)。答えは req に入れる"""
        try:
            body = json.dumps({
                "model": WALK_LLM_MODEL, "temperature": req["temp"], "max_tokens": 12,
                "messages": [{"role": "system", "content": prompt}, {"role": "user", "content": text}],
                "response_format": {"type": "json_schema", "json_schema": {"name": "choice", "schema": {
                    "type": "object", "properties": {"action": {"type": "string", "enum": req["choices"]}},
                    "required": ["action"]}}},
            }, ensure_ascii=False).encode()
            r = urllib.request.Request(WALK_LLM_URL, data=body, headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(r, timeout=WALK_LLM_TIMEOUT + 1) as res:
                reply = json.loads(res.read())["choices"][0]["message"]["content"].upper()
            req["result"] = next((c for c in req["choices"] if c in reply), None)   # JSON でも1語でも拾う
            if not req["result"]:
                req["error"] = f"選択肢に無い答え: {reply[:40]}"
        except Exception as e:
            req["error"], req["down"] = str(e)[:120], True
        finally:
            req["sec"] = time.monotonic() - req["at"]
            req["done"] = True

    def llm_ask(use, kind, choices, prompt, situation, temp=0.7):
        """LLM に選択肢から1つ選ばせ始める。選ぶ余地が無い・LLM を使わない・休んでいるときは None(決まりごとで決める)。
        situation は今の様子の文章を作る関数(使うときだけ作る)"""
        if not use or len(choices) < 2 or time.monotonic() < st["llm_rest"]:
            return None
        req = {"kind": kind, "choices": choices, "at": time.monotonic(), "done": False, "result": None,
               "error": None, "down": False, "sec": 0.0, "temp": temp}
        threading.Thread(target=llm_call, args=(req, prompt, situation()), daemon=True).start()
        return req

    def llm_answer(req, fallback, who):
        """(答え, どう決めたか)。LLM がまだ考えている間は None。遅い・失敗したら fallback(決まりごと)"""
        if req is None:
            return fallback, "決まりごと"
        if req["done"] and req["result"]:
            return req["result"], f"LLM {req['sec']:.1f}秒"
        if req["done"]:
            if req["down"]:
                st["llm_rest"] = time.monotonic() + WALK_LLM_REST_SEC
                node.get_logger().warn(f"{who}: LLM が使えない({req['error']})。{WALK_LLM_REST_SEC}秒は決まりごとで動く")
            return fallback, f"決まりごと({req['error']})"
        if time.monotonic() - req["at"] > WALK_LLM_TIMEOUT:
            return fallback, "決まりごと(LLM が時間切れ)"
        return None

    def walk_ask(kind, o, w):
        """おさんぽの次の動きを LLM に聞き始める(None なら決まりごと)"""
        choices = walk_choices(o, kind == "blocked")
        return llm_ask(WALK_LLM, kind, choices, WALK_PROMPT, lambda: walk_situation(o, w, choices))

    def walk_answer(req, fallback):
        return llm_answer(req, fallback, "おさんぽ")

    def walk_apply(ans, o, kind):
        """選んだ動きを始める"""
        w, (act, how) = st["walk"], ans
        w["ask"], w["think"] = None, False
        w["hist"] = (w["hist"] + [act])[-4:]
        where = f"正面 {o['front']:.2f}m に物" if kind == "blocked" else "広い所"
        node.get_logger().info(f"おさんぽ: {where} → {act} ({how})")
        if kind == "blocked":            # 正面が空くまで同じ向きに回る
            w.update(phase="turn", dir=1.0 if act == "LEFT" else -1.0, th=st["th"])
            return
        deg, wdir = WALK_VEER_DEG, 1.0 if act == "LEFT" else -1.0
        if act == "PERSON":
            p = person_seen()
            if not p:
                return                   # 選んでいる間に見えなくなった: そのまま進む
            deg, wdir = math.degrees(abs(p[0])), (-1.0 if p[0] > 0 else 1.0) * TURN_SIGN
        if act != "FORWARD":
            w.update(phase="veer", dir=wdir, th=st["th"], deg=deg, why=act,
                     veer_until=time.monotonic() + math.radians(deg) / WALK_TURN_SPEED * 2 + 1)

    def walk_cmd():
        """おさんぽ中の (vx, wz)。やめたら None"""
        w = st["walk"]
        if not w:
            return None
        o = obstacle_now()
        if time.monotonic() > w["until"]:
            stop_walk("time")
            return None
        if camera_gone():
            stop_walk("camera")
            return None
        if not o:
            return 0.0, 0.0              # 知らせが少し途切れた: 見えないまま進まず、止まって待つ
        if w["phase"] == "forward":
            ask = w["ask"]
            if o["front"] is not None and o["front"] < WALK_CLEAR:
                if not ask or ask["kind"] != "blocked":
                    ask = w["ask"] = walk_ask("blocked", o, w)
                ans = walk_answer(ask, walk_decide(o))
                if ans is None:
                    w["think"] = True
                    return 0.0, 0.0      # 次の向きを考えている間は止まって待つ
                walk_apply(ans, o, "blocked")
            else:
                if ask and ask["kind"] == "blocked":
                    ask = w["ask"] = None   # 考えている間に正面が空いた
                    w["think"] = False
                if ask:
                    ans = walk_answer(ask, "FORWARD")   # 答えを待つ間も進む(前に出るのは安全装置が見ている)
                    if ans is not None:
                        walk_apply(ans, o, "open")
                elif time.monotonic() - w["asked"] >= WALK_LLM_EVERY:
                    w["asked"] = time.monotonic()
                    w["ask"] = walk_ask("open", o, w)
                if w["phase"] == "forward":
                    return WALK_SPEED, 0.0
        if w["phase"] == "veer":         # 広い所で少し向きを変えている(決めた角度まで回ったらまた進む)
            if abs(math.degrees(st["th"] - w["th"])) >= w["deg"] or time.monotonic() > w["veer_until"]:
                w["phase"] = "forward"
                return WALK_SPEED, 0.0
            return 0.0, WALK_TURN_SPEED * w["dir"]
        # 向きを変えている: 正面が空くまで同じ向きに回る(行ったり来たりしない)
        if o["front"] is None or o["front"] >= WALK_CLEAR + 0.1:
            w["phase"] = "forward"
            return WALK_SPEED, 0.0
        if abs(math.degrees(st["th"] - w["th"])) > WALK_TURN_MAX_DEG:
            stop_walk("blocked")
            return None
        return 0.0, WALK_TURN_SPEED * w["dir"]

    def walk_state():
        """/remote に出すおさんぽ中の動き"""
        w = st["walk"]
        if not w:
            return None
        if w["think"]:
            return "think"
        if w["phase"] == "forward":
            return "forward"
        if w["phase"] == "veer" and w.get("why") == "PERSON":
            return "person"
        return "left" if w["dir"] > 0 else "right"

    def on_follow(msg):
        try:
            m = json.loads(msg.data)
            on, sec = bool(m.get("on", True)), min(FOLLOW_SEC_MAX, float(m.get("sec", 300)))
        except (ValueError, TypeError, AttributeError):
            return
        if not on:
            if st["follow"]:
                stop_follow("off")
            return
        if st["test"]:
            return
        if camera_gone():
            node.get_logger().warn("フォロー: カメラから障害物の知らせが無いので始めない")
            stop_follow("camera", force=True)
            return
        if st["walk"]:
            stop_walk("follow")
        now = time.monotonic()
        st["follow"] = {"until": now + sec, "since": now, "seen": 0.0, "act": "find", "block": None, "lost": None,
                        "track": [], "last": None}
        st["target"] = None
        st["move"] = st["turn"] = None
        node.get_logger().info(f"フォロー: 始める({sec:.0f}秒)")
        event({"type": "follow", "state": "start"})

    def stop_follow(why, force=False):
        if not st["follow"] and not force:
            return
        st["follow"] = st["target"] = None
        follow_pub.publish(String(data=json.dumps({"on": False})))   # カメラのノードも追うのをやめる
        node.get_logger().info(f"フォロー: やめる({why})")
        event({"type": "follow", "state": "stop", "why": why})

    def on_follow_target(msg):
        try:
            m = json.loads(msg.data)
            o = m.get("obstacle") or {}
            obs = {k: (float(o[k]) if o.get(k) is not None else None) for k in ("front", "left", "right")}
            pos = None if m.get("lost") else (float(m["x"]), float(m["d"]))
        except (ValueError, TypeError, AttributeError, KeyError):
            return
        st["target"] = {"pos": pos, "face": bool(m.get("face")), "obstacle": obs, "at": time.monotonic()}

    def follow_decide(o, t):
        """フォローの次の動き(4-link-robot の Jev と同じ形の判断: FORWARD / LEFT / RIGHT / WAIT)。
        o は人を除いた障害物、t は人の (x, 前)。人との間の正面に物が無ければ FORWARD。あれば空いている側へ横に動き
        (両方空いていれば人のいる側)、両方塞がっていれば WAIT。local-jev などに差し替えるときはここを置き換える"""
        front = o["front"]
        if front is None or front >= FOLLOW_CLEAR or front >= t[1] - 0.2:
            return "FORWARD"             # 物が無い・人より向こうにある
        far = {k: (o[k] if o[k] is not None else 9.0) for k in ("left", "right")}
        open_ = [k for k in far if far[k] >= FOLLOW_FREE]
        if len(open_) == 2:
            return "RIGHT" if t[0] > 0 else "LEFT"
        return open_[0].upper() if open_ else "WAIT"

    def deg_text(a):
        """右への角度 [度] を言葉に"""
        return "正面" if abs(a) < 5 else f"{'右' if a > 0 else '左'}に{abs(a):.0f}度"

    def obstacle_lines(o, names=(("front", "前"), ("left", "左"), ("right", "右"))):
        return [f"{name}: {o[k]:.1f}m 先に物がある" if o.get(k) is not None else f"{name}: 物は見えない(空いている)"
                for k, name in names]

    def follow_track(f, x, d, at):
        """人の動きを覚える(見失ったとき・待っているときに LLM へ渡す)。向きは台車が回った分を足した部屋の中の向き"""
        f["last"] = (x, d, st["th"])
        tr = f["track"]
        if tr and tr[-1][0] == at:
            return                       # 同じ知らせ(カメラは数 fps)
        tr.append((at, math.degrees(st["th"]) - math.degrees(math.atan2(x, d)), math.hypot(x, d)))
        while tr and tr[0][0] < at - FOLLOW_TRACK_SEC:
            tr.pop(0)

    def follow_motion(f):
        """少し前からの人の動き (左へ動いた角度 [度], 近づいた距離 [m])"""
        tr = f["track"]
        if len(tr) < 2:
            return 0.0, 0.0
        return tr[-1][1] - tr[0][1], tr[0][2] - tr[-1][2]

    def motion_text(f):
        side, closer = follow_motion(f)
        s = [f"{'左' if side > 0 else '右'}へ動いていた({abs(side):.0f}度)"] if abs(side) >= FOLLOW_MOVE_DEG else []
        if abs(closer) >= 0.2:
            s.append("近づいてきていた" if closer > 0 else "離れていっていた")
        return "、".join(s) or "ほとんど動いていなかった"

    def follow_block_situation(f, t, b, choices, now):
        """人との間が塞がって待っているときの様子(LLM に渡す)"""
        x, d = t["pos"]
        lines = [f"マスター: {deg_text(math.degrees(math.atan2(x, d)))}、{math.hypot(x, d):.1f}m 先"]
        lines += obstacle_lines(t["obstacle"], (("front", "マスターとの間の正面"), ("left", "左"), ("right", "右")))
        lines.append(f"マスターのこの2秒の動き: {motion_text(f)}")
        lines.append(f"待っている時間: {now - b['since']:.0f}秒")
        lines.append("声をかけた: " + (f"{now - b['called']:.0f}秒前({b['calls']}回)" if b["calls"] else "まだ"))
        lines.append("最近選んだ動き: " + (", ".join(b["hist"]) or "まだない"))
        lines.append("選択肢: " + " / ".join(choices))
        return "\n".join(lines)

    def follow_block(f, t, now):
        """人との間が両側とも塞がって待っているとき、待つ・声をかける・やめるを選ぶ。やめたら False"""
        b = f["block"]
        if not b:
            b = f["block"] = {"since": now, "next": now + FOLLOW_BLOCK_ASK_SEC, "req": None, "asking": False,
                              "choices": [], "calls": 0, "called": -1e9, "hist": []}
        if not b["asking"]:
            if now < b["next"]:
                return True
            choices = ["WAIT"] + (["CALL"] if now - b["called"] >= FOLLOW_CALL_GAP else []) + (
                ["GIVEUP"] if now - b["since"] >= FOLLOW_GIVEUP_SEC else [])
            b["asking"], b["choices"] = True, choices
            b["req"] = llm_ask(FOLLOW_LLM, "block", choices, FOLLOW_BLOCK_PROMPT,
                               lambda: follow_block_situation(f, t, b, choices, now), temp=0.3)
        rule = "CALL" if "CALL" in b["choices"] and not b["calls"] else "WAIT"   # 今までどおり: 1回だけ知らせて待つ
        ans = llm_answer(b["req"], rule, "フォロー")
        if ans is None:
            return True                  # 考えている間も止まって待っている
        act, how = ans
        b["asking"], b["next"], b["hist"] = False, now + FOLLOW_BLOCK_EVERY, (b["hist"] + [act])[-4:]
        node.get_logger().info(f"フォロー: 人との間が塞がって {now - b['since']:.0f}秒 → {act} ({how})")
        if act == "CALL":
            b["calls"], b["called"], st["blocked_said"] = b["calls"] + 1, now, now
            event({"type": "blocked", "by": "follow", "dist": t["obstacle"]["front"], "free": None})
        elif act == "GIVEUP":
            stop_follow("blocked")
            return False
        return True

    def follow_lost_where(f):
        """最後に見えた人の (今の向きから見た右への角度 [度], 距離 [m])。見失ってから台車が回った分をずらす"""
        x, d, th = f["last"]
        return math.degrees(math.atan2(x, d)) + math.degrees(st["th"] - th), math.hypot(x, d)

    def follow_lost_rule(f):
        """見失ったときの決まりごと: 最後に見えた向きが横ならそちら、横へ動いていたらそちら、どちらでもなければ待つ"""
        a, _ = follow_lost_where(f)
        side, _ = follow_motion(f)
        if abs(a) >= FOLLOW_LOST_SIDE_DEG:
            return "RIGHT" if a > 0 else "LEFT"
        if abs(side) >= FOLLOW_MOVE_DEG:
            return "LEFT" if side > 0 else "RIGHT"
        return "WAIT"

    def follow_lost_situation(f, now):
        a, dist = follow_lost_where(f)
        lines = [f"最後に見えた場所(今の向きから見て): {deg_text(a)}、{dist:.1f}m 先",
                 f"見失う前の動き: {motion_text(f)}", f"見失ってから: {now - f['seen']:.1f}秒"]
        lines += obstacle_lines(obstacle_now() or {})
        lines.append("選択肢: WAIT / LEFT / RIGHT")
        return "\n".join(lines)

    def follow_lost(f, now):
        """見失ったときの (vx, vy, wz)。待つか、その場で回って探すかを選ぶ。見つからずにやめたら None"""
        L = f["lost"]
        if not L:
            L = f["lost"] = {"req": None, "asking": False, "act": None, "until": None}
        if L["act"] is None:
            if now - f["seen"] < FOLLOW_LOST_ASK_SEC:
                f["act"] = "lost"
                return 0.0, 0.0, 0.0
            if not L["asking"]:
                L["asking"] = True
                L["req"] = llm_ask(FOLLOW_LLM, "lost", ["WAIT", "LEFT", "RIGHT"], FOLLOW_LOST_PROMPT,
                                   lambda: follow_lost_situation(f, now), temp=0.3)
            ans = llm_answer(L["req"], follow_lost_rule(f), "フォロー")
            if ans is None:
                f["act"] = "lost"
                return 0.0, 0.0, 0.0
            act, how = ans
            a, dist = follow_lost_where(f)
            node.get_logger().info(f"フォロー: 見失った(最後は {deg_text(a)} {dist:.1f}m・{motion_text(f)}) → {act} ({how})")
            L["act"] = act
            if act == "WAIT":
                L["until"] = now + FOLLOW_LOST_SEC
            else:
                L.update(th=st["th"], dir=(1.0 if act == "LEFT" else -1.0) * TURN_SIGN,
                         turn_until=now + math.radians(FOLLOW_SEARCH_DEG) / SEARCH_SPEED + 2)
        if L["until"] is None:           # その場で回って探している(見つかればカメラのノードが追い直す)
            if abs(math.degrees(st["th"] - L["th"])) < FOLLOW_SEARCH_DEG and now < L["turn_until"]:
                f["act"] = "search"
                return 0.0, 0.0, SEARCH_SPEED * L["dir"]
            node.get_logger().info(f"フォロー: {FOLLOW_SEARCH_DEG}度回っても見つからない。少し待つ")
            L["until"] = now + FOLLOW_LOST_SEC
        if now > L["until"]:
            stop_follow("lost")
            return None
        f["act"] = "lost"
        return 0.0, 0.0, 0.0

    def follow_cmd():
        """フォロー中の (vx, vy, wz)。やめたら None"""
        f, t, now = st["follow"], st["target"], time.monotonic()
        if not f:
            return None
        if now > f["until"]:
            stop_follow("time")
            return None
        if camera_gone():
            stop_follow("camera")
            return None
        if not obstacle_now():
            return 0.0, 0.0, 0.0         # 知らせが少し途切れた: 見えないまま進まず、止まって待つ
        fresh = t and now - t["at"] <= FOLLOW_STALE_SEC
        if not fresh or t["pos"] is None:
            if not f["seen"]:
                if now - f["since"] > FOLLOW_FIND_SEC:
                    stop_follow("nobody")
                    return None
                f["act"] = "find"
            else:
                return follow_lost(f, now)   # 待つか、回って探す(人が戻ってくる・カメラが見つけ直す)
            return 0.0, 0.0, 0.0
        if not f["seen"]:
            node.get_logger().info(f"フォロー: ついていく人 {t['pos'][1]:.2f}m 先")
        if f["lost"]:
            node.get_logger().info(f"フォロー: 見つけた({now - f['seen']:.1f}秒ぶり)")
            f["lost"] = None
        f["seen"] = now
        x, d = t["pos"]
        follow_track(f, x, d, t["at"])
        dist, angle = math.hypot(x, d), math.atan2(x, d)   # 右にいるほど正
        wz = 0.0
        if abs(math.degrees(angle)) > (FOLLOW_TURN_NEAR_DEG if dist <= FOLLOW_DIST + 0.1 else FOLLOW_TURN_DEG):
            wz = -math.copysign(min(FOLLOW_TURN_MAX, max(TURN_MIN, TURN_GAIN * abs(angle))), angle) * TURN_SIGN
        vx = min(FOLLOW_SPEED, FOLLOW_GAIN * (dist - FOLLOW_DIST)) if dist > FOLLOW_DIST + 0.1 else 0.0
        vx *= max(0.0, 1 - abs(math.degrees(angle)) / FOLLOW_TURN_SLOW_DEG)
        act = (follow_decide(t["obstacle"], (x, d)) if vx > 0
               else "NEAR" if dist <= FOLLOW_DIST + 0.1 else "TURN")   # 近いので待つ / 向きを合わせてから進む
        vy = 0.0
        if act in ("LEFT", "RIGHT"):
            vx, vy = 0.0, FOLLOW_STRAFE * (1.0 if act == "LEFT" else -1.0)
        elif act == "WAIT":
            vx = 0.0
        if act != "WAIT":
            f["block"] = None
        elif not follow_block(f, t, now):    # 待つ・声をかける・やめるを選ぶ
            return None
        if act.lower() != f["act"]:
            node.get_logger().info(f"フォロー: {act} (人 {dist:.2f}m {math.degrees(angle):+.0f}度 "
                                   f"間の正面 {t['obstacle']['front'] if t['obstacle']['front'] is not None else '-'}m)")
            f["act"] = act.lower()
        return vx, vy, wz

    def on_turn_enable(msg):
        st["turn_enable"] = bool(msg.data)
        if not msg.data:
            st["turn"] = None
        node.get_logger().info(f"人の方を向く: {'する' if msg.data else 'しない'}")

    def turn_cmd():
        """人の方を向いている間の回る速さ [rad/s]。向き終わった・やめたら None"""
        t, p, now = st["turn"], st["person"], time.monotonic()
        if not t:
            return None
        seen = p and now - p[2] <= TURN_LOST_SEC
        if t["search"]:
            if seen and p[2] > t.get("since", 0):
                t["search"] = False      # 見つけた: ここから顔を見ながら正面に合わせる
                node.get_logger().info(f"顔を見つけた: {math.degrees(math.atan2(p[0], p[1])):+.0f}度")
            elif now > t["until"] or abs(math.degrees(st["th"] - t["th"])) >= SEARCH_MAX_DEG:
                node.get_logger().info(f"顔が見つからなかった: {t['reason']}")
                st["turn"] = None
                return None
            else:
                return SEARCH_SPEED * t["side"] * TURN_SIGN
        if now > t["until"] or not seen:
            st["turn"] = None
            return None
        angle = math.atan2(p[0], p[1])   # 右にいるほど正
        if abs(math.degrees(angle)) <= TURN_DONE_DEG:
            node.get_logger().info(f"向き終わった: {t['reason']}")
            st["turn"] = None
            return None
        wz = min(TURN_MAX, max(TURN_MIN, TURN_GAIN * abs(angle)))
        return -math.copysign(wz, angle) * TURN_SIGN   # 右にいたら右回り(angular.z は左回りが正)

    def on_test(msg):
        try:
            m = json.loads(msg.data)
            wheel, pwm = int(m["wheel"]), clamp(int(m.get("pwm", 120)), 255)
            sec = min(3.0, float(m.get("sec", 1)))
        except (ValueError, KeyError, TypeError):
            return
        if 0 <= wheel < 4:
            st["test"] = (wheel, pwm * INVERT[wheel], time.monotonic() + sec)   # 正の PWM で前へ進む向き
            node.get_logger().info(f"試し回し: {WHEELS[wheel]} PWM {pwm} {sec}秒")

    def wheel_targets():
        """cmd_vel → 4輪の速さ [パルス/秒](上から見てローラーが X 字に並ぶメカナムの付け方)"""
        if time.monotonic() - st["cmd_at"] > CMD_TIMEOUT_SEC:
            st["cmd"] = (0.0, 0.0, 0.0)
            move = move_cmd()
            follow = follow_cmd() if move is None else None
            turn = turn_cmd() if move is None and follow is None else None
            walk = walk_cmd() if move is None and follow is None and turn is None else None
            if move is not None:
                st["cmd"] = (move[0], 0.0, move[1])
            elif follow is not None:
                st["cmd"] = follow
            elif turn is not None:
                st["cmd"] = (0.0, 0.0, turn)
            elif walk is not None:
                st["cmd"] = (walk[0], 0.0, walk[1])
        manual = time.monotonic() - st["cmd_at"] <= CMD_TIMEOUT_SEC
        vx, vy, wz = guard_forward(*st["cmd"], "manual" if manual else "move" if st["move"] else "follow" if st["follow"] else "walk" if st["walk"] else "turn")
        vx, vy, wz = guard_lidar(vx, vy, wz)
        if st["blocked"] and st["move"] and st["move"]["vx"] > 0:
            st["move"] = None            # 「前に来て」は止めて終わり(障害物の前で待ち続けない)
        v = (vx - vy - LXY * wz, vx + vy + LXY * wz, vx + vy - LXY * wz, vx - vy + LXY * wz)
        return [int(round(v[i] / M_PER_PULSE)) * INVERT[i] for i in range(4)]

    def tick():
        test = st["test"]
        try:
            if test and time.monotonic() < test[2]:
                pwm = [0] * 4
                pwm[test[0]] = test[1]
                res = router.call("base_pwm", pwm)
            else:
                st["test"] = None
                res = router.call("base_set", wheel_targets())
            vals = [int(s) for s in str(res).split(",")]
            pulses, fault, enc_b = vals[:4], vals[4], vals[5] if len(vals) > 5 else 0
            if not st["ok"]:
                node.get_logger().info("STM32 とつながった")
            st["ok"], st["error"] = True, ""
        except (OSError, RuntimeError, ValueError) as e:
            if st["ok"] or not st["error"]:
                node.get_logger().warn(f"STM32 とつながらない: {e}")
            st["ok"], st["error"] = False, str(e)[:120]
            router.close()
            st["last"] = None
            st["n"] += 1
            if st["n"] % STATUS_EVERY == 0:
                publish_status()
            return
        now = time.monotonic()
        dt, st["t"] = now - st["t"], now
        st["fault"], st["enc_b"] = fault, enc_b
        if st["last"] is not None and dt > 0:
            d = [(pulses[i] - st["last"][i]) * INVERT[i] * M_PER_PULSE for i in range(4)]   # 各輪の進んだ距離 [m]
            st["speed"] = [round(x / dt, 3) for x in d]
            dx = sum(d) / 4
            dy = (-d[0] + d[1] + d[2] - d[3]) / 4
            dth = (-d[0] + d[1] - d[2] + d[3]) / (4 * LXY)
            th = st["th"] + dth / 2
            st["x"] += dx * math.cos(th) - dy * math.sin(th)
            st["y"] += dx * math.sin(th) + dy * math.cos(th)
            st["th"] += dth
            o = Odometry()
            o.header.stamp = node.get_clock().now().to_msg()
            o.header.frame_id, o.child_frame_id = "odom", "base_link"
            o.pose.pose.position.x, o.pose.pose.position.y = st["x"], st["y"]
            o.pose.pose.orientation.z, o.pose.pose.orientation.w = math.sin(st["th"] / 2), math.cos(st["th"] / 2)
            o.twist.twist.linear.x, o.twist.twist.linear.y, o.twist.twist.angular.z = dx / dt, dy / dt, dth / dt
            odom_pub.publish(o)
        st["last"] = pulses
        st["n"] += 1
        if st["n"] % STATUS_EVERY == 0:
            publish_status()

    def publish_status():
        status_pub.publish(String(data=json.dumps({
            "ok": st["ok"], "error": st["error"], "speed": st["speed"],
            "fault": [WHEELS[i] for i in range(4) if st["fault"] & (1 << i)],
            "enc_b": [WHEELS[i] for i in range(4) if st["enc_b"] & (1 << i)],   # 向きを B相で読めている車輪
            "cmd": [round(c, 2) for c in st["cmd"]], "test": WHEELS[st["test"][0]] if st["test"] else None,
            "turn": st["turn"]["reason"] if st["turn"] else None, "turn_enable": st["turn_enable"],
            "move": st["move"]["action"] if st["move"] else None,
            "obstacle": st["obstacle"] if time.monotonic() - st["obstacle_at"] < OBSTACLE_STALE_SEC else None,
            "blocked": st["blocked"],
            "lidar": lidar_now(), "lidar_limit": st["lidar_limit"],
            "walk": walk_state(),
            "follow": st["follow"]["act"] if st["follow"] else None,
            "follow_dist": (round(math.hypot(*st["target"]["pos"]), 2) if st["follow"] and st["target"] and st["target"]["pos"]
                            and time.monotonic() - st["target"]["at"] <= FOLLOW_STALE_SEC else None),
        }, ensure_ascii=False)))

    node.create_subscription(Twist, "/cmd_vel", on_cmd, 10)
    node.create_subscription(String, "/ritsu/base_test", on_test, 10)
    node.create_subscription(PointStamped, "/ritsu/person", on_person, 10)
    node.create_subscription(String, "/ritsu/turn", on_turn, 10)
    node.create_subscription(Bool, "/ritsu/turn_enable", on_turn_enable, 10)
    node.create_subscription(String, "/ritsu/move", on_move, 10)
    node.create_subscription(String, "/ritsu/obstacle", on_obstacle, 10)
    node.create_subscription(LaserScan, "/scan", on_scan, qos_profile_sensor_data)
    node.create_subscription(String, "/ritsu/walk", on_walk, 10)
    node.create_subscription(String, "/ritsu/follow", on_follow, 10)
    node.create_subscription(String, "/ritsu/follow_target", on_follow_target, 10)
    node.create_timer(1.0 / RATE_HZ, tick)
    node.get_logger().info(f"台車: 車輪 直径{WHEEL_R * 2:.3f}m 向き{INVERT} 最大 {MAX_LINEAR}m/s {MAX_ANGULAR}rad/s "
                           f"ソケット {ROUTER_SOCK} 人の方を向く {'する' if TURN_ENABLE else 'しない'}(最大 {TURN_MAX}rad/s) "
                           f"おさんぽの行き先 {'LLM(' + WALK_LLM_MODEL + ')' if WALK_LLM else '決まりごと'} "
                           f"フォローで塞がった・見失ったとき {'LLM' if FOLLOW_LLM else '決まりごと'} "
                           f"LiDAR の安全装置 {'する' if LIDAR_GUARD else 'しない'}(台車 {ROBOT_LENGTH}x{ROBOT_WIDTH}m、"
                           f"止めるすき間 前{LIDAR_STOP_FRONT} 後{LIDAR_STOP_BACK} 横{LIDAR_STOP_SIDE}m)")
    try:
        rclpy.spin(node)
    except (KeyboardInterrupt, Exception):
        pass
    finally:
        try:
            router.call("base_set", [0, 0, 0, 0])
        except Exception:
            pass


if __name__ == "__main__":
    main()
