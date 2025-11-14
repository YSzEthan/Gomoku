#!/usr/bin/env python3

import os
import curses
import socket
import json
import threading
import time
from game_server import GameServer
from lan_discovery import LANDiscovery

class NetworkClient:
    def __init__(self):
        self.socket = None
        self.connected = False
        self.room_id = None
        self.player_number = None
        self.game_state = None
        self.message_queue = []
        self.listen_thread = None

    def connect(self, host: str, port: int) -> bool:
        """連接到服務器"""
        try:
            self.socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            self.socket.connect((host, port))
            self.connected = True

            # 開始監聽服務器消息
            self.listen_thread = threading.Thread(target=self._listen_to_server)
            self.listen_thread.daemon = True
            self.listen_thread.start()

            return True
        except Exception as e:
            print(f"❌ 連接失敗: {e}")
            return False

    def disconnect(self):
        """斷開連接"""
        self.connected = False
        if self.socket:
            try:
                self.socket.close()
            except:
                pass

    def join_room(self, room_id: str, board_size: int = 15, game_type: str = "五子棋") -> bool:
        """加入遊戲房間"""
        if not self.connected:
            return False

        message = {
            "type": "JOIN_ROOM",
            "room_id": room_id,
            "board_size": board_size,
            "game_type": game_type
        }
        return self._send_message(message)

    def send_move(self, row: int, col: int) -> bool:
        """發送下棋指令"""
        if not self.connected or self.player_number is None:
            return False

        message = {
            "type": "MOVE",
            "row": row,
            "col": col,
            "player": self.player_number
        }
        return self._send_message(message)

    def get_latest_game_state(self) -> dict:
        """獲取最新的遊戲狀態"""
        return self.game_state

    def get_messages(self) -> list:
        """獲取收到的消息"""
        messages = self.message_queue.copy()
        self.message_queue.clear()
        return messages

    def _send_message(self, message: dict) -> bool:
        """發送消息到服務器"""
        try:
            message_str = json.dumps(message, ensure_ascii=False) + "\n"
            self.socket.send(message_str.encode('utf-8'))
            return True
        except Exception as e:
            print(f"❌ 發送消息失敗: {e}")
            return False

    def _listen_to_server(self):
        """監聽服務器消息"""
        buffer = ""
        while self.connected:
            try:
                data = self.socket.recv(1024).decode('utf-8')
                if not data:
                    break

                buffer += data
                while '\n' in buffer:
                    line, buffer = buffer.split('\n', 1)
                    if line:
                        try:
                            message = json.loads(line)
                            self._handle_server_message(message)
                        except json.JSONDecodeError:
                            pass

            except Exception as e:
                if self.connected:
                    print(f"❌ 接收消息失敗: {e}")
                break

        self.connected = False

    def _handle_server_message(self, message: dict):
        """處理服務器消息"""
        msg_type = message.get("type")

        if msg_type == "JOINED":
            self.room_id = message.get("room_id")
            self.player_number = message.get("player_number")
            self.message_queue.append(message)

        elif msg_type == "GAME_STATE":
            self.game_state = message

        elif msg_type == "ERROR":
            self.message_queue.append(message)

        elif msg_type == "PLAYER_DISCONNECTED":
            self.message_queue.append(message)

class FixedBoard:
    def __init__(self, size):
        self.size = size
        self.board = [[0 for _ in range(size)] for _ in range(size)]
        self.move_history = []

    def is_valid_position(self, row, col):
        return 0 <= row < self.size and 0 <= col < self.size

    def is_empty(self, row, col):
        if not self.is_valid_position(row, col):
            return False
        return self.board[row][col] == 0

    def place_piece(self, row, col, player):
        if not self.is_valid_position(row, col) or not self.is_empty(row, col):
            return False
        self.board[row][col] = player
        self.move_history.append((row, col, player))
        return True

    def get_piece(self, row, col):
        if not self.is_valid_position(row, col):
            return 0
        return self.board[row][col]

    def undo_move(self):
        if not self.move_history:
            return False
        row, col, player = self.move_history.pop()
        self.board[row][col] = 0
        return True

    def clear_board(self):
        self.board = [[0 for _ in range(self.size)] for _ in range(self.size)]
        self.move_history = []

