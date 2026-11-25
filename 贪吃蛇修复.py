#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
终端贪吃蛇 (Terminal Snake)
============================
纯 Python 标准库实现，无第三方依赖。

操作:
    W / A / S / D  或  方向键 或 vim 键(k/j/h/l)   移动
    P / 空格                                       暂停 / 继续
    R                                              重新开始
    Q / Esc                                        退出

规则:
    - 吃到红色食物 +1 分，蛇身变长，速度略微加快
    - 有几率出现金色食物，吃到 +3 分并额外长一节，但会闪烁数秒后消失
    - 撞墙或撞到自己游戏结束
"""

import os
import sys
import time
import random
import shutil

# ------------------------------------------------------------------ #
#  ANSI 转义序列
# ------------------------------------------------------------------ #
RESET = "\x1b[0m"
HOME = "\x1b[H"
CLEAR = "\x1b[2J"
HIDE_CURSOR = "\x1b[?25l"
SHOW_CURSOR = "\x1b[?25h"


def fg(n: int) -> str:
    return f"\x1b[38;5;{n}m"


def bg(n: int) -> str:
    return f"\x1b[48;5;{n}m"


# ------------------------------------------------------------------ #
#  跨平台非阻塞读键
# ------------------------------------------------------------------ #
if os.name == "nt":                       # ---------- Windows ----------
    import msvcrt

    _ARROWS = {b"H": "UP", b"P": "DOWN", b"K": "LEFT", b"M": "RIGHT"}

    def get_key(timeout):
        """最多等待 timeout 秒，返回按键字符串；超时返回 None。"""
        end = time.time() + timeout
        while True:
            if msvcrt.kbhit():
                ch = msvcrt.getch()
                if ch in (b"\x00", b"\xe0"):          # 方向键 / 功能键前缀
                    # [修复] 未知功能键返回空串而不是 None，
                    # 这样主循环不会把"这一帧超时"误当成"无输入"而丢帧。
                    return _ARROWS.get(msvcrt.getch(), "")
                try:
                    return ch.decode("utf-8")
                except UnicodeDecodeError:
                    return ""
            if time.time() >= end:
                return None
            time.sleep(0.003)

else:                                     # ---------- Unix / macOS ----------
    import termios
    import tty
    import select

    # [改进] cbreak 模式只在 main 里设一次，get_key 不再反复读写 termios
    def get_key(timeout):
        r, _, _ = select.select([sys.stdin], [], [], timeout)
        if not r:
            return None
        ch = sys.stdin.read(1)
        if ch == "\x1b":                      # 可能是方向键序列
            r, _, _ = select.select([sys.stdin], [], [], 0.02)
            if r:
                seq = sys.stdin.read(2)
                return {"[A": "UP", "[B": "DOWN",
                        "[C": "RIGHT", "[D": "LEFT"}.get(seq, "")
            return "ESC"
        return ch


# ------------------------------------------------------------------ #
#  常量
# ------------------------------------------------------------------ #
W, H = 36, 18                 # 棋盘格数（每格 2 个字符宽，视觉上接近正方形）
START_DELAY = 0.130           # 初始每步间隔（秒）
MIN_DELAY = 0.050             # 最快速度
GOLD_CHANCE = 0.28            # 每次吃到普通食物后出现金色食物的概率
GOLD_LIFE = 45                # 金色食物存活步数

DIRS = {"UP": (0, -1), "DOWN": (0, 1), "LEFT": (-1, 0), "RIGHT": (1, 0)}
OPPOSITE = {"UP": "DOWN", "DOWN": "UP", "LEFT": "RIGHT", "RIGHT": "LEFT"}

KEYMAP = {
    "w": "UP", "W": "UP", "k": "UP", "K": "UP",
    "s": "DOWN", "S": "DOWN", "j": "DOWN", "J": "DOWN",
    "a": "LEFT", "A": "LEFT", "h": "LEFT", "H": "LEFT",
    "d": "RIGHT", "D": "RIGHT", "l": "RIGHT", "L": "RIGHT",
}

HIGH_FILE = os.path.join(os.path.expanduser("~"), ".terminal_snake_highscore")


# ------------------------------------------------------------------ #
#  游戏主体
# ------------------------------------------------------------------ #
class Game:
    def __init__(self):
        self.high = self._load_high()
        self.reset()

    # ---------------- 最高分持久化 ----------------
    @staticmethod
    def _load_high() -> int:
        try:
            with open(HIGH_FILE, "r", encoding="utf-8") as f:
                return int(f.read().strip())
        except Exception:
            return 0

    def save_high(self):
        # [改进] 先写临时文件再 os.replace，避免崩溃时留下空文件
        tmp = HIGH_FILE + ".tmp"
        try:
            with open(tmp, "w", encoding="utf-8") as f:
                f.write(str(self.high))
            os.replace(tmp, HIGH_FILE)
        except Exception:
            try:
                if os.path.exists(tmp):
                    os.remove(tmp)
            except Exception:
                pass

    # ---------------- 初始化 ----------------
    def reset(self):
        cx, cy = W // 2, H // 2
        self.snake = [(cx, cy), (cx - 1, cy), (cx - 2, cy)]
        self.direction = "RIGHT"
        self.pending = []               # 转向指令队列
        self.score = 0
        self.delay = START_DELAY
        self.alive = True
        self.paused = False
        self.won = False
        self.food = None
        self.golden = None
        self.golden_timer = 0
        self._spawn_food()

    # ---------------- 食物生成 ----------------
    def _free_cells(self):
        occupied = set(self.snake)
        if self.food:
            occupied.add(self.food)
        if self.golden:
            occupied.add(self.golden)
        return [(x, y) for y in range(H) for x in range(W)
                if (x, y) not in occupied]

    def _spawn_food(self):
        cells = self._free_cells()
        self.food = random.choice(cells) if cells else None

    def _spawn_golden(self):
        cells = self._free_cells()
        if cells:
            self.golden = random.choice(cells)
            self.golden_timer = GOLD_LIFE

    def _check_win(self):
        """[修复] 统一满盘判定：普通食物与金色食物吃完后都要检查。"""
        if self.food is None and self.golden is None:
            self.won = True
            self.alive = False
            return True
        return False

    # ---------------- 推进一步 ----------------
    def step(self):
        # 处理转向队列：最多消费一个有效方向
        while self.pending:
            d = self.pending.pop(0)
            if d != OPPOSITE[self.direction]:
                self.direction = d
                break

        dx, dy = DIRS[self.direction]
        hx, hy = self.snake[0]
        new_head = (hx + dx, hy + dy)

        # 撞墙
        if not (0 <= new_head[0] < W and 0 <= new_head[1] < H):
            self.alive = False
            return

        eating_food = new_head == self.food
        eating_gold = self.golden is not None and new_head == self.golden

        # 撞自己：若不进食，尾巴会在这一步移开，因此不计入
        body = set(self.snake if (eating_food or eating_gold) else self.snake[:-1])
        if new_head in body:
            self.alive = False
            return

        self.snake.insert(0, new_head)

        if eating_food:
            self.score += 1
            self.delay = max(MIN_DELAY, self.delay - 0.0025)
            self.food = None
            self._spawn_food()
            if self.golden is None and random.random() < GOLD_CHANCE:
                self._spawn_golden()
            # [修复] 吃普通食物后统一判定满盘
            self._check_win()

        elif eating_gold:
            self.score += 3
            self.golden = None
            self.golden_timer = 0
            # [改进] 净增长 2 节（比普通食物多一节），注释更明确
            self.snake.append(self.snake[-1])
            # [修复] 吃金色食物后也要补食物 + 判定满盘
            self._spawn_food()
            self._check_win()

        else:
            self.snake.pop()

        # 金色食物倒计时
        if self.golden is not None:
            self.golden_timer -= 1
            if self.golden_timer <= 0:
                self.golden = None

    # ---------------- 渲染 ----------------
    def render(self):
        out = [HOME]

        # 状态栏
        out.append(
            fg(250)
            + f"  分数 {self.score:<3}   最高 {self.high:<3}   长度 {len(self.snake):<3}"
            + RESET + "\n"
        )

        # 上边框
        out.append(fg(240) + "┌" + "─" * (W * 2) + "┐" + RESET + "\n")

        body = set(self.snake)
        head = self.snake[0]
        gold = self.golden
        gold_bright = gold is not None and (self.golden_timer // 4) % 2 == 0

        # 棋盘
        for y in range(H):
            out.append(fg(240) + "│" + RESET)
            row = []
            for x in range(W):
                p = (x, y)
                if p == head:
                    row.append(bg(46) + "  " + RESET)          # 蛇头：亮绿
                elif p in body:
                    row.append(bg(35) + "  " + RESET)          # 蛇身：绿
                elif p == self.food:
                    row.append(bg(196) + "  " + RESET)         # 食物：红
                elif gold is not None and p == gold:
                    row.append(bg(226 if gold_bright else 178) + "  " + RESET)
                else:
                    row.append("  ")
            out.append("".join(row))
            out.append(fg(240) + "│" + RESET + "\n")

        # 下边框
        out.append(fg(240) + "└" + "─" * (W * 2) + "┘" + RESET + "\n")

        # 提示行
        if self.won:
            tip = "  你填满了整个棋盘！按 R 重开，Q 退出"
        elif not self.alive:
            tip = "  游戏结束！按 R 重开，Q 退出"
        elif self.paused:
            tip = "  已暂停，按 P 继续"
        else:
            tip = "  WASD / 方向键 移动    P / 空格 暂停    R 重开    Q 退出"
        out.append(fg(244) + tip + RESET + "\n")

        sys.stdout.write("".join(out))
        sys.stdout.flush()


# ------------------------------------------------------------------ #
#  主循环
# ------------------------------------------------------------------ #
def main():
    # [改进] 同时检查 stdout 与 stdin 是否为 TTY
    if not (sys.stdout.isatty() and sys.stdin.isatty()):
        print("请在真正的终端（TTY）里运行本程序。")
        return

    if os.name == "nt":
        os.system("")               # 启用 Windows 终端的 ANSI 支持

    # [改进] 检查终端尺寸，太小则提示（棋盘 74 列 × 20 行）
    try:
        size = shutil.get_terminal_size()
        if size.columns < W * 2 + 2 or size.lines < H + 4:
            print(f"终端太小：需要至少 {W * 2 + 2} 列 × {H + 4} 行，"
                  f"当前 {size.columns} × {size.lines}。")
            return
    except Exception:
        pass

    # [改进] Unix 下 cbreak 模式只设一次，退出时恢复
    old_tty = None
    if os.name != "nt":
        import termios
        import tty
        fd = sys.stdin.fileno()
        old_tty = termios.tcgetattr(fd)
        tty.setcbreak(fd)

    sys.stdout.write(CLEAR + HIDE_CURSOR)
    game = Game()

    try:
        game.render()
        next_tick = time.perf_counter() + game.delay

        while True:
            timeout = max(0.0, next_tick - time.perf_counter())
            key = get_key(timeout)

            if key:
                # 功能键等未知输入返回空串，忽略即可
                if key == "":
                    continue

                # ---- 退出 ----
                if key in ("q", "Q", "ESC"):
                    break

                # ---- 重开 ----
                if key in ("r", "R"):
                    game.reset()
                    next_tick = time.perf_counter() + game.delay
                    game.render()
                    continue

                # ---- 暂停 ----
                if key in ("p", "P", " "):
                    if game.alive:
                        game.paused = not game.paused
                        next_tick = time.perf_counter() + game.delay
                        game.render()
                    continue

                # ---- 转向 ----
                d = KEYMAP.get(key) or (key if key in DIRS else None)
                if d and game.alive and not game.paused:
                    last = game.pending[-1] if game.pending else game.direction
                    if d != last and d != OPPOSITE[last] and len(game.pending) < 2:
                        game.pending.append(d)
                continue

            # ---- 时间到了，走一步 ----
            if time.perf_counter() < next_tick:
                continue

            if game.alive and not game.paused:
                game.step()
                if game.score > game.high:
                    game.high = game.score
                game.render()

            # [改进] 游戏结束后放慢空转，减少无意义唤醒
            next_tick = time.perf_counter() + (game.delay if game.alive else 0.10)

    except KeyboardInterrupt:
        pass
    finally:
        game.save_high()
        # [改进] 恢复终端状态
        if old_tty is not None:
            import termios
            termios.tcsetattr(sys.stdin.fileno(), termios.TCSADRAIN, old_tty)
        sys.stdout.write(SHOW_CURSOR + RESET + "\n")
        sys.stdout.flush()
        print(f"最终得分: {game.score}    最高分: {game.high}")


if __name__ == "__main__":
    main()