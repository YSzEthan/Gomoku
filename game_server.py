#!/usr/bin/env python3
"""
五子棋遊戲服務器
支援多玩家IP連線對戰
"""

import socket
import threading
import json
import time
from typing import Dict, List, Optional, Tuple

class GameRoom:
    def __init__(self, room_id: str, board_size: int = 15, game_type: str = "五子棋"):
        self.room_id = room_id
        self.board_size = board_size
        self.game_type = game_type
        self.board = [[0 for _ in range(board_size)] for _ in range(board_size)]
        self.players: List[Optional[socket.socket]] = [None, None]  # [黑棋, 白棋]
        self.current_player = 1  # 1=黑棋先手, 2=白棋
        self.game_started = False
        self.game_over = False
        self.winner = 0
        self.move_history = []
        self.win_length = 5 if game_type == "五子棋" else 6
        self.restart_requests = set()  # 記錄哪些玩家請求重新開始

    def add_player(self, client_socket: socket.socket) -> Optional[int]:
        """添加玩家到房間，返回玩家編號(1或2)，滿了返回None"""
        for i in range(2):
            if self.players[i] is None:
                self.players[i] = client_socket
                if i == 1:  # 第二個玩家加入，開始遊戲
                    self.game_started = True
                return i + 1
        return None

    def remove_player(self, client_socket: socket.socket):
        """移除玩家"""
        for i in range(2):
            if self.players[i] == client_socket:
                self.players[i] = None
                self.game_started = False
                break

    def is_valid_move(self, row: int, col: int) -> bool:
        """檢查是否為有效移動"""
        return (0 <= row < self.board_size and
                0 <= col < self.board_size and
                self.board[row][col] == 0)

    def make_move(self, row: int, col: int, player: int) -> bool:
        """下棋，返回是否成功"""
        if not self.is_valid_move(row, col) or player != self.current_player:
            return False

        self.board[row][col] = player
        self.move_history.append((row, col, player))

        # 檢查是否獲勝
        if self.check_winner(row, col, player):
            self.game_over = True
            self.winner = player
        else:
            # 切換玩家
            self.current_player = 2 if self.current_player == 1 else 1

        return True

    def check_winner(self, row: int, col: int, player: int) -> bool:
        """檢查是否獲勝"""
        directions = [(0, 1), (1, 0), (1, 1), (1, -1)]

        for dr, dc in directions:
            count = 1
            # 向前檢查
            r, c = row + dr, col + dc
            while (0 <= r < self.board_size and 0 <= c < self.board_size and
                   self.board[r][c] == player):
                count += 1
                r += dr
                c += dc

            # 向後檢查
            r, c = row - dr, col - dc
            while (0 <= r < self.board_size and 0 <= c < self.board_size and
                   self.board[r][c] == player):
                count += 1
                r -= dr
                c -= dc

            if count >= self.win_length:
                return True

        return False

    def get_game_state(self) -> dict:
        """獲取遊戲狀態"""
        return {
            "type": "GAME_STATE",
            "room_id": self.room_id,
            "board": self.board,
            "current_player": self.current_player,
            "game_started": self.game_started,
            "game_over": self.game_over,
            "winner": self.winner,
            "board_size": self.board_size,
            "game_type": self.game_type,
            "players_count": len([p for p in self.players if p is not None])
        }

    def broadcast_to_players(self, message: dict):
        """向所有玩家廣播消息"""
        message_str = json.dumps(message, ensure_ascii=False) + "\n"
        for player in self.players:
            if player:
                try:
                    player.send(message_str.encode('utf-8'))
                except:
                    pass

    def restart_game(self):
        """重新開始遊戲"""
        self.board = [[0 for _ in range(self.board_size)] for _ in range(self.board_size)]
        self.move_history = []
        self.current_player = 1
        self.game_over = False
        self.winner = 0
        self.restart_requests.clear()

    def request_restart(self, player_num: int) -> bool:
        """玩家請求重新開始遊戲"""
        self.restart_requests.add(player_num)

        # 如果雙方都同意重新開始
        if len(self.restart_requests) >= 2:
            self.restart_game()
            return True
        return False


