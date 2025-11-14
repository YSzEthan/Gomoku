#!/usr/bin/env python3
"""
區網自動發現功能模組
使用UDP廣播來發現同一網段的遊戲伺服器
"""

import socket
import threading
import time
import json
from typing import List, Dict, Optional


class LANDiscovery:
    def __init__(self, broadcast_port: int = 12346):
        self.broadcast_port = broadcast_port
        self.servers_found: Dict[str, dict] = {}  # IP -> server info
        self.discovery_socket = None
        self.broadcast_socket = None
        self.listening = False
        self.broadcasting = False
        self.listen_thread = None
        self.broadcast_thread = None

    def start_discovery(self, timeout: float = 5.0) -> List[dict]:
        """開始搜尋區網內的遊戲伺服器"""
        print("🔍 搜尋區網內的遊戲伺服器...")

        self.servers_found.clear()
        self.listening = True

        # 創建監聽socket
        try:
            self.discovery_socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            self.discovery_socket.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
            self.discovery_socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            self.discovery_socket.bind(('', self.broadcast_port))
            self.discovery_socket.settimeout(1.0)
        except Exception as e:
            print(f"❌ 無法創建監聽socket: {e}")
            return []

        # 開始監聽回應
        self.listen_thread = threading.Thread(target=self._listen_for_responses)
        self.listen_thread.daemon = True
        self.listen_thread.start()

        # 發送廣播請求
        self._send_discovery_broadcast()

        # 等待回應
        print(f"⏱️  等待回應 {timeout} 秒...")
        time.sleep(timeout)

        # 停止搜尋
        self.stop_discovery()

        servers = list(self.servers_found.values())
        print(f"✅ 找到 {len(servers)} 個遊戲伺服器")

        return servers

    def start_server_broadcast(self, server_info: dict):
        """開始廣播伺服器資訊"""
        print("📡 開始廣播伺服器資訊...")

        self.server_info = server_info
        self.broadcasting = True

        # 創建廣播監聽socket
        try:
            self.broadcast_socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            self.broadcast_socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            self.broadcast_socket.bind(('', self.broadcast_port))
            self.broadcast_socket.settimeout(1.0)
        except Exception as e:
            print(f"❌ 無法創建廣播socket: {e}")
            return

        # 開始監聽廣播請求
        self.broadcast_thread = threading.Thread(target=self._handle_discovery_requests)
        self.broadcast_thread.daemon = True
        self.broadcast_thread.start()

    def stop_discovery(self):
        """停止搜尋"""
        self.listening = False
        if self.discovery_socket:
            try:
                self.discovery_socket.close()
            except:
                pass

    def stop_server_broadcast(self):
        """停止廣播"""
        self.broadcasting = False
        if self.broadcast_socket:
            try:
                self.broadcast_socket.close()
            except:
                pass

    def _send_discovery_broadcast(self):
        """發送搜尋廣播"""
        try:
            broadcast_socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            broadcast_socket.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)

            discovery_msg = {
                "type": "DISCOVERY_REQUEST",
                "timestamp": time.time()
            }

            message = json.dumps(discovery_msg).encode('utf-8')

            # 發送到常見的廣播地址
            broadcast_addresses = [
                '255.255.255.255',
                '192.168.1.255',
                '192.168.0.255',
                '10.0.0.255',
                '172.16.255.255'
            ]

            for addr in broadcast_addresses:
                try:
                    broadcast_socket.sendto(message, (addr, self.broadcast_port))
                except:
                    pass

            broadcast_socket.close()
            print("📤 已發送搜尋廣播")

        except Exception as e:
            print(f"❌ 發送廣播失敗: {e}")

    def _listen_for_responses(self):
        """監聽伺服器回應"""
        while self.listening:
            try:
                data, addr = self.discovery_socket.recvfrom(1024)
                message = json.loads(data.decode('utf-8'))

                if message.get("type") == "DISCOVERY_RESPONSE":
                    server_ip = addr[0]
                    server_info = message.get("server_info", {})

                    # 避免發現自己
                    if server_ip not in ['127.0.0.1', 'localhost']:
                        self.servers_found[server_ip] = {
                            'ip': server_ip,
                            'port': server_info.get('port', 12345),
                            'room_id': server_info.get('room_id', 'default'),
                            'game_type': server_info.get('game_type', '五子棋'),
                            'board_size': server_info.get('board_size', 15),
                            'players_count': server_info.get('players_count', 0),
                            'host_name': server_info.get('host_name', '未知主機'),
                            'last_seen': time.time()
                        }
                        print(f"🎯 發現伺服器: {server_ip}:{server_info.get('port', 12345)} - {server_info.get('host_name', '未知主機')}")

            except socket.timeout:
                continue
            except Exception as e:
                if self.listening:
                    print(f"❌ 監聽回應時發生錯誤: {e}")

    def _handle_discovery_requests(self):
        """處理搜尋請求並回應"""
        while self.broadcasting:
            try:
                data, addr = self.broadcast_socket.recvfrom(1024)
                message = json.loads(data.decode('utf-8'))

                if message.get("type") == "DISCOVERY_REQUEST":
                    # 回應搜尋請求
                    response = {
                        "type": "DISCOVERY_RESPONSE",
                        "server_info": self.server_info,
                        "timestamp": time.time()
                    }

                    response_data = json.dumps(response).encode('utf-8')

                    # 創建回應socket
                    response_socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
                    response_socket.sendto(response_data, (addr[0], self.broadcast_port))
                    response_socket.close()

                    print(f"📤 回應搜尋請求: {addr[0]}")

            except socket.timeout:
                continue
            except Exception as e:
                if self.broadcasting:
                    print(f"❌ 處理搜尋請求時發生錯誤: {e}")

    def get_local_ip(self) -> str:
        """獲取本機IP地址"""
        try:
            # 創建一個連接到外部地址的socket來獲取本機IP
            temp_socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            temp_socket.connect(("8.8.8.8", 80))
            local_ip = temp_socket.getsockname()[0]
            temp_socket.close()
            return local_ip
        except:
            return "127.0.0.1"

    def get_hostname(self) -> str:
        """獲取主機名稱"""
        try:
            return socket.gethostname()
        except:
            return "未知主機"


# 測試功能
if __name__ == "__main__":
    discovery = LANDiscovery()

    print("測試1: 搜尋區網伺服器")
    servers = discovery.start_discovery(3.0)

    print(f"\n找到的伺服器:")
    for server in servers:
        print(f"  - {server['ip']}:{server['port']} ({server['host_name']})")

    print("\n測試2: 啟動伺服器廣播")
    server_info = {
        'port': 12345,
        'room_id': 'test_room',
        'game_type': '五子棋',
        'board_size': 15,
        'players_count': 1,
        'host_name': discovery.get_hostname()
    }

    discovery.start_server_broadcast(server_info)

    try:
        print("廣播10秒後停止...")
        time.sleep(10)
    except KeyboardInterrupt:
        pass
    finally:
        discovery.stop_server_broadcast()
        print("測試完成")