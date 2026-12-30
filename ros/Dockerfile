# 律の ROS 2 (Jazzy) ノード群: rosbridge と人検出(Orbbec Gemini 335)・記憶・台車・LiDAR(RPLIDAR C1)
# x86_64 の開発PC / arm64 の UNO Q どちらでも同じイメージでビルドできる
FROM ros:jazzy-ros-base

RUN apt-get update && apt-get install -y --no-install-recommends \
    ros-jazzy-rosbridge-server python3-pip python3-msgpack libusb-1.0-0 udev \
    && rm -rf /var/lib/apt/lists/*

# Orbbec公式Python SDK。サンプル用の依存(open3d等)まで入るため --no-deps で本体だけ入れる
RUN pip install --no-cache-dir --break-system-packages --no-deps pyorbbecsdk2==2.1.1
COPY requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir --break-system-packages -r /tmp/requirements.txt

# LiDAR (Slamtec RPLIDAR C1) の ROS 2 ドライバー。apt の rplidar_ros 2.1.0 には C1 の設定が無いので、
# Slamtec 公式の sllidar_ros2 を版を固定してビルドする(/opt/sllidar_ws。ritsu_entry.sh が読み込む)
ARG SLLIDAR_COMMIT=34300099fadfc772965962dec837bf436706188f
RUN mkdir -p /opt/sllidar_ws/src && cd /opt/sllidar_ws/src \
    && git clone https://github.com/Slamtec/sllidar_ros2.git && cd sllidar_ros2 && git checkout ${SLLIDAR_COMMIT} \
    && cd /opt/sllidar_ws && . /opt/ros/jazzy/setup.sh \
    && colcon build --packages-select sllidar_ros2 --cmake-args -DCMAKE_BUILD_TYPE=Release \
    && rm -rf build log src/sllidar_ros2/.git

WORKDIR /app
# 顔検出モデル YuNet (OpenCV Zoo, MIT License, 約230KB)
ADD https://media.githubusercontent.com/media/opencv/opencv_zoo/main/models/face_detection_yunet/face_detection_yunet_2023mar.onnx models/yunet.onnx
# 顔の見分け(マスターの顔) SFace (OpenCV Zoo, Apache 2.0, 約37MB)
ADD https://media.githubusercontent.com/media/opencv/opencv_zoo/main/models/face_recognition_sface/face_recognition_sface_2021dec.onnx models/sface.onnx
COPY ritsu_perception.py ritsu_memory.py ritsu_base.py ritsu_entry.sh ritsu_lidar.launch.py ./
RUN chmod +x ritsu_entry.sh
ENV PYTHONUNBUFFERED=1
# ROS 2 の環境を読み込み、RITSU_LINK_IPS があれば ROS 2 の通信を有線LANだけにしてからコマンドを動かす
ENTRYPOINT ["/app/ritsu_entry.sh"]