class GameServer:
    def __init__(self, host: str = "localhost", port: int = 12345):
        self.host = host
        self.port = port
        self.socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.rooms: Dict[str, GameRoom] = {}
        self.client_rooms: Dict[socket.socket, str] = {}  # client -> room_id mapping
        self.running = False

    def start(self):
        """啟動服務器"""
        try:
            self.socket.bind((self.host, self.port))
            self.socket.listen(10)
            self.running = True
            print(f"🚀 遊戲服務器啟動在 {self.host}:{self.port}")
            print("等待玩家連接...")

            while self.running:
                try:
                    client_socket, addr = self.socket.accept()
                    print(f"👤 玩家連接: {addr}")

                    # 為每個客戶端創建處理線程
                    client_thread = threading.Thread(
                        target=self.handle_client,
                        args=(client_socket, addr)
                    )
                    client_thread.daemon = True
                    client_thread.start()

                except socket.error:
                    if self.running:
                        print("❌ 接受連接時發生錯誤")

        except Exception as e:
            print(f"❌ 啟動服務器失敗: {e}")
        finally:
            self.stop()

    def stop(self):
        """停止服務器"""
        self.running = False
        try:
            self.socket.close()
        except:
            pass
        print("🛑 服務器已停止")

    def handle_client(self, client_socket: socket.socket, addr):
        """處理客戶端連接"""
        try:
            while self.running:
                data = client_socket.recv(1024).decode('utf-8')
                if not data:
                    break

                # 處理可能收到多個消息
                messages = data.strip().split('\n')
                for msg_str in messages:
                    if msg_str:
                        try:
                            message = json.loads(msg_str)
                            self.process_message(client_socket, message)
                        except json.JSONDecodeError:
                            self.send_error(client_socket, "無效的消息格式")

        except Exception as e:
            print(f"❌ 處理客戶端 {addr} 時發生錯誤: {e}")
        finally:
            self.disconnect_client(client_socket)

    def process_message(self, client_socket: socket.socket, message: dict):
        """處理客戶端消息"""
        msg_type = message.get("type")

        if msg_type == "JOIN_ROOM":
            self.handle_join_room(client_socket, message)
        elif msg_type == "MOVE":
            self.handle_move(client_socket, message)
        elif msg_type == "GET_STATE":
            self.handle_get_state(client_socket, message)
        elif msg_type == "RESTART_REQUEST":
            self.handle_restart_request(client_socket, message)
        else:
            self.send_error(client_socket, f"未知的消息類型: {msg_type}")

    def handle_join_room(self, client_socket: socket.socket, message: dict):
        """處理加入房間請求"""
        room_id = message.get("room_id", "default")
        board_size = message.get("board_size", 15)
        game_type = message.get("game_type", "五子棋")

        # 創建或獲取房間
        if room_id not in self.rooms:
            self.rooms[room_id] = GameRoom(room_id, board_size, game_type)

        room = self.rooms[room_id]
        player_num = room.add_player(client_socket)

        if player_num is None:
            self.send_error(client_socket, "房間已滿")
            return

        self.client_rooms[client_socket] = room_id

        # 發送加入成功消息
        response = {
            "type": "JOINED",
            "room_id": room_id,
            "player_number": player_num,
            "message": f"成功加入房間，您是玩家{player_num}({'白棋' if player_num == 1 else '黑棋'})"
        }
        self.send_message(client_socket, response)

        # 廣播遊戲狀態
        room.broadcast_to_players(room.get_game_state())

        print(f"👤 玩家加入房間 {room_id}，玩家編號: {player_num}")

    def handle_move(self, client_socket: socket.socket, message: dict):
        """處理下棋請求"""
        room_id = self.client_rooms.get(client_socket)
        if not room_id or room_id not in self.rooms:
            self.send_error(client_socket, "您不在任何房間中")
            return

        room = self.rooms[room_id]
        row = message.get("row")
        col = message.get("col")
        player = message.get("player")

        if room.make_move(row, col, player):
            # 廣播遊戲狀態更新
            room.broadcast_to_players(room.get_game_state())
        else:
            self.send_error(client_socket, "無效的移動")

    def handle_get_state(self, client_socket: socket.socket, message: dict):
        """處理獲取遊戲狀態請求"""
        room_id = self.client_rooms.get(client_socket)
        if room_id and room_id in self.rooms:
            room = self.rooms[room_id]
            self.send_message(client_socket, room.get_game_state())
        else:
            self.send_error(client_socket, "您不在任何房間中")

    def handle_restart_request(self, client_socket: socket.socket, message: dict):
        """處理重新開始請求"""
        room_id = self.client_rooms.get(client_socket)
        if not room_id or room_id not in self.rooms:
            self.send_error(client_socket, "您不在任何房間中")
            return

        room = self.rooms[room_id]
        player_num = message.get("player_number")

        if room.request_restart(player_num):
            # 雙方都同意重新開始，廣播重新開始消息
            room.broadcast_to_players({
                "type": "GAME_RESTARTED",
                "message": "遊戲重新開始！"
            })
            # 廣播新的遊戲狀態
            room.broadcast_to_players(room.get_game_state())
        else:
            # 只有一方請求，通知等待對方同意
            room.broadcast_to_players({
                "type": "RESTART_PENDING",
                "message": f"玩家{player_num}請求重新開始，等待對方同意...",
                "requesting_player": player_num
            })

    def disconnect_client(self, client_socket: socket.socket):
        """處理客戶端斷線"""
        room_id = self.client_rooms.get(client_socket)
        if room_id and room_id in self.rooms:
            room = self.rooms[room_id]
            room.remove_player(client_socket)

            # 通知其他玩家
            room.broadcast_to_players({
                "type": "PLAYER_DISCONNECTED",
                "message": "對手已斷線"
            })

        if client_socket in self.client_rooms:
            del self.client_rooms[client_socket]

        try:
            client_socket.close()
        except:
            pass

    def send_message(self, client_socket: socket.socket, message: dict):
        """發送消息給客戶端"""
        try:
            message_str = json.dumps(message, ensure_ascii=False) + "\n"
            client_socket.send(message_str.encode('utf-8'))
        except Exception as e:
            print(f"❌ 發送消息失敗: {e}")

    def send_error(self, client_socket: socket.socket, error_msg: str):
        """發送錯誤消息"""
        error_message = {
            "type": "ERROR",
            "message": error_msg
        }
        self.send_message(client_socket, error_message)


def main():
    server = GameServer(host="0.0.0.0", port=12345)
    try:
        server.start()
    except KeyboardInterrupt:
        print("\n⏹️  正在停止服務器...")
        server.stop()


if __name__ == "__main__":
    main()