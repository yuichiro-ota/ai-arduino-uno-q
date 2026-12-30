"""
律の LiDAR (Slamtec RPLIDAR C1) を起動する。

  /scan  sensor_msgs/LaserScan  frame_id=laser。360度、約10回/秒(C1 の Standard モード)
  TF     base_link → laser       台車の中心から見た LiDAR の位置と向き(静的)

環境変数
  LIDAR_PORT      シリアルポート (default /dev/ttyUSB0。/dev/serial/by-id/... を書くと挿す口が変わっても同じ)
  LIDAR_BAUD      通信速度 (default 460800。C1 の値)
  LIDAR_INVERTED  LiDAR を逆さに付けたら true (default false)
  LIDAR_X / LIDAR_Y / LIDAR_Z  台車の中心から LiDAR までの距離 [m] (前 / 左 / 上。default 0 / 0 / 0.15)
  LIDAR_YAW_DEG   LiDAR の 0度が台車の前から左回りに何度ずれているか [度] (default 0)
"""
import math
import os

from launch import LaunchDescription
from launch_ros.actions import Node


def env(name, default):
    return os.environ.get(name, default)


def generate_launch_description():
    yaw = math.radians(float(env('LIDAR_YAW_DEG', '0')))
    return LaunchDescription([
        Node(
            package='sllidar_ros2',
            executable='sllidar_node',
            name='sllidar_node',
            output='screen',
            respawn=True,            # 抜けた・つながらないときは数秒おきにやり直す
            respawn_delay=3.0,
            parameters=[{
                'channel_type': 'serial',
                'serial_port': env('LIDAR_PORT', '/dev/ttyUSB0'),
                'serial_baudrate': int(env('LIDAR_BAUD', '460800')),
                'frame_id': 'laser',
                'inverted': env('LIDAR_INVERTED', 'false').lower() == 'true',
                'angle_compensate': True,
                'scan_mode': 'Standard',
            }],
        ),
        Node(
            package='tf2_ros',
            executable='static_transform_publisher',
            name='laser_tf',
            arguments=[
                '--x', env('LIDAR_X', '0'), '--y', env('LIDAR_Y', '0'), '--z', env('LIDAR_Z', '0.15'),
                '--yaw', str(yaw), '--pitch', '0', '--roll', '0',
                '--frame-id', 'base_link', '--child-frame-id', 'laser',
            ],
        ),
    ])