class FixedRules:
    def __init__(self, game_type="五子棋"):
        self.game_type = game_type
        self.win_length = 5 if game_type == "五子棋" else 6
        self.pieces_per_turn = 1 if game_type == "五子棋" else 2
        self.first_turn_pieces = 1

    def check_winner(self, board, last_moves=None):
        for row in range(board.size):
            for col in range(board.size):
                player = board.get_piece(row, col)
                if player != 0 and self._check_position(board, row, col, player):
                    return player
        return 0

    def _check_position(self, board, row, col, player):
        directions = [(0, 1), (1, 0), (1, 1), (1, -1)]
        for dr, dc in directions:
            count = 1
            # 向前檢查
            r, c = row + dr, col + dc
            while (board.is_valid_position(r, c) and board.get_piece(r, c) == player):
                count += 1
                r += dr
                c += dc
            # 向後檢查
            r, c = row - dr, col - dc
            while (board.is_valid_position(r, c) and board.get_piece(r, c) == player):
                count += 1
                r -= dr
                c -= dc
            if count >= self.win_length:
                return True
        return False

class FixedGame:
    def __init__(self, board_size=15, game_type="五子棋", network_client=None):
        self.board = FixedBoard(board_size)
        self.rules = FixedRules(game_type)
        self.current_player = 1
        self.turn_count = 0
        self.cursor_row = board_size // 2
        self.cursor_col = board_size // 2
        self.game_over = False
        self.winner = 0
        self.network_client = network_client
        self.is_network_game = network_client is not None
        self.my_player_number = None
        self.connection_status = "等待連接..."
        self.last_message = ""

    def clear_screen(self):
        os.system('cls' if os.name == 'nt' else 'clear')

    def display_board(self):
        self.clear_screen()

        symbols = {0: '·', 1: '●', 2: '○'}

        # 根據棋盤大小調整顯示
        if self.board.size <= 25:
            # 完整顯示小棋盤
            print("    ", end="")
            for col in range(self.board.size):
                print(f"{col:2}", end="")
            print()

            for row in range(self.board.size):
                print(f"{row:3} ", end="")
                for col in range(self.board.size):
                    piece = self.board.get_piece(row, col)
                    symbol = symbols[piece]

                    # 游標位置標記
                    if row == self.cursor_row and col == self.cursor_col:
                        if piece == 0:
                            symbol = '⊕'  # 空位游標
                        else:
                            symbol = f'[{symbols[piece]}]'[1]  # 有棋子的游標

                    print(f"{symbol} ", end="")
                print(f" {row}")

            print("    ", end="")
            for col in range(self.board.size):
                print(f"{col:2}", end="")
            print()

    def display_board_curses(self, stdscr):
        """使用 curses 顯示棋盤"""
        stdscr.clear()

        symbols = {0: '·', 1: '●', 2: '○'}

        # 獲取終端大小
        height, width = stdscr.getmaxyx()

        # 計算顯示區域 - 最大顯示40x40，超過則顯示游標周圍
        if self.board.size <= 40:
            # 40x40以下完整顯示
            start_row, start_col = 0, 0
            end_row, end_col = self.board.size, self.board.size
            view_start_row, view_start_col = 0, 0
        else:
            # 大於40x40顯示游標周圍區域
            view_size = min(41, height - 5, width // 3)
            start_row = max(0, self.cursor_row - view_size // 2)
            end_row = min(self.board.size, start_row + view_size)
            start_col = max(0, self.cursor_col - view_size // 2)
            end_col = min(self.board.size, start_col + view_size)
            view_start_row, view_start_col = 0, 0

        # 顯示列標題
        try:
            if self.board.size <= 40:
                # 顯示完整棋盤資訊
                stdscr.addstr(0, 0, f"棋盤大小: {self.board.size}×{self.board.size}")
                view_start_row = 1
            else:
                # 顯示游標區域資訊
                stdscr.addstr(0, 0, f"棋盤區域: ({start_row}-{end_row-1}, {start_col}-{end_col-1}) / 總大小: {self.board.size}×{self.board.size}")
                view_start_row = 1

            stdscr.addstr(view_start_row + 1, 4, "".join(f"{col%10} " for col in range(start_col, end_col)))

            # 顯示棋盤
            for i, row in enumerate(range(start_row, end_row)):
                line_y = view_start_row + 2 + i
                if line_y >= height - 1:
                    break

                stdscr.addstr(line_y, 0, f"{row:3} ")

                for j, col in enumerate(range(start_col, end_col)):
                    if 4 + j * 2 >= width - 1:
                        break

                    piece = self.board.get_piece(row, col)
                    symbol = symbols[piece]

                    # 游標位置特殊顯示
                    if row == self.cursor_row and col == self.cursor_col:
                        if piece == 0:
                            symbol = '⊕'
                        else:
                            # 反轉顯示有棋子的游標位置
                            stdscr.attron(curses.A_REVERSE)
                            stdscr.addstr(line_y, 4 + j * 2, symbol)
                            stdscr.attroff(curses.A_REVERSE)
                            stdscr.addstr(line_y, 4 + j * 2 + 1, " ")
                            continue

                    stdscr.addstr(line_y, 4 + j * 2, f"{symbol} ")

                stdscr.addstr(line_y, 4 + (end_col - start_col) * 2, f" {row}")

            # 顯示遊戲資訊
            info_y = view_start_row + 3 + (end_row - start_row)
            if info_y < height - 4:
                player_names = {1: '黑棋(●)', 2: '白棋(○)'}
                stdscr.addstr(info_y, 0, f"遊戲類型: {self.rules.game_type}")

                if self.is_network_game:
                    # 網路模式資訊
                    stdscr.addstr(info_y + 1, 0, f"網路狀態: {self.connection_status}")
                    if self.my_player_number:
                        my_role = player_names[self.my_player_number]
                        stdscr.addstr(info_y + 2, 0, f"您是: {my_role}")
                    stdscr.addstr(info_y + 3, 0, f"當前回合: {player_names[self.current_player]}")
                    if self.last_message:
                        stdscr.addstr(info_y + 4, 0, f"消息: {self.last_message}")
                    stdscr.addstr(info_y + 5, 0, f"游標位置: ({self.cursor_row}, {self.cursor_col})")
                else:
                    # 本地模式資訊
                    stdscr.addstr(info_y + 1, 0, f"當前玩家: {player_names[self.current_player]}")
                    stdscr.addstr(info_y + 2, 0, f"回合數: {self.turn_count}")
                    stdscr.addstr(info_y + 3, 0, f"游標位置: ({self.cursor_row}, {self.cursor_col})")

                # 控制說明
                controls_y = info_y + 7 if self.is_network_game else info_y + 5
                if controls_y < height - 3:
                    if self.is_network_game:
                        stdscr.addstr(controls_y, 0, "控制: 方向鍵/WASD移動 空格下棋(輪到您時) Q退出")
                    else:
                        stdscr.addstr(controls_y, 0, "控制: 方向鍵/WASD移動 空格下棋 U悔棋 Q退出")

            # 遊戲結束訊息
            if self.game_over:
                msg_y = height // 2
                if self.winner != 0:
                    player_names = {1: '黑棋(●)', 2: '白棋(○)'}
                    msg = f"🎉 {player_names[self.winner]} 獲勝！按任意鍵退出"
                    stdscr.addstr(msg_y, (width - len(msg)) // 2, msg, curses.A_BOLD)

        except curses.error:
            # 處理終端太小的情況
            stdscr.addstr(0, 0, "終端視窗太小，請擴大視窗")

        stdscr.refresh()


    def move_cursor(self, direction):
        if direction == 'w':
            self.cursor_row = max(0, self.cursor_row - 1)
        elif direction == 's':
            self.cursor_row = min(self.board.size - 1, self.cursor_row + 1)
        elif direction == 'a':
            self.cursor_col = max(0, self.cursor_col - 1)
        elif direction == 'd':
            self.cursor_col = min(self.board.size - 1, self.cursor_col + 1)


    def check_game_over(self):
        winner = self.rules.check_winner(self.board)
        if winner != 0:
            self.game_over = True
            self.winner = winner
            self.display_board()
            player_names = {1: '黑棋(●)', 2: '白棋(○)'}
            print(f"\n🎉 {player_names[winner]} 獲勝！")
            return True
        return False

    def place_piece_at_cursor_curses(self):
        """curses 版本的下棋方法"""
        if self.is_network_game:
            # 網路模式：發送移動到服務器
            if (self.network_client and
                self.my_player_number == self.current_player and
                self.board.is_empty(self.cursor_row, self.cursor_col)):
                return self.network_client.send_move(self.cursor_row, self.cursor_col)
            return False
        else:
            # 本地模式：直接處理
            if self.board.is_empty(self.cursor_row, self.cursor_col):
                self.board.place_piece(self.cursor_row, self.cursor_col, self.current_player)
                self.turn_count += 1

                # 檢查遊戲是否結束
                winner = self.rules.check_winner(self.board)
                if winner != 0:
                    self.game_over = True
                    self.winner = winner
                    return True

                # 切換玩家
                self.current_player = 2 if self.current_player == 1 else 1
                return True
            return False

    def update_from_network(self):
        """從網路更新遊戲狀態"""
        if not self.network_client:
            return

        # 獲取最新遊戲狀態
        game_state = self.network_client.get_latest_game_state()
        if game_state:
            self.board.board = game_state.get("board", self.board.board)
            self.current_player = game_state.get("current_player", self.current_player)
            self.game_over = game_state.get("game_over", self.game_over)
            self.winner = game_state.get("winner", self.winner)
            players_count = game_state.get("players_count", 0)

            if game_state.get("game_started", False):
                self.connection_status = f"遊戲進行中 ({players_count}/2)"
            else:
                self.connection_status = f"等待玩家 ({players_count}/2)"

        # 處理其他消息
        messages = self.network_client.get_messages()
        for msg in messages:
            if msg.get("type") == "JOINED":
                self.my_player_number = msg.get("player_number")
                self.last_message = msg.get("message", "")
            elif msg.get("type") == "ERROR":
                self.last_message = f"錯誤: {msg.get('message', '')}"
            elif msg.get("type") == "PLAYER_DISCONNECTED":
                self.last_message = msg.get("message", "對手已斷線")

    def undo_move_curses(self):
        """curses 版本的悔棋方法"""
        if self.board.undo_move():
            self.current_player = 2 if self.current_player == 1 else 1
            self.turn_count -= 1
            self.game_over = False
            self.winner = 0
            return True
        return False


    def play_realtime(self):
        """實時控制版本的遊戲"""
        def curses_main(stdscr):
            # 設定 curses
            curses.curs_set(0)  # 隱藏游標
            stdscr.nodelay(1)   # 非阻塞輸入
            stdscr.timeout(50)  # 50ms 更新間隔

            # 啟用特殊鍵
            stdscr.keypad(True)

            while not self.game_over:
                # 網路模式：更新遊戲狀態
                if self.is_network_game:
                    self.update_from_network()

                # 顯示棋盤
                self.display_board_curses(stdscr)

                # 獲取按鍵
                key = stdscr.getch()

                if key != -1:  # 有按鍵輸入
                    # 移動控制
                    if key == ord('w') or key == curses.KEY_UP:
                        self.move_cursor('w')
                    elif key == ord('s') or key == curses.KEY_DOWN:
                        self.move_cursor('s')
                    elif key == ord('a') or key == curses.KEY_LEFT:
                        self.move_cursor('a')
                    elif key == ord('d') or key == curses.KEY_RIGHT:
                        self.move_cursor('d')

                    # 遊戲控制
                    elif key == ord(' '):  # 空格下棋
                        self.place_piece_at_cursor_curses()
                    elif key == ord('u') or key == ord('U') and not self.is_network_game:  # 悔棋（只在本地模式）
                        self.undo_move_curses()
                    elif key == ord('q') or key == ord('Q'):  # 退出
                        break

            # 遊戲結束後等待按鍵
            if self.game_over:
                while True:
                    self.display_board_curses(stdscr)
                    key = stdscr.getch()
                    if key != -1:
                        break

        # 執行 curses 應用
        curses.wrapper(curses_main)

def start_network_game():
    """加入其他人的遊戲"""
    print("🌐 加入遊戲模式")

    # 提供搜尋選項
    while True:
        search_option = input("連接方式 (1=自動搜尋區網, 2=手動輸入地址): ").strip()
        if search_option == "1":
            # 自動搜尋區網
            discovery = LANDiscovery()
            servers = discovery.start_discovery(5.0)

            if not servers:
                print("❌ 未找到任何遊戲伺服器")
                print("請確認:")
                print("1. 同一網段有其他玩家開啟主機模式")
                print("2. 防火牆沒有阻擋連接")
                continue

            print("\n🎯 找到的遊戲伺服器:")
            for i, server in enumerate(servers):
                status = f"({server['players_count']}/2)" if server['players_count'] < 2 else "(已滿)"
                print(f"{i+1}. {server['host_name']} - {server['ip']}:{server['port']} {status}")
                print(f"   房間: {server['room_id']} | 遊戲: {server['game_type']} | 棋盤: {server['board_size']}x{server['board_size']}")

            while True:
                try:
                    choice = input(f"\n選擇伺服器 (1-{len(servers)}): ").strip()
                    server_index = int(choice) - 1
                    if 0 <= server_index < len(servers):
                        chosen_server = servers[server_index]
                        host = chosen_server['ip']
                        port = chosen_server['port']
                        room_id = chosen_server['room_id']
                        break
                    else:
                        print("❌ 無效選擇")
                except ValueError:
                    print("❌ 請輸入數字")

            break

        elif search_option == "2":
            # 手動輸入
            host = input("服務器地址 (直接Enter使用localhost): ").strip() or "localhost"
            try:
                port = int(input("服務器端口 (直接Enter使用12345): ").strip() or "12345")
            except ValueError:
                port = 12345
            room_id = input("房間ID (直接Enter使用'default'): ").strip() or "default"
            break

        else:
            print("❌ 請輸入 1 或 2")

    # 如果是自動搜尋，使用選擇的伺服器設定；如果是手動輸入，詢問遊戲設定
    if search_option == "1":
        # 自動搜尋：使用選擇的伺服器設定
        game_type = chosen_server['game_type']
        size = chosen_server['board_size']
        print(f"\n📋 將加入伺服器: {chosen_server['host_name']}")
        print(f"🎮 遊戲設定: {game_type}, 棋盤 {size}x{size}")
    else:
        # 手動輸入：詢問遊戲設定
        while True:
            game_type = input("選擇遊戲類型 (1=五子棋, 2=六子棋): ").strip()
            if game_type == "1":
                game_type = "五子棋"
                break
            elif game_type == "2":
                game_type = "六子棋"
                break
            else:
                print("請輸入 1 或 2")

        while True:
            try:
                size = int(input("輸入棋盤大小 (15-40 推薦): "))
                if 15 <= size <= 200:
                    break
                else:
                    print("建議棋盤大小在 15-40 之間")
            except ValueError:
                print("請輸入有效數字")

    # 創建網路客戶端
    client = NetworkClient()
    print(f"\n🔗 正在連接到 {host}:{port}...")

    if not client.connect(host, port):
        print("❌ 連接失敗！")
        return

    print("✅ 連接成功！")
    print(f"🚪 正在加入房間 '{room_id}'...")

    if not client.join_room(room_id, size, game_type):
        print("❌ 加入房間失敗！")
        client.disconnect()
        return

    # 等待房間信息
    time.sleep(1)

    # 開始遊戲
    game = FixedGame(size, game_type, client)
    print("\n🎮 網路遊戲準備完成！")
    print("控制說明：方向鍵/WASD移動，空格下棋(輪到您時)，Q退出")
    input("按 Enter 開始...")

    try:
        game.play_realtime()
    finally:
        client.disconnect()
        print("🔌 已斷開連接")

def find_available_port(start_port=12345):
    """尋找可用的端口"""
    for port in range(start_port, start_port + 100):
        try:
            test_socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            test_socket.bind(('', port))
            test_socket.close()
            return port
        except OSError:
            continue
    return start_port  # 如果都找不到就用預設的

def generate_room_id():
    """自動生成房間ID"""
    import random
    import string
    hostname = socket.gethostname().replace('-', '').replace('_', '')[:8]
    random_suffix = ''.join(random.choices(string.ascii_lowercase + string.digits, k=4))
    return f"{hostname}_{random_suffix}"

def start_host_game():
    """啟動主機模式（同時作為伺服器和客戶端）"""
    print("🏠 主機模式 - 您將成為房間主人")
    print("🔧 自動設定伺服器參數...")

    # 自動尋找可用端口
    port = find_available_port()
    print(f"✅ 自動選擇端口: {port}")

    # 自動生成房間ID
    room_id = generate_room_id()
    print(f"✅ 自動生成房間ID: {room_id}")

    # 遊戲設置 - 提供快速開始選項
    print("\n⚡ 快速開始（五子棋 15x15）還是自定義設定？")
    while True:
        setup_mode = input("選擇 (1=快速開始, 2=自定義設定): ").strip()
        if setup_mode == "1":
            # 快速開始：使用預設值
            game_type = "五子棋"
            size = 15
            print("✅ 使用快速設定: 五子棋 15x15")
            break
        elif setup_mode == "2":
            # 自定義設定
            while True:
                game_type = input("選擇遊戲類型 (1=五子棋, 2=六子棋): ").strip()
                if game_type == "1":
                    game_type = "五子棋"
                    break
                elif game_type == "2":
                    game_type = "六子棋"
                    break
                else:
                    print("請輸入 1 或 2")

            while True:
                try:
                    size = int(input("輸入棋盤大小 (15-40 推薦): "))
                    if 15 <= size <= 200:
                        break
                    else:
                        print("建議棋盤大小在 15-40 之間")
                except ValueError:
                    print("請輸入有效數字")
            break
        else:
            print("請輸入 1 或 2")

    # 在背景啟動伺服器
    print(f"\n🚀 正在啟動伺服器於端口 {port}...")
    server = GameServer(host="0.0.0.0", port=port)

    server_thread = threading.Thread(target=server.start)
    server_thread.daemon = True
    server_thread.start()

    # 等待伺服器啟動
    time.sleep(2)

    print("✅ 伺服器已啟動！")

    # 啟動區網廣播
    discovery = LANDiscovery()
    local_ip = discovery.get_local_ip()
    hostname = discovery.get_hostname()

    print(f"🌐 其他玩家可以連接到您的IP地址: {local_ip}:{port}")
    print(f"🏷️  主機名稱: {hostname}")

    # 開始廣播伺服器資訊
    server_info = {
        'port': port,
        'room_id': room_id,
        'game_type': game_type,
        'board_size': size,
        'players_count': 1,
        'host_name': hostname,
        'ip': local_ip
    }

    discovery.start_server_broadcast(server_info)
    print("📡 已開始區網廣播，其他玩家可以自動發現您的伺服器")

    # 創建客戶端連接到自己的伺服器
    client = NetworkClient()
    print(f"\n🔗 正在連接到本地伺服器...")

    if not client.connect("localhost", port):
        print("❌ 連接本地伺服器失敗！")
        server.stop()
        return

    print("✅ 連接成功！")
    print(f"🚪 正在建立房間 '{room_id}'...")

    if not client.join_room(room_id, size, game_type):
        print("❌ 建立房間失敗！")
        client.disconnect()
        server.stop()
        return

    # 等待房間信息
    time.sleep(1)

    # 開始遊戲
    game = FixedGame(size, game_type, client)
    print("\n🎮 主機遊戲準備完成！")
    print("等待其他玩家加入...")
    print("控制說明：方向鍵/WASD移動，空格下棋(輪到您時)，Q退出")
    input("按 Enter 開始...")

    try:
        game.play_realtime()
    finally:
        client.disconnect()
        discovery.stop_server_broadcast()
        server.stop()
        print("🔌 已斷開連接並關閉伺服器")
        print("📡 已停止區網廣播")

def start_local_game():
    """啟動本地遊戲"""
    print("🏠 本地遊戲模式")

    # 遊戲設置 - 提供快速開始選項
    print("\n⚡ 快速開始（五子棋 15x15）還是自定義設定？")
    while True:
        setup_mode = input("選擇 (1=快速開始, 2=自定義設定): ").strip()
        if setup_mode == "1":
            # 快速開始：使用預設值
            game_type = "五子棋"
            size = 15
            print("✅ 使用快速設定: 五子棋 15x15")
            break
        elif setup_mode == "2":
            # 自定義設定
            while True:
                game_type = input("選擇遊戲類型 (1=五子棋, 2=六子棋): ").strip()
                if game_type == "1":
                    game_type = "五子棋"
                    break
                elif game_type == "2":
                    game_type = "六子棋"
                    break
                else:
                    print("請輸入 1 或 2")

            while True:
                try:
                    size = int(input("輸入棋盤大小 (15-40 推薦): "))
                    if 15 <= size <= 200:
                        break
                    else:
                        print("建議棋盤大小在 15-40 之間")
                except ValueError:
                    print("請輸入有效數字")
            break
        else:
            print("請輸入 1 或 2")

    # 開始遊戲
    game = FixedGame(size, game_type)
    print("\n控制說明：方向鍵/WASD移動，空格下棋，U悔棋，Q退出")
    input("按 Enter 開始...")
    game.play_realtime()

def main():
    print("🎮 歡迎來到終端機連線遊戲！")
    print("🎮 實時控制模式：直接使用方向鍵或 WASD 控制")
    print("🌐 支援區網自動配對功能")
    print("⚡ 全自動設定：無需手動輸入IP或端口")
    print()

    # 選擇遊戲模式
    while True:
        print("選擇遊戲模式:")
        print("1 = 本地遊戲 (雙人同機)")
        print("2 = 主機模式 (一鍵開房，自動設定所有參數)")
        print("3 = 加入遊戲 (自動搜尋區網或手動連接)")

        mode = input("請輸入選項 (1/2/3): ").strip()

        if mode == "1":
            start_local_game()
            break
        elif mode == "2":
            start_host_game()
            break
        elif mode == "3":
            start_network_game()
            break
        else:
            print("❌ 請輸入 1、2 或 3")
            print()

if __name__ == "__main__":
    main()