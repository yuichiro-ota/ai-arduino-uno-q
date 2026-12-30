#!/bin/bash
# 律の ROS 2 コンテナの入口: ROS 2 の環境を読み込んで、渡されたコマンドを動かす。
# RITSU_LINK_IPS(例 10.10.0.1,10.10.0.2)があれば、ROS 2(Fast DDS)の通信を
# そのIPのインターフェース(2台の UNO Q をつなぐ有線LAN)と、同じ機械の中(共有メモリ・127.0.0.1)だけにする。
# Wi-Fi 側には ROS 2 を流さない。この機械に無いIPは無視されるので、2台とも同じ値でよい。
# 空なら今までどおり(すべてのインターフェース)。
set -e
source /opt/ros/jazzy/setup.bash
# LiDAR のドライバー(sllidar_ros2)をビルドしてあれば読み込む
[ -f /opt/sllidar_ws/install/setup.bash ] && source /opt/sllidar_ws/install/setup.bash

if [ -n "${RITSU_LINK_IPS:-}" ]; then
  addrs="        <address>127.0.0.1</address>"
  peers="          <locator><udpv4><address>127.0.0.1</address></udpv4></locator>"
  IFS=',' read -ra ips <<< "$RITSU_LINK_IPS"
  for ip in "${ips[@]}"; do
    ip="${ip// /}"
    [ -n "$ip" ] || continue
    addrs+=$'\n'"        <address>${ip}</address>"
    peers+=$'\n'"          <locator><udpv4><address>${ip}</address></udpv4></locator>"
  done
  cat > /tmp/ritsu_fastdds.xml <<EOF
<?xml version="1.0" encoding="UTF-8" ?>
<profiles xmlns="http://www.eprosima.com/XMLSchemas/fastRTPS_Profiles">
  <transport_descriptors>
    <transport_descriptor>
      <transport_id>ritsu_shm</transport_id>
      <type>SHM</type>
    </transport_descriptor>
    <transport_descriptor>
      <transport_id>ritsu_link</transport_id>
      <type>UDPv4</type>
      <maxInitialPeersRange>32</maxInitialPeersRange>
      <interfaceWhiteList>
${addrs}
      </interfaceWhiteList>
    </transport_descriptor>
  </transport_descriptors>
  <participant profile_name="ritsu" is_default_profile="true">
    <rtps>
      <!-- 相手は決まっているので、マルチキャストに頼らず直接たずねる(有線が抜けても同じ機械の中は見つけ合える)。
           1台に ROS 2 のプロセスがいくつもあるので、たずねる番号の幅を広げる -->
      <builtin>
        <initialPeersList>
${peers}
        </initialPeersList>
      </builtin>
      <userTransports>
        <transport_id>ritsu_shm</transport_id>
        <transport_id>ritsu_link</transport_id>
      </userTransports>
      <useBuiltinTransports>false</useBuiltinTransports>
    </rtps>
  </participant>
</profiles>
EOF
  # Jazzy の Fast DDS 2.x は FASTRTPS_…、3.x からは FASTDDS_… を読む
  export FASTRTPS_DEFAULT_PROFILES_FILE=/tmp/ritsu_fastdds.xml FASTDDS_DEFAULT_PROFILES_FILE=/tmp/ritsu_fastdds.xml
  echo "ritsu_entry: ROS 2 は ${RITSU_LINK_IPS} と同じ機械の中だけで通信します" >&2
fi

exec "$@"
