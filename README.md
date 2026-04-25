# claude-unstucker

Claude Code が**煮詰まる**のを自動検知して、第三者視点のサブエージェントで立て直す仕組み。

## 何を解決するか

Claude Code で作業していると、同じエラーを3回直そうとして直らない・同じファイルを延々と編集している・Bash をループで叩いている、という状態に入ることがある。人間が横から「ちょっと待って、目的に戻ろう」と言うと一瞬で解ける、あれ。

claude-unstucker はそれを自動化する:

- **PostToolUse フック**が直近のツール呼び出しを監視し、「煮詰まりパターン」を検出したら
- **`rethinker` サブエージェント**を呼ぶよう Claude に指示する
- rethinker は白紙で起動するので、煮詰まってるメインの視野狭窄に引きずられず、目的から逆算して「続行OK / 目的を再整理 / Web再検索 / 別アプローチ」を判定する

## インストール（1行）

```bash
curl -fsSL https://raw.githubusercontent.com/barcoinc/claude-unstucker/main/install.sh | bash
```

インストール後、**Claude Code を再起動**（または `/clear`）。これで `rethinker` サブエージェントがロードされる。

### 手動インストール

`curl | bash` が不安な人向け。

```bash
git clone https://github.com/barcoinc/claude-unstucker.git
cd claude-unstucker
./install.sh
```

または完全手動:

1. `hooks/stuck-detector.py` を `~/.claude/hooks/` に置き `chmod +x`
2. `agents/rethinker.md` を `~/.claude/agents/` に置く
3. `~/.claude/settings.json` の `hooks.PostToolUse` 配列に以下を追加:
   ```json
   {
     "matcher": "",
     "hooks": [
       { "type": "command", "command": "python3 ~/.claude/hooks/stuck-detector.py", "timeout": 5 }
     ]
   }
   ```
4. Claude Code を再起動

## 検出条件

デフォルトで以下のいずれかに該当すると発火:

| 条件 | しきい値 |
|---|---|
| 同じエラー文字列 | 3回以上 |
| 同じファイルへの Edit/Write | 6回以上 |
| Bash 連続実行 | 10回以上 |

発火後は次の 10 ツール呼び出しは沈黙（連打防止）。作業ディレクトリが変わるとカウンタはリセット。

しきい値を変えたければ `~/.claude/hooks/stuck-detector.py` の先頭定数（`WINDOW`, `ERROR_THRESHOLD`, `FILE_EDIT_THRESHOLD`, `TOOL_REPEAT_THRESHOLD`, `SILENCE_AFTER_FIRE`）を直接編集。

## 仕組み

```
 Claude がツール実行
       ↓
 PostToolUse フック (stuck-detector.py)
   - 直近15イベントを ~/.claude/state/stuck-detector.json に記録
   - エラー文字列を正規化してパターン検出
       ↓
 煮詰まり検出なら additionalContext で Claude に通知
       ↓
 Claude が rethinker サブエージェントを起動
   - 白紙で立ち上がり、目的を再構築
   - A: 正当な反復（続行OK）
   - B: 煮詰まり—目的レベル（再整理）
   - C: 煮詰まり—情報不足（Web再検索）
   - D: 煮詰まり—アプローチ違い（別手段）
```

## 要件

- Claude Code
- Python 3 (標準ライブラリのみ使用、追加パッケージ不要)

## アンインストール

```bash
rm ~/.claude/hooks/stuck-detector.py
rm ~/.claude/agents/rethinker.md
rm ~/.claude/state/stuck-detector.json
```

`~/.claude/settings.json` の `hooks.PostToolUse` から該当エントリを削除。

## License

MIT
