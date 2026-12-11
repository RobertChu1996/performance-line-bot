import os
import re
from flask import Flask, request, abort, send_from_directory
from linebot.v3 import WebhookHandler
from linebot.v3.messaging import (
    Configuration, ApiClient, MessagingApi,
    ReplyMessageRequest,
    TextMessage, ImageMessage,
)
from linebot.v3.webhooks import MessageEvent, TextMessageContent
from linebot.v3.exceptions import InvalidSignatureError
from poster import generate_king_poster

app = Flask(__name__)

# Bot A：業績統計群組
handler_a       = WebhookHandler(os.environ["LINE_CHANNEL_SECRET_A"])
configuration_a = Configuration(access_token=os.environ["LINE_CHANNEL_ACCESS_TOKEN_A"])

# Bot B：業績王公告群組
handler_b        = WebhookHandler(os.environ["LINE_CHANNEL_SECRET_B"])
configuration_b  = Configuration(access_token=os.environ["LINE_CHANNEL_ACCESS_TOKEN_B"])

BASE_URL = os.environ.get("BASE_URL", "").rstrip("/")

# Bot A state: group_id -> 最新統計表文字
state: dict[str, str] = {}


# ── Helpers ────────────────────────────────────────────────────────────────

def fmt(n: float) -> str:
    n = round(n, 1)
    return str(int(n)) if n == int(n) else str(n)


def is_stats_table(text: str) -> bool:
    return "目標" in text and "累積：" in text and "尚差：" in text


def add_medical_note(text: str, name: str, amount: float) -> tuple[str | None, str | None]:
    lines = text.split("\n")
    result, found = [], False
    for line in lines:
        if re.match(rf"^{re.escape(name)}[：:]", line):
            found = True
            result.append(line + f"（體檢件：{fmt(amount)}C）")
        else:
            result.append(line)
    if not found:
        return None, f"找不到「{name}」，請確認名字是否正確"
    return "\n".join(result), None


def remove_medical_note(text: str, name: str, amount: float) -> tuple[str | None, str | None]:
    lines = text.split("\n")
    result, found = [], False
    for line in lines:
        if re.match(rf"^{re.escape(name)}[：:]", line):
            found = True
            note = f"（體檢件：{fmt(amount)}C）"
            if note not in line:
                return None, f"找不到「{name}」的體檢件 {fmt(amount)}C 備註"
            result.append(line.replace(note, ""))
        else:
            result.append(line)
    if not found:
        return None, f"找不到「{name}」，請確認名字是否正確"
    return "\n".join(result), None


def update_table(text: str, name: str, amount: float) -> tuple[str | None, str | None]:
    lines = text.split("\n")
    result, found = [], False
    for line in lines:
        if re.match(rf"^{re.escape(name)}[：:]", line):
            found = True
            m = re.match(rf"^({re.escape(name)}[：:])([\d.]+)([Cc]?)(.*)", line)
            if m:
                new_val = round(float(m.group(2)) + amount, 1)
                suffix = m.group(3) or "c"
                result.append(f"{m.group(1)}{fmt(new_val)}{suffix}{m.group(4)}")
            else:
                sep = "：" if "：" in line else ":"
                result.append(f"{name}{sep}{fmt(amount)}c")
        elif re.match(r"^累積[：:]", line):
            m = re.match(r"^(累積[：:])([\d.]+)(.*)", line)
            if m:
                result.append(f"{m.group(1)}{fmt(round(float(m.group(2)) + amount, 1))}{m.group(3)}")
            else:
                result.append(line)
        elif re.match(r"^尚差[：:]", line):
            m = re.match(r"^(尚差[：:])([\d.]+)(.*)", line)
            if m:
                result.append(f"{m.group(1)}{fmt(round(float(m.group(2)) - amount, 1))}{m.group(3)}")
            else:
                result.append(line)
        else:
            result.append(line)
    if not found:
        return None, f"找不到「{name}」，請確認名字是否正確"
    return "\n".join(result), None


def send_reply(configuration: Configuration, reply_token: str, text: str):
    with ApiClient(configuration) as api:
        MessagingApi(api).reply_message(
            ReplyMessageRequest(reply_token=reply_token, messages=[TextMessage(text=text)])
        )


# ── Routes ─────────────────────────────────────────────────────────────────

@app.route("/")
@app.route("/health")
def health():
    return "OK"


@app.route("/static/posters/<filename>")
def serve_poster(filename):
    return send_from_directory("static/posters", filename)


# ── Bot A：業績統計 ──────────────────────────────────────────────────────────

@app.route("/callback_a", methods=["POST"])
def callback_a():
    sig = request.headers.get("X-Line-Signature", "")
    body = request.get_data(as_text=True)
    try:
        handler_a.handle(body, sig)
    except InvalidSignatureError:
        abort(400)
    return "OK"


@handler_a.add(MessageEvent, message=TextMessageContent)
def on_message_a(event):
    text = event.message.text.strip()
    src = event.source
    gid = getattr(src, "group_id", None) or getattr(src, "room_id", None)
    if not gid:
        return

    def rep(msg): send_reply(configuration_a, event.reply_token, msg)

    if text == "群組ID":
        rep(f"Group ID: {gid}")
        return

    if is_stats_table(text):
        state[gid] = text
        rep("✅ 統計表已記錄，Bot 待命中")
        return

    m = re.match(r"^(.+?)\s*收\s*.*?([\d.]+)\s*[Cc].*體檢件", text)
    if m:
        name, amount = m.group(1).strip(), float(m.group(2))
        if gid not in state: rep("⚠️ 尚未初始化，請先貼統計表"); return
        new_text, err = add_medical_note(state[gid], name, amount)
        if err: rep(f"⚠️ {err}"); return
        state[gid] = new_text; rep(new_text); return

    m = re.match(r"^(.+?)\s*收\s*.*?([\d.]+)\s*[Cc]\s*$", text)
    if m:
        name, amount = m.group(1).strip(), float(m.group(2))
        if gid not in state: rep("⚠️ 尚未初始化，請先貼統計表"); return
        new_text, err = update_table(state[gid], name, amount)
        if err: rep(f"⚠️ {err}"); return
        state[gid] = new_text; rep(new_text); return

    m = re.match(r"^(.+?)\s*退\s*([\d.]+)\s*[Cc]\s*$", text)
    if m:
        name, amount = m.group(1).strip(), float(m.group(2))
        if gid not in state: rep("⚠️ 尚未初始化，請先貼統計表"); return
        new_text, err = update_table(state[gid], name, -amount)
        if err: rep(f"⚠️ {err}"); return
        state[gid] = new_text; rep(new_text); return

    m = re.match(r"^(.+?)\s*體檢取消\s*([\d.]+)\s*[Cc]\s*$", text)
    if m:
        name, amount = m.group(1).strip(), float(m.group(2))
        if gid not in state: rep("⚠️ 尚未初始化，請先貼統計表"); return
        new_text, err = remove_medical_note(state[gid], name, amount)
        if err: rep(f"⚠️ {err}"); return
        state[gid] = new_text; rep(new_text); return

    m = re.match(r"^(.+?)\s*體檢通過\s*([\d.]+)\s*[Cc]\s*$", text)
    if m:
        name, amount = m.group(1).strip(), float(m.group(2))
        if gid not in state: rep("⚠️ 尚未初始化，請先貼統計表"); return
        text1, err = remove_medical_note(state[gid], name, amount)
        if err: rep(f"⚠️ {err}"); return
        new_text, err = update_table(text1, name, amount)
        if err: rep(f"⚠️ {err}"); return
        state[gid] = new_text; rep(new_text)


# ── Bot B：業績王公告 ──────────────────────────────────────────────────────────

@app.route("/callback_b", methods=["POST"])
def callback_b():
    sig = request.headers.get("X-Line-Signature", "")
    body = request.get_data(as_text=True)
    try:
        handler_b.handle(body, sig)
    except InvalidSignatureError:
        abort(400)
    return "OK"


# 助理貼的固定格式：
#   業績王：
#   姓名 : 洪文彬
#   險種 : EALHA
#   FYP :  14,280
#   FYC :  7,140      ← 讀進來但不印在海報上
KING_HEADER = re.compile(r"^\s*業績王\s*[:：]\s*$")
KING_FIELD  = re.compile(r"^\s*(姓名|險種|FYP|FYC)\s*[:：]\s*(.+?)\s*$", re.IGNORECASE)


def parse_king(text: str):
    """符合格式回傳 dict，不符合回傳 None（不是給這支 bot 的訊息就安靜略過）。"""
    lines = text.strip().splitlines()
    if not lines or not KING_HEADER.match(lines[0]):
        return None

    fields = {}
    for line in lines[1:]:
        m = KING_FIELD.match(line)
        if m:
            fields[m.group(1).upper()] = m.group(2).strip()
    return fields


@handler_b.add(MessageEvent, message=TextMessageContent)
def on_message_b(event):
    text = event.message.text.strip()
    src = event.source
    gid = getattr(src, "group_id", None) or getattr(src, "room_id", None)

    def rep(msg): send_reply(configuration_b, event.reply_token, msg)

    if gid:
        print(f"[GROUP ID] {gid}", flush=True)

    if text == "群組ID":
        rep(f"Group ID: {gid}")
        return

    fields = parse_king(text)
    if fields is None:
        return

    missing = [k for k in ("姓名", "險種", "FYP") if not fields.get(k)]
    if missing:
        rep(
            "⚠️ 格式不完整，缺少：" + "、".join(missing) + "\n\n"
            "請照這個格式貼：\n"
            "業績王：\n姓名 : 洪文彬\n險種 : EALHA\nFYP : 14,280"
        )
        return

    try:
        poster_path = generate_king_poster(
            name=fields["姓名"],
            products=fields["險種"],
            fyp=fields["FYP"],
        )
    except Exception as e:
        print(f"[海報產生失敗] {e}", flush=True)
        rep(f"❌ 海報產生失敗：{e}")
        return

    image_url = f"{BASE_URL}/static/posters/{os.path.basename(poster_path)}"
    print(f"[業績王] {fields['姓名']} / {fields['險種']} / {fields['FYP']} → {image_url}", flush=True)

    with ApiClient(configuration_b) as api:
        MessagingApi(api).reply_message(
            ReplyMessageRequest(
                reply_token=event.reply_token,
                messages=[ImageMessage(original_content_url=image_url, preview_image_url=image_url)],
            )
        )


if __name__ == "__main__":
    app.run(port=int(os.environ.get("PORT", 5000)))
